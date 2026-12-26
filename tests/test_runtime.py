import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import runtime
from problems import Problem
from runtime import Runtime, version_in

from . import PROGRAM, TestCase, wait_for_threads

CAME_WITH_THE_PROGRAM = "2026.01.01"
WORKING = """from . import version

class YoutubeDL:
    def __init__(self, options): pass
    def get_info_extractor(self, name): return name
"""
BROKEN = "raise RuntimeError('This version is broken.')\n"
NAMES = "class Request: pass\nclass Response: pass\n"  # of yt_dlp.networking, which the program uses
QUICK_TRIAL = "import sys; sys.path[:0] = sys.argv[1:]; import yt_dlp"  # the real one wants a real yt-dlp


def package(version: str, code: str = WORKING) -> dict[str, str]:
    """The files of a pretend yt-dlp."""
    return {"yt_dlp/__init__.py": code, "yt_dlp/networking.py": NAMES, "yt_dlp/version.py": f"__version__ = '{version}'\n"}


def write(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, "utf-8")


class PyPI:
    """A pretend package index."""

    def __init__(self) -> None:
        index = self
        self.answers: dict[str, bytes] = {}
        self.asked: list[str] = []
        self.gate = threading.Event()  # while it is closed, nothing that ends like this is answered:
        self.held = ""
        self.gate.set()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_: object) -> None:
                pass

            def do_GET(self) -> None:
                index.asked.append(self.path)
                if self.path.endswith(index.held):
                    index.gate.wait(20)
                answer = index.answers.get(self.path)
                self.send_response(200 if answer else 404)
                if answer and self.path.endswith("json") and self.headers["Accept-Encoding"] == "gzip":  # like the real one
                    answer = gzip.compress(answer)
                    self.send_header("Content-Encoding", "gzip")
                self.end_headers()
                self.wfile.write(answer or b"")

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.address = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.gate.set()
        self._server.shutdown()
        self._server.server_close()

    def publish(self, version: str, code: str = WORKING, python: str = ">=3.10", damaged: bool = False) -> None:
        about = "Name: yt-dlp\nRequires-Dist: yt-dlp-ejs==0.9.0; extra == 'default'\n"
        files = package(version, code) | {f"yt_dlp-{version}.dist-info/METADATA": about}
        self._add("yt-dlp", "/yt-dlp/json", version, files, python, damaged)
        self._add("yt-dlp-ejs", "/yt-dlp-ejs/0.9.0/json", "0.9.0", {"yt_dlp_ejs/__init__.py": ""}, ">=3.10")

    def _add(self, name: str, page: str, version: str, files: dict[str, str], python: str, damaged: bool = False) -> None:
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as archive:
            for file, text in files.items():
                archive.writestr(file, text)
        wheel, place = packed.getvalue(), f"/{name}-{version}-py3-none-any.whl"
        self.answers[place] = wheel[:-10] if damaged else wheel
        self.answers[page] = json.dumps({"info": {"version": version, "requires_python": python}, "urls": [
            {"filename": f"{name}-{version}.tar.gz", "url": "http://127.0.0.1:9/never", "digests": {"sha256": ""}},
            {"filename": place[1:], "url": self.address + place, "digests": {"sha256": hashlib.sha256(wheel).hexdigest()}},
        ]}).encode()


class Starting(TestCase):
    def setUp(self):
        super().setUp()
        self.pypi = PyPI()
        self.addCleanup(self.pypi.close)
        self.data = self.folder / "data"
        self.data.mkdir()
        self.engines = self.folder / "engine"
        self.tools = self.folder / "program" / "tools"
        write(self.tools, {"ffmpeg.exe": "", "node.exe": ""})
        write(self.folder, {"trial.py": QUICK_TRIAL})
        write(self.folder / "site", package(CAME_WITH_THE_PROGRAM))
        self.path = list(sys.path)
        for patch in (
            mock.patch("runtime.INDEX", self.pypi.address), mock.patch("runtime.SITE", self.folder / "site"),
            mock.patch("runtime.TRIAL", self.folder / "trial.py"),
            mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules), mock.patch.dict(os.environ),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch("runtime.write_down")
        self.written = patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(wait_for_threads, "prepare", "update")

    def start(self) -> Runtime:
        """Like another start of the program."""
        sys.path[:] = self.path
        for name in [name for name in sys.modules if name.partition(".")[0] in ("yt_dlp", "yt_dlp_ejs", "player")]:
            del sys.modules[name]
        self.pypi.asked.clear()
        started = Runtime(self.data, self.tools, lambda: None)
        started.start()
        wait_for_threads("prepare")
        return started

    def folders(self) -> dict[str, list[str]]:
        """What is in the folder of the newer versions."""
        return {folder.name: sorted(file.name for file in folder.glob("*") if file.is_file()) for folder in self.engines.glob("*")}


