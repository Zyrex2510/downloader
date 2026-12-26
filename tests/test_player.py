import io
import os
import threading
import time
from unittest import mock

import yt_dlp
from yt_dlp.networking import Request, Response
from yt_dlp.networking.exceptions import IncompleteRead

import player

from . import TestCase

SCRIPT = b"var _yt_player={};" + bytes(range(256)) * 100


def address(name: str) -> str:
    return f"https://www.youtube.com/s/player/{name}/player_ias.vflset/en_US/base.js"


class Scripts(TestCase):
    def setUp(self):
        super().setUp()
        self.fetched: list[str] = []
        self.kind = "text/javascript"

        def urlopen(ydl: yt_dlp.YoutubeDL, request: Request | str) -> Response:
            url = getattr(request, "url", request)
            self.fetched.append(url)
            return Response(io.BytesIO(SCRIPT + url.encode()), url, {"Content-Type": self.kind})

        patch = mock.patch.object(yt_dlp.YoutubeDL, "urlopen", urlopen)
        patch.start()
        self.addCleanup(patch.stop)

    def get(self, url: str) -> bytes:
        """Every time like after another start of the program."""
        with player.Downloader({"quiet": True, "cachedir": str(self.folder)}) as ydl:
            return ydl.urlopen(Request(url)).read()

    def files(self) -> list[str]:
        return [file.name for file in (self.folder / "player").glob("*")]

    def test_it_is_fetched_once(self):
        for _ in range(3):
            self.assertEqual(self.get(address("a")), SCRIPT + address("a").encode())
        self.assertEqual(self.get(address("b")), SCRIPT + address("b").encode())
        self.assertEqual(self.fetched, [address("a"), address("b")])

    def test_several_at_the_same_time_fetch_it_once(self):
        threads = [threading.Thread(target=self.get, args=(address("a"),)) for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(self.fetched, [address("a")])

    def test_nothing_else_is_kept(self):
        for other in ("https://www.youtube.com/watch?v=jNQXAC9IVRw", "https://example.com/s/player/a/base.js"):
            self.get(other)
            self.get(other)
        self.assertEqual((len(self.fetched), self.files()), (4, []))

    def test_a_damaged_file_is_replaced(self):
        self.get(address("a"))
        file = next((self.folder / "player").glob("*.js"))
        for damaged in (b"", SCRIPT[:1000], bytes(len(file.read_bytes()))):
            file.write_bytes(damaged)
            self.assertEqual(self.get(address("a")), SCRIPT + address("a").encode())
        self.assertEqual((len(self.fetched), self.files()), (4, [file.name]))
        self.get(address("a"))
        self.assertEqual(len(self.fetched), 4)

    def test_what_did_not_arrive_completely_is_not_kept(self):
        with mock.patch.object(Response, "read", side_effect=IncompleteRead(1000)), self.assertRaises(IncompleteRead):
            self.get(address("a"))
        self.assertEqual(self.files(), [])
        self.get(address("a"))
        self.assertEqual(len(self.files()), 1)

    def test_a_page_instead_of_the_script_is_not_kept(self):
        self.kind = "text/html"
        self.get(address("a"))
        self.assertEqual(self.files(), [])

    def test_only_those_used_last_are_kept(self):
        for age, name in enumerate("abcdef"):
            self.get(address("a"))  # this one is always in use
            self.get(address(name))
            for file in (self.folder / "player").glob("*.js"):  # the clock of the disk is not exact enough
                os.utime(file, (time.time(), file.stat().st_mtime - 100))
        self.assertEqual(len(self.files()), player.KEPT)
        self.fetched.clear()
        self.get(address("a"))
        self.assertEqual(self.fetched, [])

    def test_a_folder_that_cannot_be_used(self):
        (self.folder / "player").write_text("in the way")
        self.assertEqual(self.get(address("a")), SCRIPT + address("a").encode())
