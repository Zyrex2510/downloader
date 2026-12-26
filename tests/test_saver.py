import os
import re
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import saver
from jobs import Job
from saver import Meter, fitting, move, name_of, safe, spoken

from . import TestCase, ffmpeg, needs_ffmpeg
from .pretend import ADDRESS, SECONDS, Media, Rig, Site


@needs_ffmpeg
class Making(Rig):
    """From a link to a finished file."""

    def setUp(self):
        super().setUp()
        self.site = Site()
        self.addCleanup(self.site.close)
        words = {
            "en": [{"ext": "vtt", "url": f"{self.site.address}/words.vtt", "name": "English"},
                   {"ext": "srt", "url": f"{self.site.address}/words.srt", "name": "English"}],
            "ru": [{"ext": "vtt", "url": f"{self.site.address}/words.vtt", "name": "Russian"}],
        }
        self.film = self.site.video("360.mp4", "480.mp4", "sound.m4a", "sound.webm", subtitles=words)

    def ask(self, kind: str, choice: str, part: list | None = None, film: dict | None = None) -> Job:
        self.answers[ADDRESS] = [film or self.film]
        self.item = self.engine.look_up(ADDRESS)
        return self.jobs.add([self.saver.job(self.item["id"], None, kind, choice, part)])[0]

    def finish(self, job: Job) -> Path:
        """Wait for the end of a job and return its file."""
        self.wait_until(lambda: job.state == "failed" or not self.jobs.public()["jobs"])
        self.assertIsNone(job.error, job.detail)
        file = Path(self.library.files(self.jobs.public()["finished"][-1]["piece"])[0])
        self.assertEqual(file.parent, self.save)
        return file

    def get(self, *wish, **more) -> Path:
        return self.finish(self.ask(*wish, **more))

    def work(self) -> list[Path]:
        return sorted((self.folder / "data" / "work").rglob("*.*"))

    def test_every_size_is_what_its_label_says(self):
        for choice, size in {"360": "640x360", "480": "854x480"}.items():
            file = self.get("video", choice)
            self.assertEqual(file.name, f"Film： der Anfang？ ({choice}p).mp4")
            about = ffmpeg("-i", file)
            self.assertRegex(about, rf"Video: h264.* {size}")
            self.assertRegex(about, "Audio: aac")
            offered = next(one for one in self.item["choices"] if one["choice"] == choice)
            self.assertAlmostEqual(file.stat().st_size, offered["size"], delta=offered["size"] * 0.02)
        self.wait_until(lambda: not self.work())
        saved = self.library.history()[0]["saved"]
        self.assertEqual([(piece["label"], piece["files"], piece["missing"]) for piece in saved],
                         [("360p", 1, False), ("480p", 1, False)])

    def test_music_has_a_cover_and_names(self):
        for choice, codec in {"mp3": "mp3", "m4a": "aac"}.items():
            file = self.get("music", choice)
            self.assertEqual(file.name, f"Film： der Anfang？.{choice}")
            about = ffmpeg("-i", file)
            self.assertRegex(about, f"Audio: {codec}")
            self.assertRegex(about, r"Video: mjpeg.* 640x360.*\(attached pic\)")
            for name, value in {"title": "Film: der Anfang?", "artist": "Somebody", "date": "2024-02-29", "comment": ADDRESS}.items():
                self.assertRegex(about, rf"(?m)^ +{name} +: {re.escape(value)}")

    def test_music_from_a_file_with_a_picture(self):
        about = ffmpeg("-i", self.get("music", "m4a", film=self.site.video("both.mp4")))
        self.assertRegex(about, "Audio: aac")
        self.assertNotIn("h264", about)

    def test_a_cover_that_cannot_be_read_does_not_matter(self):
        film = self.film | {"thumbnail": f"{self.site.address}/nonsense.png"}
        self.assertNotIn("attached pic", ffmpeg("-i", self.get("music", "mp3", film=film)))

    def test_picture_and_subtitles(self):
        self.assertRegex(ffmpeg("-i", self.get("picture", "jpg")), "Video: mjpeg.* 640x360")
        english = self.get("subtitles", "en")
        self.assertEqual((english.name, english.read_bytes()),
                         ("Film： der Anfang？ (English).srt", (Media.folder() / "words.srt").read_bytes()))
        self.assertRegex(self.get("subtitles", "ru").read_text("utf-8"), r"00:00:01,000 --> 00:00:02,500\s+Привет")

    def seconds_of(self, file: Path) -> tuple[int, float]:
        """How many pictures there are, and how long the sound is."""
        pictures = re.findall(r"frame= *(\d+)", ffmpeg("-i", file, "-map", "0:v:0?", "-f", "null", "-"))
        sound = re.findall(r"time=\d+:\d+:([\d.]+)", ffmpeg("-i", file, "-map", "0:a:0", "-f", "null", "-"))
        return int(pictures[-1]) if pictures else 0, float(sound[-1])

    def test_a_part_is_exact_and_only_that_is_fetched(self):
        file = self.get("video", "480", [5.2, 7.2])
        self.assertEqual(file.name, "Film： der Anfang？ (480p, 0m05.2s-0m07.2s).mp4")
        pictures, sound = self.seconds_of(file)
        self.assertEqual(pictures, 50)
        self.assertAlmostEqual(sound, 2, delta=0.05)
        self.assertLess(self.site.sent["480.mp4"], (Media.folder() / "480.mp4").stat().st_size * 0.6)
        for choice in ("mp3", "m4a"):
            self.assertAlmostEqual(self.seconds_of(self.get("music", choice, [3, 4.5]))[1], 1.5, delta=0.06)
        self.assertNotIn("sound.webm", self.site.sent)

    def test_a_part_of_a_file_without_an_index(self):
        film = self.site.video("both.mp4")
        pictures, sound = self.seconds_of(self.get("video", "360", [1, 2], film=film))
        self.assertEqual(pictures, 25)
        self.assertAlmostEqual(sound, 1, delta=0.05)
        self.assertEqual(self.seconds_of(self.get("video", "360", [10.5, 12], film=film))[0], 37)
        self.assertGreaterEqual(self.site.sent["both.mp4"], self.site.stream("both.mp4")["filesize"])

    def test_going_on_after_a_pause(self):
        self.site.gate.clear()
        job = self.ask("video", "480")
        self.wait_until(lambda: any(file.suffix == ".part" and file.stat().st_size for file in self.work()))
        self.jobs.act("pause", [job.id])
        self.site.gate.set()
        self.jobs._attempts[job.id].thread.join(10)
        got = self.work()[0].stat().st_size
        self.assertTrue(0 < got < self.site.stream("480.mp4")["filesize"])
        self.site.asked.clear()
        self.jobs.act("resume", [job.id])
        pictures, sound = self.seconds_of(self.finish(job))
        self.assertEqual((self.site.asked[0], pictures), (("480.mp4", got), SECONDS * 25))
        self.assertAlmostEqual(sound, SECONDS, delta=0.1)

    def test_cancelling_leaves_nothing(self):
        self.site.gate.clear()
        for part in (None, [1, 9]):
            job = self.ask("video", "480", part)
            self.wait_until(self.work)
            self.jobs.act("cancel", [job.id])
            self.site.gate.set()
            self.wait_until(lambda: not self.work())
            self.site.gate.clear()
        self.assertEqual(os.listdir(self.save), [])

    def test_never_overwrites(self):
        names = [self.get("music", "mp3").name for _ in range(3)]
        self.assertEqual(names, [f"Film： der Anfang？{number}.mp3" for number in ("", " (2)", " (3)")])

    def test_an_address_that_has_expired(self):
        old = self.site.video("360.mp4", "sound.m4a", mark="?old")
        self.site.refused = {"/360.mp4?old"}
        self.answers[ADDRESS] = [old, self.film]
        item = self.engine.look_up(ADDRESS)
        self.finish(self.jobs.add([self.saver.job(item["id"], None, "video", "360", None)])[0])
        self.assertEqual(len(self.read), 2)

    def test_a_refusal_in_the_middle(self):
        """YouTube does that to some, and then the rest has to come from somewhere else."""
        self.site.beginnings = {"/480.mp4?first": 300_000}
        first = self.site.video("480.mp4", "sound.m4a", mark="?first")
        first["formats"][0]["downloader_options"] = {"http_chunk_size": 100_000}
        self.answers[ADDRESS] = [first, self.film]
        item = self.engine.look_up(ADDRESS)
        file = self.finish(self.jobs.add([self.saver.job(item["id"], None, "video", "480", None)])[0])
        self.assertEqual(self.seconds_of(file)[0], SECONDS * 25)
        asked = [first for name, first in self.site.asked if name == "480.mp4"]
        self.assertEqual((len(self.read), asked.count(0)), (2, 1))  # what was there already is not fetched again
        self.assertGreater(asked[-1], 250_000)

    def test_a_file_that_is_refused_again_and_again(self):
        self.site.refused = {"/480.mp4"}
        job = self.ask("video", "480")
        self.wait_until(lambda: job.state == "failed")
        self.assertEqual((job.error, len(self.read)), ("refused", 2))

    def test_sizes_of_a_list_are_limits(self):
        small = self.site.video("360.mp4")
        large = {"format_id": "large", "width": 1280, "height": 720, "format_note": "720p"}  # so it says
        both = small | {"formats": [*small["formats"], self.site.stream("480.mp4") | large]}
        self.answers = {ADDRESS: [both], "https://example.com/other": [small]}
        item = self.engine.look_up(f"{ADDRESS} https://example.com/other")
        for choice, labels in {"1080": ["720p", "360p"], "480": ["360p", "360p"], "best": ["720p", "360p"]}.items():
            batch = [self.saver.job(item["id"], index, "video", choice, None) for index in (0, 1)]
            self.jobs.add(batch, self.engine.batch(item["id"]))
            self.assertEqual([one["title"] for one in self.jobs.public()["batches"].values()], [None])
            self.wait_until(lambda: not self.jobs.public()["jobs"])
            self.assertEqual(sorted(done["label"] for done in self.jobs.public()["finished"][-2:]), sorted(labels))
        music = self.jobs.add([self.saver.job(item["id"], 1, "music", "mp3", None)])[0]
        self.wait_until(lambda: music.state == "failed")
        self.assertEqual(music.error, "silent")

    def test_a_full_disk_is_noticed_before_the_start(self):
        with mock.patch("saver.shutil.disk_usage", return_value=SimpleNamespace(free=1000)):
            job = self.ask("video", "360")
            self.wait_until(lambda: job.state == "failed")
        self.assertEqual((job.error, self.site.sent.get("360.mp4")), ("disk_full", None))

    def test_the_folder_disappeared_meanwhile(self):
        job = self.ask("video", "360")
        with mock.patch("saver.usable_folder", side_effect=saver.Problem("folder_unusable")):
            self.wait_until(lambda: job.state == "failed")
        self.site.asked.clear()
        shutil.rmtree(self.save)
        self.jobs.act("resume", [job.id])
        self.assertTrue(self.finish(job).is_file())
        self.assertNotIn("360.mp4", dict(self.site.asked))  # what was there already is used