class NewerVersions(Starting):
    def test_a_newer_one_is_fetched_and_used_at_once(self):
        self.pypi.publish("2099.01.02")
        started = self.start()
        self.assertEqual(started.public(), {"state": "ready", "engine": "2099.01.02"})
        self.assertEqual(sys.modules["yt_dlp"].__file__, str(self.engines / "2099.01.02" / "yt_dlp" / "__init__.py"))
        self.assertTrue((self.engines / "2099.01.02" / "yt_dlp_ejs" / "__init__.py").is_file())
        self.assertEqual(self.folders(), {"2099.01.02": ["ok"]})
        self.assertEqual(self.start().engine, "2099.01.02")
        self.assertEqual(self.pypi.asked, [])  # not again on the same day
        self.written.assert_not_called()

    def test_it_asks_once_a_day(self):
        self.pypi.publish(CAME_WITH_THE_PROGRAM)
        self.start()
        self.assertEqual(self.pypi.asked, ["/yt-dlp/json"])
        check = self.data / "last-update-check"
        for hours, asked in {1: 0, 19: 0, 21: 1, -5: 1}.items():  # the last one: somebody has changed the clock
            os.utime(check, (time.time(), time.time() - hours * 3600))
            self.assertEqual(self.start().engine, CAME_WITH_THE_PROGRAM)
            self.assertEqual(len(self.pypi.asked), asked, hours)
        self.assertEqual(self.folders(), {})

    def test_a_damaged_download_is_thrown_away(self):
        self.pypi.publish("2099.01.02", damaged=True)
        self.assertEqual(self.start().public(), {"state": "ready", "engine": CAME_WITH_THE_PROGRAM})
        self.assertEqual(self.folders(), {})
        self.written.assert_called_once()
        self.pypi.publish("2099.01.02")
        self.assertEqual(self.start().engine, "2099.01.02")

    def test_one_for_another_python_is_not_fetched(self):
        self.pypi.publish("2099.01.02", python=">=99")
        self.assertEqual(self.start().engine, CAME_WITH_THE_PROGRAM)
        self.assertEqual(self.pypi.asked, ["/yt-dlp/json"])
        self.written.assert_not_called()

    def test_without_internet(self):
        with mock.patch("runtime.INDEX", "http://127.0.0.1:9"):
            self.assertEqual(self.start().public(), {"state": "ready", "engine": CAME_WITH_THE_PROGRAM})
        self.written.assert_not_called()
        self.pypi.publish("2099.01.02")
        self.assertEqual(self.start().engine, "2099.01.02")  # asked again at the next start

    def test_what_takes_long_is_for_the_next_start(self):
        for version, slow in {"2099.01.02": "/yt-dlp/json", "2099.01.03": ".whl"}.items():
            with self.subTest(slow):
                self.pypi.publish(version)
                self.pypi.held = slow
                self.pypi.gate.clear()
                (self.data / "last-update-check").unlink(missing_ok=True)
                with mock.patch("runtime.PATIENCE", 0.1 if slow.endswith("json") else 10), mock.patch("runtime.FETCHING", 0.1):
                    started = self.start()
                self.assertEqual(started.state, "ready")
                self.assertNotEqual(started.engine, version)
                self.pypi.gate.set()
                wait_for_threads("update")
                self.assertEqual(self.folders()[version], ["ok"])
                self.assertEqual(self.start().engine, version)

    def test_a_version_that_does_not_start_is_fetched_only_once(self):
        self.pypi.publish("2099.01.02", BROKEN)
        for wheels in (2, 0):
            self.assertEqual(self.start().public(), {"state": "ready", "engine": CAME_WITH_THE_PROGRAM})
            self.assertEqual(len([page for page in self.pypi.asked if page.endswith(".whl")]), wheels)
            self.assertEqual(self.folders(), {"2099.01.02": ["bad"]})
        self.written.assert_called_once()
        self.pypi.publish("2099.01.03")
        (self.data / "last-update-check").unlink()
        self.assertEqual(self.start().engine, "2099.01.03")
        self.assertEqual(self.folders(), {"2099.01.03": ["ok"]})

    def test_a_version_that_does_not_work_in_the_program(self):
        self.pypi.publish(CAME_WITH_THE_PROGRAM)
        without_names = {"yt_dlp/networking.py": ""}
        for version, files in {"2099.01.02": package("2099.01.02", BROKEN), "2099.01.03": package("2099.01.03") | without_names}.items():
            write(self.engines / version, files | {"ok": ""})
            self.assertEqual(self.start().public(), {"state": "ready", "engine": CAME_WITH_THE_PROGRAM})
            self.assertEqual(self.folders()[version], ["bad"])
            self.assertNotIn(str(self.engines / version), sys.path)
        self.assertEqual(self.written.call_count, 2)

    def test_what_is_not_needed_any_more_is_removed(self):
        for version in ("2025.12.31", "2026.02.02", "2026.03.03"):
            write(self.engines / version, package(version) | {"ok": ""})
        write(self.engines / "2026.04.04", {"bad": ""})
        write(self.engines / "2026.05.05.tmp", package("2026.05.05"))
        self.pypi.publish("2026.03.03")
        self.assertEqual(self.start().engine, "2026.03.03")
        self.assertEqual(self.folders(), {"2026.03.03": ["ok"], "2026.04.04": ["bad"]})

    def test_a_disk_that_cannot_be_written_is_noted(self):
        self.engines.write_text("in the way")
        self.pypi.publish("2099.01.02")
        self.assertEqual(self.start().public(), {"state": "ready", "engine": CAME_WITH_THE_PROGRAM})
        self.written.assert_called_once()

    def test_which_python_fits(self):
        now, fits = sys.version_info, runtime._fits_python
        for wanted in ("", ">=3.10", ">=3.10,<4", f">={now[0]}.{now[1]}", "!=3.9.*, >=3", f"<={now[0]}.{now[1]}"):
            self.assertTrue(fits(wanted), wanted)
        for wanted in (">=99", f">{now[0]}.{now[1]}", f">=3.10,<{now[0]}.{now[1]}", "~=2.7"):
            self.assertFalse(fits(wanted), wanted)


