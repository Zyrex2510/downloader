"""yt-dlp, except that it keeps YouTube's player script on disk.

The script has 3.4 MB, a thorough look-up needs it, and what is behind its address never changes.
Import this only after runtime.py has chosen the version of yt-dlp.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import threading
from pathlib import Path

import yt_dlp
from yt_dlp.networking import Request, Response

SCRIPT = re.compile(r"https://www\.youtube\.com/s/player/[\w-]+/[\w./-]+\.js")
KEPT = 4  # those that were used last; there is a new one every few days
_fetching = threading.Lock()


class Downloader(yt_dlp.YoutubeDL):
    def urlopen(self, request: Request | str) -> Response:
        address = str(getattr(request, "url", request))
        if not SCRIPT.fullmatch(address):
            return super().urlopen(request)
        folder = Path(self.params["cachedir"], "player")
        with _fetching:  # whoever needs it at the same time waits, and then finds it on the disk
            script = kept(folder, address)
            if script is None:
                with super().urlopen(request) as reply:
                    script = reply.read()  # raises an error if not all of it arrives
                    if "javascript" in (reply.headers.get("Content-Type") or ""):  # and not a page of some filter
                        keep(folder, address, script)
        return Response(io.BytesIO(script), address, {"Content-Type": "text/javascript; charset=utf-8"})


def kept(folder: Path, address: str) -> bytes | None:
    """The name of each file says what must be inside, so that a damaged one is noticed."""
    for file in folder.glob(f"{_hash(address.encode())}.*.js"):
        try:
            script = file.read_bytes()
            if file.stem.endswith(_hash(script)):
                os.utime(file)
                return script
            file.unlink()
        except OSError:
            continue
    return None


def keep(folder: Path, address: str, script: bytes) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        fresh = folder / "fresh.tmp"
        fresh.write_bytes(script)
        os.replace(fresh, folder / f"{_hash(address.encode())}.{_hash(script)}.js")
        for old in sorted(folder.glob("*.js"), key=os.path.getmtime, reverse=True)[KEPT:]:
            old.unlink()
    except OSError:  # the disk is full, or a virus scanner is looking at it: then it is fetched again next time
        pass


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:32]
