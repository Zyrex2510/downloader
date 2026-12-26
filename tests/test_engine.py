from unittest import mock

import yt_dlp

import engine
from engine import Quality, pick, qualities, quality_name, subtitles_in, video_order
from library import link_id
from problems import Problem
from reader import reusable

from . import TestCase
from .pretend import Rig

ZOO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
REEL = "https://www.instagram.com/reel/CDUMkliABpa/"
POST = "https://www.instagram.com/p/BQ0eAlwhDrw/"
LOGIN = yt_dlp.utils.DownloadError("ERROR: [Instagram] abc: This content is only available for registered users")


def picture(name: str, width: int | None, height: int | None, codec: str | None, note: str = "", **more) -> dict:
    return {"format_id": name, "url": f"https://example.com/{name}", "ext": "webm" if codec == "vp9" else "mp4",
            "width": width, "height": height, "vcodec": codec, "acodec": "none", "format_note": note, "fps": 30,
            "protocol": "https", "filesize": 1_000_000} | more


def sound(name: str, codec: str, ext: str, rate: int) -> dict:
    return {"format_id": name, "url": f"https://example.com/{name}", "ext": ext, "vcodec": "none", "acodec": codec,
            "abr": rate, "tbr": rate, "audio_channels": 2, "protocol": "https", "filesize": 100_000}


SOUNDS = [sound("139", "mp4a.40.5", "m4a", 48), sound("140", "mp4a.40.2", "m4a", 129), sound("251", "opus", "webm", 130)]
YOUTUBE = [
    picture("18", 640, 360, "avc1.42001E", "360p", acodec="mp4a.40.2"),
    picture("160", 256, 144, "avc1.4d400c", "144p"), picture("133", 426, 240, "avc1.4d4015", "240p"),
    picture("134", 640, 360, "avc1.4d401e", "360p"), picture("135", 854, 480, "avc1.4d401f", "480p"),
    picture("298", 1280, 720, "avc1.4d4020", "720p60", fps=60), picture("136", 1280, 720, "avc1.4d401f", "720p"),
    picture("299", 1920, 1080, "avc1.64002a", "1080p60", fps=60), picture("137", 1920, 1080, "avc1.640028", "1080p"),
    picture("303", 1920, 1080, "vp9", "1080p60", fps=60), picture("399", 1920, 1080, "av01.0.09M.08", "1080p60", fps=60),
    picture("308", 2560, 1440, "vp9", "1440p60", fps=60), picture("400", 2560, 1440, "av01.0.12M.08", "1440p60", fps=60),
    picture("315", 3840, 2160, "vp9", "2160p60", fps=60), picture("401", 3840, 2160, "av01.0.13M.08", "2160p60", fps=60),
    *SOUNDS,
]
INSTAGRAM = [stream | {"filesize": None} for stream in (  # the first ones don't even say how big their picture is
    picture("0", None, None, "h264", acodec="aac"), picture("1", None, None, "h264", acodec="aac"),
    picture("dash-1v", 720, 1280, "avc1.4d001f"), picture("dash-2v", 504, 896, "avc1.4d001e"),
    sound("dash-3a", "mp4a.40.5", "m4a", 64),
)]


def video(formats: list[dict], **about) -> dict:
    return {"_type": "video", "id": "jNQXAC9IVRw", "title": "Me at the zoo", "channel": "jawed", "duration": 19,
            "extractor": "youtube", "extractor_key": "Youtube", "webpage_url": ZOO, "formats": formats} | about


