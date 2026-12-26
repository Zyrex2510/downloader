"""A site on this computer, with real little videos, so that nothing here needs the internet."""

import copy
import re
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import yt_dlp

from engine import Engine
from jobs import Jobs
from library import Library
from reader import WAYS
from saver import Saver

from . import FFMPEG, TestCase, ffmpeg, wait_for_threads

ADDRESS = "https://example.com/film"
SECONDS = 12
BEGINNING = 600_000  # bytes; much less would stay in buffers and not reach the disk
SOUND = ["-f", "lavfi", "-i", f"sine=frequency=440:duration={SECONDS}"]
STREAMING = ["-movflags", "+frag_keyframe+empty_moov+default_base_moof+global_sidx"]  # in pieces, with an index
KNOWN = {  # what a site says about its files
    "360.mp4": {"width": 640, "height": 360, "fps": 25, "vcodec": "avc1.4d401e", "acodec": "none", "format_note": "360p"},
    "480.mp4": {"width": 854, "height": 480, "fps": 25, "vcodec": "avc1.4d401e", "acodec": "none", "format_note": "480p"},
    "both.mp4": {"width": 640, "height": 360, "fps": 25, "vcodec": "avc1.4d401e", "acodec": "mp4a.40.2"},
    "sound.m4a": {"vcodec": "none", "acodec": "mp4a.40.2", "tbr": 64},
    "sound.webm": {"vcodec": "none", "acodec": "opus", "tbr": 48},
}


def picture(width: int, height: int) -> list[str]:
    return ["-f", "lavfi", "-i", f"testsrc2=size={width}x{height}:rate=25:duration={SECONDS}"]


class Media:
    """The files, made once for all tests."""

    _folder: tempfile.TemporaryDirectory | None = None

    @classmethod
    def folder(cls) -> Path:
        if not cls._folder:
            cls._folder = tempfile.TemporaryDirectory(prefix="downloader-media-", ignore_cleanup_errors=True)
            made = Path(cls._folder.name)
            quick = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", 25]
            ffmpeg(*picture(640, 360), *quick, *STREAMING, made / "360.mp4")
            ffmpeg(*picture(854, 480), *quick, *STREAMING, made / "480.mp4")
            ffmpeg(*SOUND, "-c:a", "aac", "-b:a", "64k", *STREAMING, "-frag_duration", 1_000_000, made / "sound.m4a")
            ffmpeg(*SOUND, "-c:a", "libopus", "-b:a", "48k", made / "sound.webm")
            ffmpeg(*picture(640, 360), *SOUND, *quick, "-c:a", "aac", "-movflags", "+faststart", made / "both.mp4")
            ffmpeg(*picture(640, 360), "-frames:v", 1, made / "cover.png")
            ffmpeg(*picture(640, 360), "-frames:v", 1, made / "cover.jpg")
            (made / "nonsense.png").write_bytes(b"This is not a picture.")
            (made / "words.vtt").write_text("WEBVTT\n\n00:01.000 --> 00:02.500\nПривет\n", "utf-8")
            (made / "words.srt").write_text("1\n00:00:01,000 --> 00:00:02,500\nHello\n", "utf-8")
        return Path(cls._folder.name)


class Site:
    """Serves the files, counts what it sends, and can be told to misbehave."""

    def __init__(self) -> None:
        site = self
        self.sent: dict[str, int] = {}  # bytes of each file
        self.asked: list[tuple[str, int]] = []  # which file, and from which byte on
        self.refused: set[str] = set()  # these addresses answer 403
        self.beginnings: dict[str, int] = {}  # and these do so from that byte on
        self.whole_only = False  # doesn't send parts of files
        self.gate = threading.Event()  # while it is closed, only the beginning of a file arrives
        self.gate.set()

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_: object) -> None:
                pass

            def do_GET(self) -> None:
                name = self.path.partition("?")[0].strip("/")
                wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
                if self.path in site.refused or wanted and int(wanted[1]) >= site.beginnings.get(self.path, 10**9):
                    self.send_response(403)
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                data = (Media.folder() / name).read_bytes()
                first, last = 0, len(data) - 1
                if wanted and not site.whole_only:
                    first, last = int(wanted[1]), min(int(wanted[2] or last), last)
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {first}-{last}/{len(data)}")
                else:
                    self.send_response(200)
                site.asked.append((name, first))
                kind = {"jpg": "image/jpeg", "png": "image/png"}.get(name.rpartition(".")[2], "video/mp4")
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(last + 1 - first))
                self.end_headers()
                for start in range(first, last + 1, 4096):
                    if start >= first + BEGINNING and not site.gate.wait(30):
                        return
                    block = data[start:min(start + 4096, last + 1)]
                    self.wfile.write(block)
                    site.sent[name] = site.sent.get(name, 0) + len(block)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._server.handle_error = lambda *_: None  # somebody who hangs up in the middle is normal here
        self.address = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.gate.set()
        self._server.shutdown()
        self._server.server_close()

    def stream(self, name: str, mark: str = "") -> dict:
        """What an extractor of yt-dlp says about one of the files. The mark makes another address for the same file."""
        size = (Media.folder() / name).stat().st_size
        return {"format_id": name.replace(".", "-"), "url": f"{self.address}/{name}{mark}", "ext": name.rpartition(".")[2],
                "protocol": "http", "filesize": size, "http_headers": {}} | KNOWN.get(name, {})

    def video(self, *names: str, mark: str = "", **about) -> dict:
        """What an extractor says about a video that has these files."""
        return {
            "_type": "video", "id": "film", "title": "Film: der Anfang?", "extractor": "Example", "extractor_key": "Example",
            "webpage_url": ADDRESS, "duration": SECONDS, "uploader": "Somebody", "upload_date": "20240229",
            "thumbnail": f"{self.address}/cover.png", "formats": [self.stream(name, mark) for name in names],
        } | about


class Rig(TestCase):
    """Everything of the program except the server, with yt-dlp hearing from this site only."""

    def setUp(self) -> None:
        super().setUp()
        self.save = self.folder / "Мои видео"
        self.library = Library(self.folder / "data", lambda: None)
        self.library.change_settings({"folder": str(self.save)})
        runtime = SimpleNamespace(
            ffmpeg=Path(FFMPEG or "ffmpeg"), node=Path("node"), cache=self.folder / "cache", wait=lambda: None,
        )
        self.engine = Engine(self.library, runtime)
        self.saver = Saver(self.engine, self.library, runtime)
        self.jobs = Jobs(self.folder / "data", self.library, self.saver.make, self.saver.keep, lambda: None)
        self.addCleanup(wait_for_threads, "clean up", "cover")
        self.addCleanup(lambda: self.jobs.close(10))

        self.answers: dict[str, list] = {}  # for each address what comes back, the last one for ever
        self.read: list[tuple[str, str]] = []  # which addresses were read, and in which way
        patch = mock.patch.object(yt_dlp.YoutubeDL, "extract_info", lambda ydl, url, **_: self._look_up(ydl, url))
        patch.start()
        self.addCleanup(patch.stop)

    def _look_up(self, ydl: yt_dlp.YoutubeDL, url: str) -> dict:
        way = next(way for way, options in WAYS.items() if options.items() <= ydl.params.items())
        self.read.append((url, "signed in" if any(cookie.name == "sessionid" for cookie in ydl.cookiejar) else way))
        coming = self.answers[url]
        answer = coming.pop(0) if len(coming) > 1 else coming[0]
        if isinstance(answer, Exception):
            raise answer
        return copy.deepcopy(answer)
