"""Only a part of a video or a song: finds and fetches just the pieces it needs, and cuts exactly.

An MP4 file that is made for streaming has an index at its start (a box called `sidx`), which says
where the pieces of the file are and which seconds they play.
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from problems import Problem

if TYPE_CHECKING:
    import yt_dlp
    from yt_dlp.networking import Response

START = 64 * 1024  # bytes; the header and the index are nearly always inside
STRETCH = 10 * 1024 * 1024  # bytes asked for at a time; YouTube slows down whoever asks for more
BLOCK = 128 * 1024
SHORTEST = 0.1  # seconds
RUN_UP = 10  # seconds before the part from which ffmpeg starts to read a whole file


@dataclass
class Pieces:
    """The bytes of a stream that a part needs: the header, and one stretch of pieces."""

    header: bytes
    first: int
    last: int

    @property
    def size(self) -> int:
        return len(self.header) + self.last - self.first + 1


def check(part: list, seconds: float | None) -> None:
    """Make sure that a part makes sense."""
    if len(part) != 2 or not all(type(moment) in (int, float) for moment in part):
        raise Problem("bad_part")
    start, end = part
    if not 0 <= start <= end - SHORTEST or seconds and end > seconds + 1:
        raise Problem("bad_part")


# --- Fetching ------------------------------------------------------------------


def open_range(ydl: yt_dlp.YoutubeDL, stream: dict, first: int, last: int) -> Response:
    """Ask for some bytes of a file."""
    from yt_dlp.networking import Request

    headers = (stream.get("http_headers") or {}) | {"Range": f"bytes={first}-{last}", "Accept-Encoding": "identity"}
    reply = ydl.urlopen(Request(stream["url"], headers=headers))
    if reply.status != 206:
        reply.close()
        raise ValueError("the server only sends whole files")
    return reply


def pieces_for(ydl: yt_dlp.YoutubeDL, stream: dict, part: list) -> Pieces | None:
    """Read the index of a stream. None if it has no index, so that all of it is needed."""
    try:
        with open_range(ydl, stream, 0, START - 1) as reply:
            data = reply.read()
    except ValueError:
        return None
    for kind, start, end in boxes(data):
        if kind != b"sidx":
            continue
        if end > len(data):  # a very long video
            with open_range(ydl, stream, len(data), end - 1) as reply:
                data += reply.read()
        needed = [piece for piece in read_index(data, start, end) if piece[1] > part[0] - 0.5 and piece[0] < part[1] + 0.5]
        return Pieces(data[:start - 8], needed[0][2], needed[-1][3]) if needed else None
    return None


def fetch(ydl: yt_dlp.YoutubeDL, stream: dict, pieces: Pieces, file: Path, count: Callable[[int], None]) -> None:
    """Fetch the pieces, or the rest of them after a pause. `count` is told how many bytes there are."""
    with file.open("ab") as target:
        if target.tell() < len(pieces.header):
            target.seek(0)
            target.truncate()
            target.write(pieces.header)
        while left := pieces.size - target.tell():
            first = pieces.last + 1 - left
            with open_range(ydl, stream, first, min(first + STRETCH - 1, pieces.last)) as reply:
                while block := reply.read(BLOCK):
                    target.write(block)
                    count(target.tell())
            if pieces.size - target.tell() == left:
                raise Problem("offline", "the server sent nothing")


def boxes(data: bytes, start: int = 0, end: int | None = None) -> Iterator[tuple[bytes, int, int]]:
    """An MP4 file is a row of boxes. Yields the kind of each, where its content starts and where it ends."""
    end = len(data) if end is None else min(end, len(data))
    while start + 16 <= end:
        size, kind = struct.unpack_from(">I4s", data, start)
        content = start + 8
        if size == 1:  # one over 4 GB
            size, content = struct.unpack_from(">Q", data, content)[0], content + 8
        if size < content - start:
            return
        yield kind, content, start + size
        start += size


def read_index(data: bytes, start: int, end: int) -> list[tuple[float, float, int, int]]:
    """From when to when each piece plays, and its first and last byte."""
    wide = data[start]  # version 1 has room for larger numbers
    scale = struct.unpack_from(">I", data, start + 8)[0]
    time, gap = struct.unpack_from(">QQ" if wide else ">II", data, start + 12)
    at = start + (28 if wide else 20)
    count = struct.unpack_from(">H", data, at + 2)[0]
    position = end + gap
    pieces = []
    for size, length, _ in struct.iter_unpack(">III", data[at + 4:at + 4 + 12 * count]):
        if size >> 31:  # an index of more indexes
            return []
        pieces.append((time / scale, (time + length) / scale, position, position + size - 1))
        time += length
        position += size
    return pieces


# --- Measuring -------------------------------------------------------------------


def measure(ydl: yt_dlp.YoutubeDL, stream: dict) -> tuple[int | None, float | None]:
    """Size and length of a file, from its first bytes."""
    try:
        with open_range(ydl, stream, 0, 4095) as reply:
            size = reply.headers["Content-Range"].rpartition("/")[2]
            return int(size), seconds_in(reply.read())
    except Exception:  # both are only shown, so it is fine not to know them
        return None, None


def seconds_in(data: bytes) -> float | None:
    """How long an MP4 file plays."""
    for kind, start, end in boxes(data):
        if kind == b"sidx" and end <= len(data):
            pieces = read_index(data, start, end)
            return pieces[-1][1] if pieces else None
        if kind == b"moov":
            for inner, start, _ in boxes(data, start, end):
                if inner == b"mvhd":
                    wide = data[start]
                    scale, length = struct.unpack_from(">IQ" if wide else ">II", data, start + (20 if wide else 12))
                    if scale and length:
                        return length / scale
    return None


# --- Cutting ---------------------------------------------------------------------
# Times stay those of the whole video (-copyts), so it doesn't matter which pieces are there.


def inputs(files: list[tuple[Path, bool]], part: list | None) -> list[object]:
    """What ffmpeg reads. Each file comes with whether it is a whole one."""
    arguments: list[object] = ["-copyts"] if part else []
    for file, whole in files:
        if part and whole:
            arguments += ["-ss", max(0, part[0] - RUN_UP)]
        arguments += ["-i", file]
    return arguments


def cut_picture(part: list) -> list[object]:
    start, end = part
    even = "crop=trunc(iw/2)*2:trunc(ih/2)*2"  # H.264 can't have an odd number of pixels
    return ["-vf", f"trim={start}:{end},setpts=PTS-{start}/TB,{even}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", 18, "-pix_fmt", "yuv420p"]


def cut_sound(part: list) -> list[object]:
    start, end = part
    return ["-af", f"atrim={start}:{end},asetpts=PTS-{start}/TB"]