class Names(TestCase):
    def test_whole_names(self):
        def name(**changes) -> str:
            job = {"kind": "video", "label": "1080p", "title": "Title", "part": None} | changes
            return "".join(name_of(SimpleNamespace(**job)))

        self.assertEqual(name(), "Title (1080p)")
        self.assertEqual(name(label="best"), "Title")
        self.assertEqual(name(part=[65, 80]), "Title (1080p, 1m05s-1m20s)")
        self.assertEqual(name(kind="music", label="MP3"), "Title")
        self.assertEqual(name(kind="music", label="MP3", part=[0, 3725.5]), "Title (0m00s-1h02m05.5s)")
        self.assertEqual(name(kind="subtitles", label="English"), "Title (English)")
        self.assertEqual(name(kind="picture", label="JPG"), "Title")

    def test_moments(self):
        self.assertEqual([spoken(moment) for moment in (0, 5, 59.999, 61.25, 600.1, 7200)],
                         ["0m00s", "0m05s", "1m00s", "1m01.25s", "10m00.1s", "2h00m00s"])

    def test_what_windows_does_not_allow(self):
        self.assertEqual(safe('AC/DC: "Live"? <1*2|3\\4>'), "AC⧸DC： ＂Live＂？ ＜1＊2｜3⧹4＞")
        self.assertEqual([safe(name) for name in ("con", "NUL.txt", "Lpt1", "console", " .a. ", "a\n\tb", "a\u200bb")],
                         ["_con", "_NUL.txt", "_Lpt1", "console", "a", "a b", "a b"])

    def test_moving(self):
        def put(*name: str) -> Path:
            file = self.folder / "made.mp4"
            file.write_bytes(b"film")
            place = move(file, self.folder / "save", name, ".mp4")
            self.assertTrue(place.is_file() and not file.exists())
            return place

        (self.folder / "save").mkdir()
        self.assertEqual([put("A", " (720p)").name for _ in range(3)], ["A (720p).mp4", "A (720p) (2).mp4", "A (720p) (3).mp4"])
        self.assertEqual(put("...", "").name, "Video.mp4")
        for title in ("long " * 100, "🎵" * 200):
            place = put(title, " (1080p)")
            self.assertLessEqual(len(str(place).encode("utf-16-le")) // 2, 240)
            self.assertTrue(place.name.endswith(" (1080p).mp4"))


class Numbers(TestCase):
    def setUp(self):
        super().setUp()
        self.now = 100.0
        patch = mock.patch("saver.time.monotonic", lambda: self.now)
        patch.start()
        self.addCleanup(patch.stop)
        self.job = SimpleNamespace(percent=0.0)
        attempt = SimpleNamespace(job=self.job, check=lambda: None, show=lambda **news: vars(self.job).update(news))
        self.meter = Meter(attempt, [1000, 1000], share=50)

    def test_percent_speed_and_time(self):
        for got in range(0, 1001, 100):
            self.meter.count(got)
            self.now += 0.5
        self.assertEqual((self.job.percent, self.job.speed, self.job.left), (25.0, 200, 5))
        self.meter.next()
        self.meter.count(500)
        self.assertEqual(self.job.percent, 37.5)

    def test_what_was_there_already_is_not_speed(self):
        self.meter.count(900)
        self.now += 2
        self.meter.count(950)
        self.assertEqual((self.job.speed, self.job.percent), (25, 23.8))

    def test_starting_again_never_goes_backwards(self):
        for got in (0, 800, 0, 100):
            self.meter.count(got)
            self.now += 1
        self.assertEqual((self.job.percent, self.job.speed), (20.0, 300))

    def test_unknown_sizes(self):
        self.meter._sizes = [None, None]
        self.meter.count(0)
        self.now += 1
        self.meter.count(500)
        self.assertEqual((self.job.percent, self.job.speed, self.job.left), (0.0, 500, None))
        self.meter.listen({"downloaded_bytes": 600, "total_bytes_estimate": 1200.0})
        self.assertEqual(self.meter._sizes, [1200, None])

    def test_the_best_that_fits(self):
        sizes = [SimpleNamespace(name=name) for name in (1080, 720, 480)]
        self.assertEqual([fitting(sizes, choice).name for choice in ("best", "2160", "720", "700", "144")],
                         [1080, 1080, 720, 480, 480])
        self.assertIsNone(fitting([], "720"))
