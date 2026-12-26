"""Tests for the program. They need no internet and take about a minute:  python -m unittest

Needs yt-dlp. The tests that make real files also need ffmpeg, in the folder tools or on PATH, and are skipped without it.
"""

import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

PROGRAM = Path(__file__).resolve().parent.parent / "program"
sys.path.insert(0, str(PROGRAM))
sys.dont_write_bytecode = True  # keeps the source folder clean

from library import patiently  # noqa: E402

FFMPEG = shutil.which("ffmpeg", path=PROGRAM.parent / "tools") or shutil.which("ffmpeg")
needs_ffmpeg = unittest.skipUnless(FFMPEG, "there is no ffmpeg")


class TestCase(unittest.TestCase):
    """Every test gets an empty folder of its own."""

    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="downloader-test-")).resolve()
        # A program that was just stopped may hold its files a moment longer.
        self.addCleanup(patiently, lambda: shutil.rmtree(self.folder))

    def wait_until(self, condition, seconds: float = 20) -> None:
        end = time.monotonic() + seconds
        while not condition():
            self.assertLess(time.monotonic(), end, "waited too long")
            time.sleep(0.01)


def wait_for_threads(*names: str) -> None:
    """Let what still runs in the background come to its end."""
    for thread in threading.enumerate():
        if thread.name in names:
            thread.join(10)


def ffmpeg(*arguments: object) -> str:
    """Run ffmpeg and return what it says."""
    done = subprocess.run([FFMPEG, "-nostdin", "-y", *map(str, arguments)], capture_output=True)
    return done.stderr.decode("utf-8", "replace")
