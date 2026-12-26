"""ffmpeg ends together with the program, even when that crashes."""

import subprocess
import sys

from . import FFMPEG, PROGRAM, TestCase, needs_ffmpeg

LONG_WORK = """
import sys
sys.path.insert(0, sys.argv[1])
import media
print("starting", flush=True)
media.run(sys.argv[2], ["-re", "-f", "lavfi", "-i", "testsrc2=size=64x36:rate=5", "-t", 30, sys.argv[3]])
"""


@needs_ffmpeg
class Leash(TestCase):
    def test_nothing_goes_on_after_a_crash(self):
        film = self.folder / "film.mkv"
        program = subprocess.Popen(
            [sys.executable, "-c", LONG_WORK, PROGRAM, FFMPEG, film], stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(program.stdout.close)
        program.stdout.readline()
        self.wait_until(film.exists)
        program.kill()
        program.wait()
        self.wait_until(lambda: self.can_be_removed(film), 5)

    @staticmethod
    def can_be_removed(file) -> bool:
        """Windows refuses this while ffmpeg still has the file open."""
        try:
            file.unlink()
        except PermissionError:
            return False
        return True
