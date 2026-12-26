"""Runs ffmpeg: merging, converting, cutting and covers."""

from __future__ import annotations

import ctypes
import re
import subprocess
from collections.abc import Callable
from ctypes import wintypes
from pathlib import Path
from typing import TYPE_CHECKING

from problems import Problem

if TYPE_CHECKING:
    from jobs import Attempt

# No black window, and what the person is doing on the computer comes first.
QUIETLY = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
PROGRESS = re.compile(r"[a-z\d_]+=\s*\S*")

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateJobObjectW.restype = kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_char_p, wintypes.DWORD]
kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def _make_leash() -> int:
    """What Windows calls a job. Every process in it ends when this program ends, even if it crashes."""
    leash = kernel32.CreateJobObjectW(None, None)
    limits = bytearray(144)  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, of which only the flags are needed
    limits[16:20] = (0x2000).to_bytes(4, "little")  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    kernel32.SetInformationJobObject(leash, 9, bytes(limits), len(limits))
    return leash


LEASH = _make_leash()


def _tie(process: subprocess.Popen) -> None:
    handle = kernel32.OpenProcess(0x0101, False, process.pid)  # to end it, and to put it into a job
    if handle:
        kernel32.AssignProcessToJobObject(LEASH, handle)
        kernel32.CloseHandle(handle)


def run(
    ffmpeg: Path,
    arguments: list[object],
    attempt: Attempt | None = None,
    seconds: float | None = None,
    show: Callable[[float], None] = lambda done: None,
) -> None:
    """Run ffmpeg to its end. `show` is told how much of `seconds` is done, from 0 to 1."""
    command = [str(ffmpeg), "-nostdin", "-y", "-v", "error", "-progress", "pipe:1", *map(str, arguments)]
    said = []
    with subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", creationflags=QUIETLY,
    ) as process:
        _tie(process)
        try:
            if attempt:
                attempt.guard(process)  # pausing or cancelling ends it at once
            for line in process.stdout:
                if line.startswith("out_time_us=") and seconds and line[12:].strip().isdigit():
                    show(min(1.0, int(line[12:]) / 1e6 / seconds))
                elif not PROGRESS.fullmatch(line.strip()):
                    said.append(line.strip())
        except BaseException:
            process.kill()  # leaving this block waits for its end
            raise
    if attempt:
        attempt.check()
    if process.returncode:
        detail = " ".join(said[-3:]) or f"exit code {process.returncode}"
        raise Problem("disk_full" if "No space left" in detail else "ffmpeg", detail)


def save_small_cover(ffmpeg: Path, picture: bytes, file: Path) -> None:
    """Make the little JPG for the history."""
    source = file.with_suffix(".source")
    fresh = file.with_suffix(".new.jpg")
    source.write_bytes(picture)
    try:
        run(ffmpeg, ["-i", source, "-frames:v", 1, "-vf", "scale='min(480,iw)':-2", "-q:v", 4, fresh])
        fresh.replace(file)
    finally:
        source.unlink(missing_ok=True)
        fresh.unlink(missing_ok=True)