class Sizes(TestCase):
    def picks(self, formats: list[dict]) -> dict[int, list[str]]:
        """For every size on offer, which streams would be fetched."""
        with yt_dlp.YoutubeDL({"quiet": True, "format": engine.SIZED_VIDEO}) as ydl:
            info = reusable(ydl, ydl.process_ie_result(video(formats), download=False))
            return {quality.name: [stream["format_id"] for stream in pick(ydl, info, video_order(quality))]
                    for quality in qualities(info)}

    def test_youtube(self):
        self.assertEqual(self.picks(YOUTUBE), {
            2160: ["401", "140"], 1440: ["400", "140"], 1080: ["299", "140"], 720: ["298", "140"],
            480: ["135", "140"], 360: ["134", "140"],
        })

    def test_a_wide_film_keeps_the_names_of_the_site(self):
        wide = [picture("134", 640, 268, "avc1.4d401e", "360p"), picture("137", 1920, 804, "avc1.640028", "1080p"),
                picture("308", 2560, 1072, "vp9", "1440p"), picture("400", 2560, 1072, "av01.0.12M.08", "1440p"), *SOUNDS]
        self.assertEqual(self.picks(wide), {1440: ["400", "140"], 1080: ["137", "140"], 360: ["134", "140"]})

    def test_two_sizes_with_one_name(self):
        both = [picture("137", 1920, 818, "avc1.640028", "1080p"), picture("248", 2048, 872, "vp9", "1080p"), *SOUNDS]
        self.assertEqual(self.picks(both), {1080: ["137", "140"]})

    def test_instagram_never_lands_on_a_file_without_a_size(self):
        self.assertEqual(self.picks(INSTAGRAM), {720: ["dash-1v", "dash-3a"], 504: ["dash-2v", "dash-3a"]})

    def test_only_small_ones(self):
        self.assertEqual(self.picks([YOUTUBE[1], YOUTUBE[2], *SOUNDS]), {240: ["133", "140"], 144: ["160", "140"]})

    def test_names(self):
        for size, name in {(1920, 1080): 1080, (1080, 1920): 1080, (1920, 804): 1080, (640, 360): 360, (720, 720): 720,
                           (3840, 1608): 2160, (854, 480): 480, (504, 896): 504, (608, 1080): 608}.items():
            self.assertEqual(quality_name(*size), name, size)

    def test_music(self):
        with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
            info = reusable(ydl, ydl.process_ie_result(video(YOUTUBE), download=False))
        for choice, wanted in {"mp3": "251", "m4a": "140"}.items():
            _, formats, order = engine.MUSIC[choice]
            with yt_dlp.YoutubeDL({"quiet": True, "format": formats}) as ydl:
                self.assertEqual([stream["format_id"] for stream in pick(ydl, info, order)], [wanted])


class Subtitles(TestCase):
    def files(self, *languages: str, name: str = "") -> dict:
        return {language: [{"ext": "vtt", "url": "https://example.com", "name": name or language}] for language in languages}

    def test_own_language_first_then_the_usual_ones(self):
        found = subtitles_in({"language": "de", "subtitles": self.files("uz", "fr", "de", "live_chat", "ru", "en-GB")})
        self.assertEqual(list(found), ["de", "en-GB", "ru", "uz", "fr"])

    def test_heard_ones_only_when_nobody_wrote_any(self):
        heard = self.files("en-orig", name="English (Original)")
        found = subtitles_in({"language": "en", "subtitles": self.files("ru"), "automatic_captions": heard})
        self.assertEqual({name: (one["label"], one["auto"]) for name, one in found.items()},
                         {"en-orig": ("English", True), "ru": ("ru", False)})
        self.assertEqual(list(subtitles_in({"subtitles": self.files("en-GB"), "automatic_captions": heard})), ["en-GB"])


