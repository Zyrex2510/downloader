"""Gets yt-dlp and the tools ready, in the background of every start.

YouTube changes often, and an old yt-dlp stops working. Newer versions are fetched from PyPI
into `engine/<version>` next to the data folder; the one that came with the program stays as it is.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import URLError

import web
from library import patiently
from problems import Problem, write_down

SITE = Path(__file__).resolve().parent.parent / "site"  # the packages that came with the program
INDEX = "https://pypi.org/pypi"
CHECK_EVERY = 20 * 3600  # seconds
PATIENCE = 3  # seconds a start waits to hear whether there is a newer version
FETCHING = 8  # seconds it then waits for that version
TRIAL = Path(__file__).with_name("trial.py")


class Runtime:
    def __init__(self, data: Path, tools: Path, announce: Callable[[], None]) -> None:
        self.tools = tools
        self.ffmpeg = tools / "ffmpeg.exe"
        self.node = tools / "node.exe"
        self.cache = data / "cache"  # for yt-dlp, which would otherwise use the person's own folder
        self.state = "preparing"  # then ready or failed
        self.engine = ""  # the version of yt-dlp in use
        self._engines = data.parent / "engine"
        self._last_check = data / "last-update-check"
        self._announce = announce
        self._prepared = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._prepare, name="prepare", daemon=True).start()

    def wait(self) -> None:
        """Everything that needs yt-dlp or the tools calls this first."""
        self._prepared.wait()
        if self.state != "ready":
            raise Problem("not_ready", "See error.log.")

    def public(self) -> dict:
        return {"state": self.state, "engine": self.engine}

    def _prepare(self) -> None:
        try:
            with ThreadPoolExecutor(1) as pool:
                unpacking = pool.submit(self._unpack_tools)
                web.trust_more_certificates()
                for unfinished in self._engines.glob("*.tmp"):
                    shutil.rmtree(unfinished, ignore_errors=True)
                if self._check_is_due():
                    answered = threading.Event()
                    updating = threading.Thread(target=self._update, args=[answered], name="update", daemon=True)
                    updating.start()
                    if answered.wait(PATIENCE):
                        updating.join(FETCHING)  # a slower one goes on, and is used from the next start
                self.engine = self._import_newest()
                unpacking.result()  # tells here what went wrong with it
            if not (self.ffmpeg.is_file() and self.node.is_file()):
                raise FileNotFoundError(f"ffmpeg.exe and node.exe are not in {self.tools}")
            self.state = "ready"
        except Exception:
            write_down()
            self.state = "failed"
        self._prepared.set()
        self._announce()
        self._remove_old_engines()

    # --- Tools ---

    def _unpack_tools(self) -> None:
        packed = self.tools.with_name("tools.tar.xz")
        if self.ffmpeg.is_file() and self.node.is_file() or not packed.is_file():
            return
        fresh = self.tools.with_name("tools.tmp")
        shutil.rmtree(fresh, ignore_errors=True)
        with tarfile.open(packed) as archive:
            archive.extractall(fresh, filter="data")
        shutil.rmtree(self.tools, ignore_errors=True)
        patiently(lambda: os.rename(fresh, self.tools))

    # --- Newer versions of yt-dlp ---

    def _check_is_due(self) -> bool:
        try:
            return not 0 <= time.time() - self._last_check.stat().st_mtime < CHECK_EVERY
        except FileNotFoundError:
            return True

    def _update(self, answered: threading.Event) -> None:
        try:
            latest = _ask("yt-dlp")
            answered.set()
            version = latest["info"]["version"]
            known = [_number(folder.name) for folder in self._engines.glob("*") if folder.is_dir()]
            newest = max([_number(version_in(folder)) for folder in _bundled()] + known, default=())
            if _number(version) > newest and _fits_python(latest["info"]["requires_python"] or ""):
                self._fetch(version, latest)
            self._last_check.touch()
        except (URLError, TimeoutError, ConnectionError):  # offline or blocked: the next start tries again
            pass
        except Exception:
            write_down()
        finally:
            answered.set()

    def _fetch(self, version: str, latest: dict) -> None:
        fresh = self._engines / f"{version}.tmp"
        _unzip(_wheel(latest), fresh)
        # Solves YouTube's puzzles, and only the exact version that yt-dlp names will do.
        about = next(fresh.glob("yt_dlp-*.dist-info/METADATA")).read_text("utf-8")
        solver = re.search(r"^Requires-Dist: yt-dlp-ejs==([\w.]+)", about, re.MULTILINE)
        if solver:
            _unzip(_wheel(_ask(f"yt-dlp-ejs/{solver[1]}")), fresh)
        tried = subprocess.run(
            [sys.executable, "-I", str(TRIAL), str(fresh), str(SITE), str(TRIAL.parent)],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if tried.returncode:
            shutil.rmtree(fresh, ignore_errors=True)
            self._mark_bad(self._engines / version)
            raise ImportError(f"yt-dlp {version} doesn't work: {tried.stderr.decode(errors='replace')}")
        (fresh / "ok").touch()
        patiently(lambda: os.rename(fresh, self._engines / version))

    def _import_newest(self) -> str:
        usable = [folder for folder in self._engines.glob("*") if (folder / "ok").is_file()]
        bundled = _bundled()
        for folder in sorted(usable + bundled, key=lambda folder: _number(version_in(folder)), reverse=True):
            sys.path.insert(0, str(folder))
            try:
                import player  # here and not at the top, because which yt-dlp it builds on gets decided here
                import yt_dlp

                player.Downloader({"quiet": True}).get_info_extractor("Youtube")
                return yt_dlp.version.__version__
            except Exception:
                if folder in bundled:
                    raise
                write_down()
                sys.path.remove(str(folder))
                for name in [name for name in sys.modules if name.partition(".")[0] in ("yt_dlp", "yt_dlp_ejs", "player")]:
                    del sys.modules[name]
                self._mark_bad(folder)
        raise ModuleNotFoundError("yt_dlp")

    def _mark_bad(self, folder: Path) -> None:
        """Keep only a note, so that a version that doesn't work isn't fetched again."""
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "bad").touch()

    def _remove_old_engines(self) -> None:
        for folder in self._engines.glob("*"):
            if folder.suffix != ".tmp" and _number(folder.name) < _number(self.engine):
                shutil.rmtree(folder, ignore_errors=True)


# --- Helpers -----------------------------------------------------------------


def _bundled() -> list[Path]:
    """The folder of the yt-dlp that came with the program."""
    if SITE.is_dir():
        return [SITE]
    found = importlib.util.find_spec("yt_dlp")  # running from source
    return [Path(found.origin).parent.parent] if found else []


def version_in(folder: Path) -> str:
    try:
        text = (folder / "yt_dlp" / "version.py").read_text("utf-8")
    except FileNotFoundError:
        return ""
    found = re.search(r"__version__ = '([\d.]+)'", text)
    return found[1] if found else ""


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def _fits_python(wanted: str) -> bool:
    """Whether this Python satisfies something like ">=3.10,<4"."""
    for rule in filter(None, wanted.split(",")):
        sign, number = re.match(r"\s*([<>=!~]+)\s*([\d.]+)", rule).groups()
        limit = _number(number)
        mine = sys.version_info[:len(limit)]
        fits = {">=": mine >= limit, "<": mine < limit, "!=": mine != limit, ">": mine > limit, "<=": mine <= limit}
        if not fits.get(sign, False):
            return False
    return True


def _ask(package: str) -> dict:
    return json.loads(web.get(f"{INDEX}/{package}/json", timeout=4))


def _wheel(about: dict) -> bytes:
    """Download a package and make sure it is exactly the file that PyPI describes."""
    file = next(file for file in about["urls"] if file["filename"].endswith("-none-any.whl"))
    content = web.get(file["url"], timeout=20)
    if hashlib.sha256(content).hexdigest() != file["digests"]["sha256"]:
        raise ValueError(f"{file['filename']} arrived damaged")
    return content


def _unzip(wheel: bytes, folder: Path) -> None:
    with zipfile.ZipFile(io.BytesIO(wheel)) as packed:
        packed.extractall(folder)