class Tools(Starting):
    def setUp(self):
        super().setUp()
        self.pypi.publish(CAME_WITH_THE_PROGRAM)
        for tool in self.tools.iterdir():
            tool.unlink()
        self.packed = self.tools.with_name("tools.tar.xz")

    def pack(self, *names: str) -> None:
        with tarfile.open(self.packed, "w:xz") as archive:
            for name in names:
                about = tarfile.TarInfo(name)
                about.size = 100_000
                archive.addfile(about, io.BytesIO(os.urandom(about.size)))

    def fails(self) -> str:
        """Start, and return what was written down about it."""
        self.written.side_effect = lambda: reasons.append(str(sys.exception()))
        reasons: list[str] = []
        started = self.start()
        self.assertEqual(started.public()["state"], "failed")
        with self.assertRaises(Problem) as caught:
            started.wait()
        self.assertEqual((caught.exception.code, len(reasons)), ("not_ready", 1))
        return reasons[0]

    def test_they_are_unpacked_once(self):
        self.pack("ffmpeg.exe", "node.exe")
        write(self.tools.with_name("tools.tmp"), {"ffmpeg.exe": "from an earlier start that was interrupted"})
        self.assertEqual(self.start().state, "ready")
        self.assertEqual({tool.name: tool.stat().st_size for tool in self.tools.iterdir()}, {"ffmpeg.exe": 100_000, "node.exe": 100_000})
        self.assertFalse(self.tools.with_name("tools.tmp").exists())
        self.packed.write_bytes(b"not looked at any more")
        self.assertEqual(self.start().state, "ready")

    def test_a_damaged_archive(self):
        self.pack("ffmpeg.exe", "node.exe")
        whole = self.packed.read_bytes()
        self.packed.write_bytes(whole[:len(whole) // 2])
        self.assertRegex(self.fails(), "(?i)compressed|end-of-stream|unexpected end")
        self.packed.write_bytes(whole)
        self.assertEqual(self.start().state, "ready")

    def test_missing_ones(self):
        self.assertIn("ffmpeg.exe and node.exe are not in", self.fails())
        self.pack("ffmpeg.exe")
        self.assertIn("ffmpeg.exe and node.exe are not in", self.fails())


class Installed(TestCase):
    """With the real yt-dlp."""

    def test_from_source_it_is_the_one_that_comes_with_the_program(self):
        import yt_dlp

        with mock.patch("runtime.SITE", self.folder / "nowhere"):
            self.assertEqual([version_in(folder) for folder in runtime._bundled()], [yt_dlp.version.__version__])
        self.assertEqual(version_in(self.folder), "")

    def test_the_trial(self):
        real = Path(sys.modules["yt_dlp"].__file__).parent
        missing = "import sys; sys.path.pop(0); del sys.modules['yt_dlp']; import yt_dlp; del yt_dlp.YoutubeDL.{}\n"
        write(self.folder / "new", {"yt_dlp/__init__.py": missing.format("process_ie_result")})
        for folder, works in {self.folder: True, self.folder / "new": False}.items():
            command = [sys.executable, "-I", "-B", runtime.TRIAL, folder, real.parent, PROGRAM]
            tried = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(tried.returncode == 0, works, tried.stderr)
        self.assertIn("process_ie_result", tried.stderr)
