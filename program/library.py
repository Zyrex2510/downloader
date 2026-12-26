"""What the program remembers between starts: settings, history and covers."""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

from problems import Problem, write_down

KEPT_LINKS = 1000
DRIVE_PATIENCE = 1.0  # seconds a sleeping or disconnected drive may take before its files count as present

LANGUAGES = {0x19: "ru", 0x43: "uz"}  # by the numbers Windows gives them; English for all others

CHOICES = {  # what each setting may be; the first is the default, except for the language
    "after_paste": ("ask", "video", "music"),
    "theme": ("system", "light", "dark"),
    "language": ("en", "ru", "uz"),
    "notify": (True, False),
}
NUMBER = (int, float)
LINK = {
    "id": str, "url": str, "site": str, "title": str, "author": str, "seconds": (*NUMBER, type(None)),
    "tall": bool, "at": NUMBER, "list": bool, "count": int, "saved": list,
}
PIECE = {
    "id": str, "kind": str, "choice": str, "label": str, "size": (int, type(None)),
    "part": (list, type(None)), "at": NUMBER, "files": list,
}


class Library:
    def __init__(self, data: Path, announce: Callable[[], None]) -> None:
        self.covers = data / "covers"
        self.covers.mkdir(parents=True, exist_ok=True)
        self.counters = {"library": 0, "settings": 0}  # the page loads them again when these move
        self._announce = announce
        self._lock = threading.RLock()
        self._settings_file = data / "settings.json"
        self._history_file = data / "history.json"
        saved = read_json(self._settings_file)
        self._chosen = {name: value for name, value in saved.items() if _allowed(name, value)}
        links = read_json(self._history_file).get("links")
        self._links = [link for link in links if _valid_link(link)] if isinstance(links, list) else []

    # --- Settings ---

    def settings(self) -> dict:
        defaults = {name: allowed[0] for name, allowed in CHOICES.items()}
        return defaults | {"folder": str(downloads_folder()), "language": windows_language()} | self._chosen

    def change_settings(self, wanted: dict) -> dict:
        for name, value in wanted.items():
            if not _allowed(name, value):
                raise Problem("folder_unusable" if name == "folder" else "bad_request", name)
        if "folder" in wanted:
            wanted = wanted | {"folder": str(usable_folder(Path(wanted["folder"])))}
        with self._lock:
            self._chosen |= wanted
            write_json(self._settings_file, self._chosen)
        self._moved("settings")
        return self.settings()

    @property
    def folder(self) -> Path:
        return Path(self.settings()["folder"])

    # --- History ---

    def history(self) -> list[dict]:
        with self._lock:
            links = [link | {"saved": list(link["saved"])} for link in self._links]
        present = present_files({file for link in links for piece in link["saved"] for file in piece["files"]})
        covers = {path.stem for path in self.covers.glob("*.jpg")}
        return [
            link | {
                "cover": link["id"] in covers,
                "saved": [
                    piece | {"files": len(piece["files"]), "missing": not present.intersection(piece["files"])}
                    for piece in link["saved"]
                ],
            }
            for link in links
        ]

    def find(self, url: str) -> dict | None:
        """What is known about a link that was used before."""
        with self._lock:
            return self._find(link_id(url))

    def remember(self, about: dict) -> str:
        """Put a link at the top of the history. The same address always stays one entry."""
        link = link_id(about["url"])
        with self._lock:
            known = self._find(link)
            if known:
                self._links.remove(known)
            self._links.insert(0, about | {"id": link, "at": time.time(), "saved": known["saved"] if known else []})
            for forgotten in self._links[KEPT_LINKS:]:
                self._remove_cover(forgotten)
            del self._links[KEPT_LINKS:]
            self._save_history()
        return link

    def keep(self, about: dict, piece: dict) -> str:
        """Note what was saved from a link. Returns the id of the piece."""
        with self._lock:
            saved = self._find(self.remember(about))["saved"]
            same = [old for old in saved if all(old[key] == piece[key] for key in ("kind", "choice", "part"))]
            if about["list"] and same:  # the files of a list are kept together
                old = same[0]
                saved.remove(old)
                piece = piece | {
                    "id": old["id"],
                    "label": piece["label"] if piece["label"] == old["label"] else piece["asked"],
                    "size": (old["size"] or 0) + (piece["size"] or 0),
                    "files": old["files"] + piece["files"],
                }
            else:
                for old in same:
                    if not present_files(set(old["files"])):
                        saved.remove(old)
                piece = piece | {"id": uuid.uuid4().hex}
            saved.append({key: value for key, value in piece.items() if key != "asked"} | {"at": time.time()})
            self._save_history()
        return piece["id"]

    def files(self, piece_id: str) -> list[str]:
        with self._lock:
            pieces = (piece for link in self._links for piece in link["saved"])
            return next((list(piece["files"]) for piece in pieces if piece["id"] == piece_id), [])

    def forget(self, action: str, link: str | None, piece: str | None) -> None:
        """Remove from the history. The saved files themselves are never touched."""
        with self._lock:
            link = self._find(link)
            if action == "clear":
                gone, self._links = self._links, []
            elif action == "remove" and link:
                gone = [link]
                self._links.remove(link)
            elif action == "remove-piece" and link:
                gone = []
                link["saved"] = [saved for saved in link["saved"] if saved["id"] != piece]
            else:
                raise Problem("bad_request", action)
            for link in gone:
                self._remove_cover(link)
            self._save_history()

    def cover(self, link: str) -> Path:
        """Where the little picture of a link is, if there is one."""
        if not re.fullmatch("[0-9a-f]{16}", link):
            raise Problem("bad_request", "link")
        return self.covers / f"{link}.jpg"

    def cover_saved(self) -> None:
        self._moved("library")

    def _remove_cover(self, link: dict) -> None:
        try:
            self.cover(link["id"]).unlink(missing_ok=True)
        except OSError:  # something is looking at it right now; one picture too many does no harm
            pass

    def _find(self, link: str | None) -> dict | None:
        return next((known for known in self._links if known["id"] == link), None)

    def _save_history(self) -> None:
        write_json(self._history_file, {"links": self._links})
        self._moved("library")

    def _moved(self, counter: str) -> None:
        with self._lock:
            self.counters = self.counters | {counter: self.counters[counter] + 1}
        self._announce()


