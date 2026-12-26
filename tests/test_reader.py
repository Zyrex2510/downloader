import io
from unittest import mock

from yt_dlp.networking import Response
from yt_dlp.networking.exceptions import HTTPError
from yt_dlp.utils import DownloadError

from problems import Problem

from .pretend import Rig

ZOO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
REEL = "https://www.instagram.com/reel/CDUMkliABpa/"
POST = "https://www.instagram.com/p/BQ0eAlwhDrw/"
REFUSED = HTTPError(Response(io.BytesIO(), "https://example.com", {}, 403))


def file(name: str, picture: str = "none", sound: str = "none", size: int | None = 1000, protocol: str = "https") -> dict:
    return {"format_id": name, "url": f"https://example.com/{name}", "ext": "mp4", "vcodec": picture, "acodec": sound,
            "filesize": size, "protocol": protocol}


def video(*formats: dict, **about) -> dict:
    return {"_type": "video", "id": "jNQXAC9IVRw", "title": "Me at the zoo", "extractor": "x", "extractor_key": "X",
            "webpage_url": ZOO, "formats": list(formats)} | about


def error(text: str) -> DownloadError:
    return DownloadError(f"ERROR: [youtube] jNQXAC9IVRw: {text}")


WHOLE = video(file("134", picture="avc1", size=2000), file("137", picture="avc1", size=9000), file("140", sound="mp4a.40.2"))


class Reading(Rig):
    def setUp(self):
        super().setUp()
        self.reader = self.engine.reader
        patch = mock.patch("reader.clip.open_range")
        self.open_range = patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch("reader.time.sleep")
        patch.start()
        self.addCleanup(patch.stop)

    def ways(self) -> list[str]:
        """In which ways something was read since the last time."""
        ways = [way for _, way in self.read]
        self.read.clear()
        return ways

    def fails(self, code: str, url: str) -> None:
        with self.assertRaises(Problem) as caught:
            self.reader.read(url)
        self.assertEqual(caught.exception.code, code)


class YouTube(Reading):
    def test_the_quick_way_is_enough(self):
        self.answers[ZOO] = [WHOLE]
        self.assertEqual({stream["format_id"] for stream in self.reader.read(ZOO)["formats"]}, {"134", "137", "140"})
        self.assertEqual(self.ways(), ["quick"])
        _, asked, first, last = self.open_range.call_args.args
        self.assertEqual((asked["format_id"], first, last), ("137", 8999, 8999))

    def test_after_a_refusal_only_the_thorough_way_is_used(self):
        self.answers[ZOO] = [WHOLE]
        self.open_range.side_effect = REFUSED
        self.assertEqual(len(self.reader.read(ZOO)["formats"]), 3)
        self.assertEqual(self.ways(), ["quick", "thorough"])
        self.open_range.side_effect = None
        self.reader.read(ZOO)
        self.assertEqual(self.ways(), ["thorough"])

    def test_no_answer_about_the_last_byte_is_not_a_refusal(self):
        self.answers[ZOO] = [WHOLE]
        self.open_range.side_effect = TimeoutError("timed out")
        self.reader.read(ZOO)
        self.assertEqual(self.ways(), ["quick"])

    def test_too_little_found_quickly(self):
        together = file("18", picture="avc1", sound="mp4a.40.2")
        pieces = file("230", picture="avc1", protocol="m3u8_native"), file("233", sound="mp4a.40.2", protocol="m3u8_native")
        unsized = file("137", picture="avc1", size=None), file("140", sound="mp4a.40.2", size=None)
        for little in (video(together), video(*pieces), video(*unsized), video(file("137", picture="avc1"))):
            self.answers[ZOO] = [little, WHOLE]
            self.assertEqual(len(self.reader.read(ZOO)["formats"]), 3)
            self.assertEqual(self.ways(), ["quick", "thorough"])

    def test_a_new_kind_of_error_is_written_down(self):
        self.answers[ZOO] = [error("Something new"), WHOLE]
        with mock.patch("reader.write_down") as written:
            self.assertEqual(len(self.reader.read(ZOO)["formats"]), 3)
        written.assert_called_once()

    def test_only_there_in_little_pieces(self):
        for nothing in ("No video formats found!", "Requested format is not available. Use --list-formats"):
            self.answers[ZOO] = [error(nothing), error(nothing), video(file("96", "avc1", "mp4a.40.2", protocol="m3u8_native"))]
            self.assertEqual(self.reader.read(ZOO)["formats"][0]["format_id"], "96")
            self.assertEqual(self.ways(), ["quick", "thorough", "complete"])

    def test_a_problem_is_looked_at_twice_unless_it_is_clear(self):
        for code, text, ways in (
            ("unavailable", "Video unavailable. This video is not available", ["quick", "thorough"]),
            ("age", "Sign in to confirm your age", ["quick", "thorough"]),
            ("private", "Private video. Please sign in if you've been granted access", ["quick"]),
            ("country", "The uploader has not made this video available in your country", ["quick"]),
            ("offline", "Unable to download webpage: getaddrinfo failed", ["quick"]),
        ):
            self.answers[ZOO] = [error(text)]
            for _ in range(2):  # and a dead link doesn't count against the quick way
                self.fails(code, ZOO)
                self.assertEqual(self.ways(), ways, code)

    def test_a_live_stream_is_noticed_before_yt_dlp_misses_the_files(self):
        for status in ("is_live", "is_upcoming"):
            self.answers[ZOO] = [video(live_status=status)]
            self.fails("live", ZOO)
            self.assertEqual(self.ways(), ["quick"])

    def test_after_a_refused_download(self):
        self.answers[ZOO] = [WHOLE]
        self.reader.read(ZOO, thorough=True)
        self.assertEqual(self.ways(), ["thorough"])


class Instagram(Reading):
    login = DownloadError("ERROR: [Instagram] abc: This content is only available for registered users")
    nothing = DownloadError("ERROR: [Instagram] abc: Instagram sent an empty media response")

    def test_an_empty_answer_is_tried_again(self):
        self.answers[REEL] = [self.nothing, self.nothing, WHOLE]
        self.reader.read(REEL)
        self.assertEqual(self.ways(), ["complete"] * 3)
        self.answers[REEL] = [self.nothing, self.nothing, self.nothing, WHOLE]
        self.fails("login", REEL)

    def test_an_account_is_only_used_when_there_is_no_other_way(self):
        cookie = {"name": "sessionid", "value": "made up", "domain": ".instagram.com", "path": "/", "secure": True}
        self.reader.sign_in([cookie, cookie | {"domain": ".example.com"}, cookie | {"domain": "notinstagram.com"}])
        self.assertEqual((self.reader.signed_in, len(self.reader._cookies)), ({"instagram": True}, 1))
        self.answers = {REEL: [self.login, WHOLE], POST: [WHOLE], ZOO: [error("Sign in to watch this")]}
        self.reader.read(REEL)
        self.assertEqual(self.ways(), ["complete", "signed in"])
        self.reader.read(POST)
        self.assertEqual(self.ways(), ["complete"])
        self.fails("members", ZOO)
        self.assertEqual(self.ways(), ["quick", "thorough"])
        self.answers[REEL] = [self.login, self.login]
        self.fails("hidden", REEL)
        self.reader.sign_in([])
        self.assertEqual(self.reader.signed_in, {"instagram": False})
        for nonsense in ([{}], ["sessionid"], [cookie | {"domain": None}]):
            with self.assertRaises(Problem):
                self.reader.sign_in(nonsense)