class LookingUp(Rig):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch("engine.clip.measure", return_value=(5_000_000, 13.5)),
                      mock.patch("reader.clip.open_range"), mock.patch.object(self.engine, "save_cover")):
            patch.start()
            self.addCleanup(patch.stop)

    def refused(self, code: str, action, *arguments) -> None:
        with self.assertRaises(Problem) as caught:
            action(*arguments)
        self.assertEqual(caught.exception.code, code)

    def test_a_video(self):
        self.answers[ZOO] = [video(YOUTUBE, thumbnail="https://example.com/a.jpg",
                                   subtitles={"en": [{"ext": "vtt", "url": "https://example.com", "name": "English"}]})]
        item = self.engine.look_up("https://youtu.be/jNQXAC9IVRw?si=x")
        self.assertEqual({name: item[name] for name in ("kind", "url", "site", "title", "author", "seconds", "tall", "cover",
                                                        "playlist", "silent", "link")},
                         {"kind": "single", "url": ZOO, "site": "YouTube", "title": "Me at the zoo", "author": "jawed",
                          "seconds": 19, "tall": False, "cover": True, "playlist": None, "silent": False, "link": link_id(ZOO)})
        self.assertEqual([(one["kind"], one["choice"], one["label"], one.get("size")) for one in item["choices"]], [
            ("video", "2160", "2160p", 1_100_000), ("video", "1440", "1440p", 1_100_000), ("video", "1080", "1080p", 1_100_000),
            ("video", "720", "720p", 1_100_000), ("video", "480", "480p", 1_100_000), ("video", "360", "360p", 1_100_000),
            ("music", "mp3", "MP3", 581_875), ("music", "m4a", "M4A", 100_000), ("picture", "jpg", "JPG", None),
            ("subtitles", "en", "English", None),
        ])
        self.assertEqual([one["fps"] for one in item["choices"][:6]], [60, 60, 60, 60, 30, 30])
        self.assertEqual(self.library.history()[0]["title"], "Me at the zoo")

    def test_a_second_look_is_instant(self):
        self.answers[ZOO] = [video(YOUTUBE)]
        first, second = self.engine.look_up(ZOO), self.engine.look_up(f"{ZOO}&list=PL123")
        self.assertEqual((first["id"], len(self.read)), (second["id"], 1))
        self.assertEqual(second["playlist"], "https://www.youtube.com/playlist?list=PL123")
        with mock.patch("engine.LOOKUP_LIFETIME", 0):
            self.assertNotEqual(self.engine.look_up(ZOO)["id"], first["id"])

    def test_a_reel(self):
        self.answers[REEL] = [video(INSTAGRAM, extractor_key="Instagram", duration=None)]
        item = self.engine.look_up(REEL)
        self.assertEqual((item["site"], item["tall"], item["seconds"]), ("Instagram", True, 13.5))
        self.assertEqual([(one["label"], one["size"]) for one in item["choices"]],
                         [("720p", 10_000_000), ("504p", 10_000_000), ("MP3", 413_437), ("M4A", 5_000_000)])

    def test_without_sound(self):
        self.answers[REEL] = [video(INSTAGRAM[2:4], extractor_key="Instagram")]
        item = self.engine.look_up(REEL)
        self.assertTrue(item["silent"])
        self.assertEqual({one["kind"] for one in item["choices"]}, {"video"})

    def test_a_post_with_several_videos(self):
        inside = [video(INSTAGRAM, id=name, title="Video by somebody", duration=None) for name in ("a", "b", "c")]
        post = {"_type": "playlist", "id": "BQ0", "title": "Post by somebody", "extractor": "Instagram",
                "extractor_key": "Instagram", "webpage_url": POST, "entries": inside}
        self.answers[POST] = [post]
        item = self.engine.look_up(POST)
        self.assertEqual((item["kind"], item["title"], item["cut_short"]), ("list", "Post by somebody", False))
        self.assertEqual([(one["title"], one["seconds"], one["known"]) for one in item["videos"]],
                         [(f"Video by somebody {number}", 13.5, True) for number in (1, 2, 3)])
        self.assertEqual([one["choice"] for one in item["choices"]], ["best", "1080", "720", "480", "mp3", "m4a"])
        self.assertEqual({name: self.library.history()[0][name] for name in ("list", "count")}, {"list": True, "count": 3})
        self.answers[POST] = [post | {"entries": inside[:1]}]
        with mock.patch("engine.LOOKUP_LIFETIME", 0):
            self.assertEqual(self.engine.look_up(POST)["kind"], "single")

    def test_a_long_playlist(self):
        address = "https://www.youtube.com/playlist?list=PL123"
        entries = [{"_type": "url", "ie_key": "Youtube", "id": f"{number:011}", "title": f"Film {number}", "duration": 60,
                    "url": f"https://www.youtube.com/watch?v={number:011}"} for number in range(6)]
        entries[1]["title"] = "[Private video]"
        self.answers[address] = [{"_type": "playlist", "id": "PL123", "title": "Films", "channel": "Somebody",
                                  "extractor": "youtube:tab", "extractor_key": "YoutubeTab", "webpage_url": address, "entries": entries}]
        with mock.patch("engine.LONGEST_LIST", 4):
            item = self.engine.look_up(address)
        self.assertEqual([one["title"] for one in item["videos"]], ["Film 0", "Film 2", "Film 3", "Film 4"])
        self.assertEqual(item["videos"][1]["url"], "https://www.youtube.com/watch?v=00000000002")
        self.assertEqual((item["cut_short"], item["title"], item["author"]), (True, "Films", "Somebody"))
        self.assertEqual(self.engine.batch(item["id"]), {"title": "Films", "link": link_id(address)})

        self.answers["https://www.youtube.com/watch?v=00000000002"] = [video(YOUTUBE)]
        self.assertEqual(self.engine.look_up_entry(item["id"], 1)["title"], "Film 2")

    def test_several_pasted_links(self):
        self.answers = {ZOO: [video(YOUTUBE)], REEL: [LOGIN]}
        item = self.engine.look_up(f"{ZOO} {REEL}")
        self.assertEqual((self.read, item["link"], item["url"], item["site"]), ([], None, None, ""))
        self.assertEqual([(one["url"], one["title"], one["known"], one["cover"]) for one in item["videos"]],
                         [(ZOO, None, False, True), (REEL, None, False, False)])
        self.assertEqual(self.engine.batch(item["id"]), {"title": None, "link": None})
        self.assertEqual(self.library.history(), [])
        entry = self.engine.look_up_entry(item["id"], 0)
        self.assertEqual((entry["title"], entry["seconds"], entry["known"]), ("Me at the zoo", 19, True))
        self.assertEqual([link["url"] for link in self.library.history()], [ZOO])
        self.refused("login", self.engine.look_up_entry, item["id"], 1)
        many = " ".join(f"https://youtu.be/{number:011}" for number in range(60))
        self.assertEqual((len(self.engine.look_up(many)["videos"]), self.engine.look_up(many)["cut_short"]), (50, True))

    def test_mistakes(self):
        self.refused("bad_link", self.engine.look_up, "hello")
        self.refused("expired", self.engine.look_up_entry, "nothing", 0)
        item = self.engine.look_up(f"{ZOO} {REEL}")
        for index in (2, -1, True, "0"):
            self.refused("bad_request", self.engine.look_up_entry, item["id"], index)
        self.answers[ZOO] = [video(YOUTUBE, is_live=True)]
        self.refused("live", self.engine.look_up, ZOO)
        self.answers[ZOO] = [{"_type": "playlist", "id": "x", "extractor": "x", "extractor_key": "X", "webpage_url": ZOO, "entries": []}]
        self.refused("empty_list", self.engine.look_up, ZOO)

    def test_a_cover_is_looked_for_as_long_as_it_makes_sense(self):
        guesses = [f"https://example.com/{number}.jpg" for number in range(10)]
        for answer, asked in {"HTTP Error 404: Not Found": 10, "The read operation timed out": 4}.items():
            with mock.patch.object(yt_dlp.YoutubeDL, "urlopen", side_effect=Exception(answer)) as urlopen:
                self.assertIsNone(self.engine.fetch(engine.Picture(guesses)))
            self.assertEqual(urlopen.call_count, asked, answer)

    def test_old_ones_are_forgotten(self):
        self.answers = {f"https://example.com/{number}": [video(YOUTUBE)] for number in range(5)}
        with mock.patch("engine.KEPT_ITEMS", 3):
            items = [self.engine.look_up(address)["id"] for address in self.answers]
        self.refused("expired", self.engine.find, items[1], None)
        self.assertTrue(self.engine.find(items[2], None))
        source = {"url": ZOO, "site": "YouTube", "inside": None}
        self.assertIs(self.engine.video(items[0], None, source), self.engine.video("older", None, source))

    def test_quality_is_not_confused_by_equal_numbers(self):
        self.assertEqual(qualities(video(YOUTUBE))[2], Quality(1080, 1080, 60))