def link_id(url: str) -> str:
    """The same address is the same entry, also after it was removed and pasted again."""
    return hashlib.sha256(url.encode()).hexdigest()[:16]


# --- Checks ------------------------------------------------------------------


def _allowed(name: str, value: object) -> bool:
    if name == "folder":
        return isinstance(value, str) and Path(value).is_absolute()
    return any(value is option or (type(value) is str and value == option) for option in CHOICES.get(name, ()))


def _valid_link(link: object) -> bool:
    return _fits(link, LINK) and all(
        _fits(piece, PIECE) and piece["files"] and all(isinstance(file, str) for file in piece["files"])
        for piece in link["saved"]
    )


def _fits(found: object, shape: dict) -> bool:
    return isinstance(found, dict) and all(name in found and isinstance(found[name], kind) for name, kind in shape.items())


def usable_folder(folder: Path) -> Path:
    """Create the folder if needed and prove that files can be saved there."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except (OSError, ValueError) as error:
        raise Problem("folder_unusable", str(error)) from error
    return folder


def present_files(files: set[str]) -> set[str]:
    """Which of these files still exist. Looks once into every folder, not once for every file."""
    folders: dict[str, set[str]] = {}
    for file in files:
        folders.setdefault(os.path.dirname(file), set()).add(file)
    if not folders:
        return set()
    pool = ThreadPoolExecutor(min(len(folders), 16), thread_name_prefix="look")
    answers = {pool.submit(_names_in, folder): inside for folder, inside in folders.items()}
    answered, waiting = wait(answers, timeout=DRIVE_PATIENCE)
    pool.shutdown(wait=False)
    present = {file for answer in waiting for file in answers[answer]}
    for answer in answered:
        names = answer.result()
        present |= {file for file in answers[answer] if os.path.basename(file).casefold() in names}
    return present


def _names_in(folder: str) -> set[str]:
    try:
        return {name.casefold() for name in os.listdir(folder)}
    except OSError:
        return set()


# --- Files -------------------------------------------------------------------


def read_json(file: Path) -> dict:
    """Read a file of ours. A damaged one is put aside, and the program starts fresh."""
    try:
        found = json.loads(patiently(lambda: file.read_text("utf-8")))
        if isinstance(found, dict):
            return found
    except FileNotFoundError:
        return {}
    except ValueError:
        pass
    patiently(lambda: os.replace(file, file.with_suffix(".damaged.json")))
    return {}


def write_json(file: Path, content: dict) -> None:
    """Replace the file in one step, so that a crash never leaves half of it.

    If that fails, for example because the disk is full, the program goes on with what it has in memory.
    """
    try:
        fresh = file.with_suffix(".new.json")
        with fresh.open("w", encoding="utf-8") as target:
            json.dump(content, target, ensure_ascii=False, indent=1)
            target.flush()
            os.fsync(target.fileno())
        patiently(lambda: os.replace(fresh, file))
    except OSError:
        write_down()


def patiently(action: Callable[[], object]) -> object:
    """Try for two seconds: virus scanners hold new files for a moment."""
    for _ in range(20):
        try:
            return action()
        except PermissionError:
            time.sleep(0.1)
    return action()


def windows_language() -> str:
    """The language that Windows itself is shown in, if the program speaks it."""
    return LANGUAGES.get(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF, "en")


def downloads_folder() -> Path:
    """The real Downloads folder, even if it was moved to another drive."""
    folder_id = uuid.UUID("374DE290-123F-4565-9164-39C4925E467B").bytes_le
    path = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(folder_id, 0, None, ctypes.byref(path)) == 0:
        try:
            return Path(path.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(path)
    return Path.home() / "Downloads"
