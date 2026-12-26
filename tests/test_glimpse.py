import json
import time
from unittest import mock
from urllib.parse import quote

from glimpse import Glimpses
from library import Library, link_id

from . import TestCase

ZOO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
LIST = "https://www.youtube.com/playlist?list=PL123"
REEL = "https://www.instagram.com/reel/CDUMkliABpa/"
ABOUT = {"title": "Me at the zoo", "author_name": "jawed - Topic", "width": 200, "height": 150,
         "thumbnail_url": "https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg"}


def about(url: str) -> str:
    return "https://www.youtube.com/oembed?format=json&url=" + quote(url, safe="")


def cover(video: str) -> str:
    return f"https://i.ytimg.com/vi/{video}/mqdefault.jpg"


class GlimpseTest(TestCase):
    def setUp(self):
        super().setUp()
        self.library = Library(self.folder / "data", lambda: None)
        self.glimpses = Glimpses(self.library)
        self.internet = {}  # what comes back from each address; everything else is an error
        self.asked = []
        patch = mock.patch("glimpse.web.get", self.get)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.glimpses._pool.shutdown)

    def get(self, address: str, timeout: float) -> bytes:
        self.asked.append(address)
        answer = self.internet.get(address, OSError("no connection"))
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()

    def test_a_video(self):
        self.internet = {about(ZOO): ABOUT, cover("jNQXAC9IVRw"): b"jpg"}
        found = self.glimpses.look("look: https://youtu.be/jNQXAC9IVRw?si=x")
        self.assertEqual(found, {"title": "Me at the zoo", "author": "jawed", "tall": False, "cover": "glimpse=jNQXAC9IVRw"})
        self.assertEqual(self.glimpses.cover("jNQXAC9IVRw"), (b"jpg", "image/jpeg"))
        self.assertEqual(len(self.asked), 2)
        self.internet[about(ZOO)] = ABOUT | {"width": 113, "height": 200}
        self.assertTrue(self.glimpses.look(f"{ZOO}&list=PL123")["tall"])

    def test_a_playlist(self):
        self.internet = {about(LIST): ABOUT | {"title": "Films"}, cover("jNQXAC9IVRw"): b"jpg"}
        self.assertEqual(self.glimpses.look(LIST)["title"], "Films")
        self.assertEqual(self.glimpses.cover("jNQXAC9IVRw"), (b"jpg", "image/jpeg"))

    def test_a_link_from_the_history_needs_no_internet(self):
        for url, tall in ((ZOO, False), (REEL, True)):
            self.library.remember({"url": url, "site": "Somewhere", "title": "Known", "author": "Somebody", "seconds": 19,
                                   "tall": tall, "list": False, "count": 1})
            self.assertEqual(self.glimpses.look(url),
                             {"title": "Known", "author": "Somebody", "tall": tall, "cover": f"link={link_id(url)}"})
        self.assertEqual(self.asked, [])

    def test_everything_else_is_nothing(self):
        for text in ("", "hello", REEL, "https://vimeo.com/76979871", "https://www.youtube.com/@somebody", f"{ZOO} {LIST}"):
            self.assertEqual(self.glimpses.look(text), {}, text)
        self.assertEqual((self.asked, self.glimpses.cover("jNQXAC9IVRw")), ([], None))

    def test_trouble_is_nothing_too(self):
        for answer in (OSError("404"), b"<html>", {}, [], ABOUT | {"width": None}, ABOUT | {"title": 5, "author_name": None}):
            self.internet = {about(ZOO): answer}
            self.assertEqual(self.glimpses.look(ZOO), {}, answer)
        self.assertIsNone(self.glimpses.cover("jNQXAC9IVRw"))
        self.internet = {about(LIST): ABOUT | {"thumbnail_url": "https://example.com/a.jpg"}}
        self.assertEqual(self.glimpses.look(LIST), {})

    def test_a_cover_that_failed_is_fetched_again(self):
        self.internet = {about(ZOO): ABOUT}
        self.glimpses.look(ZOO)
        self.assertIsNone(self.glimpses.cover("jNQXAC9IVRw"))
        self.internet[cover("jNQXAC9IVRw")] = b"jpg"
        self.glimpses.look(ZOO)
        self.assertIsNotNone(self.glimpses.cover("jNQXAC9IVRw"))

    def test_never_takes_long(self):
        with mock.patch("glimpse.PATIENCE", 0.05), mock.patch("glimpse.web.get", side_effect=lambda *_: time.sleep(0.5)):
            begun = time.monotonic()
            self.assertEqual((self.glimpses.look(ZOO), self.glimpses.cover("jNQXAC9IVRw")), ({}, None))
            self.assertLess(time.monotonic() - begun, 0.4)

    def test_only_a_few_covers_are_kept(self):
        videos = [f"{number:011}" for number in range(5)]
        with mock.patch("glimpse.KEPT_COVERS", 3):
            for video in videos:
                self.internet |= {about(f"https://www.youtube.com/watch?v={video}"): ABOUT, cover(video): b"jpg"}
                self.glimpses.look(f"https://youtu.be/{video}")
        self.assertEqual([bool(self.glimpses.cover(video)) for video in videos], [False, False, True, True, True])
