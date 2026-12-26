import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import jobs
from jobs import Attempt, Job, Jobs
from problems import Problem

from . import TestCase, wait_for_threads


def job(number: int = 1, **changes) -> Job:
    source = {"url": f"https://example.com/{number}", "site": "Example", "inside": None, "about": {}}
    return Job(**{"item": "i", "index": None, "link": "l", "kind": "video", "choice": "720", "label": "720p",
                  "title": f"Film {number}", "seconds": 60, "part": None, "size": 1000, "source": source} | changes)


class JobsTest(TestCase):
    def setUp(self):
        super().setUp()
        self.data, self.save = self.folder / "data", self.folder / "save"
        self.data.mkdir()
        self.go = threading.Event()  # lets the pretended downloads end
        self.begun: list[str] = []
        self.kept: list[str] = []
        self.jobs = self.open()
        self.addCleanup(wait_for_threads, "clean up")
        self.addCleanup(lambda: self.jobs.close(5))

    def open(self) -> Jobs:
        return Jobs(self.data, SimpleNamespace(folder=self.save), self.make, self.keep, lambda: None)

    def make(self, attempt: Attempt) -> Path:
        self.begun.append(attempt.job.title)
        file = Path(attempt.job.work, "film.part")
        with file.open("ab") as target:
            target.write(b"x")
        attempt.show(state="downloading", percent=50.0, speed=1000, left=5)
        while not self.go.wait(0.005):
            attempt.check()
        return file

    def keep(self, job: Job, file: Path) -> str:
        os.replace(file, self.save / job.title)
        self.kept.append(job.title)
        return "piece"

    @property
    def listed(self) -> list[dict]:
        return self.jobs.public()["jobs"]

    @property
    def finished(self) -> list[dict]:
        return self.jobs.public()["finished"]

    @property
    def batches(self) -> list[dict]:
        return list(self.jobs.public()["batches"].values())

    def act(self, action: str, *which: Job | dict) -> None:
        self.jobs.act(action, [job["id"] if isinstance(job, dict) else job.id for job in which])

    def states(self) -> list[str]:
        return [job["state"] for job in self.listed]

    def run_until(self, *states: str) -> None:
        self.wait_until(lambda: self.states() == list(states))

    def nothing_left(self) -> bool:
        return not list((self.data / "work").iterdir())


class Queue(JobsTest):
    def test_three_at_once_and_the_rest_in_order(self):
        self.jobs.add([job(number) for number in range(1, 6)])
        self.run_until("downloading", "downloading", "downloading", "waiting", "waiting")
        self.assertTrue(self.jobs.busy)
        self.go.set()
        self.wait_until(lambda: len(self.finished) == 5)
        self.assertEqual(sorted(self.kept), [f"Film {number}" for number in range(1, 6)])
        self.assertFalse(self.jobs.busy)
        self.wait_until(self.nothing_left)

    def test_what_the_page_sees(self):
        one = self.jobs.add([job(index=4, part=[1, 2])])[0]
        self.run_until("downloading")
        self.assertEqual(set(self.listed[0]), {
            "id", "item", "index", "batch", "link", "kind", "choice", "label", "title", "seconds", "part", "state",
            "percent", "speed", "left", "size", "error", "detail",
        })
        self.go.set()
        self.wait_until(lambda: self.finished)
        done = self.finished[0]
        self.assertAlmostEqual(done.pop("at"), time.time(), delta=10)
        self.assertEqual(done, {
            "job": one.id, "item": "i", "index": 4, "link": "l", "piece": "piece", "kind": "video", "choice": "720",
            "label": "720p", "part": [1, 2], "title": "Film 1",
        })

    def test_the_same_wish_twice_is_one_download(self):
        first = self.jobs.add([job()])[0]
        self.assertIs(self.jobs.add([job()])[0], first)
        self.assertEqual(len(self.jobs.add([job(2), job(2), job(2, part=[1, 2]), job(2, choice="480")])), 3)
        self.act("pause", first)
        self.jobs.add([job()])  # asking again is another way to resume
        self.assertNotIn("paused", self.states())

    def test_pause_and_resume(self):
        paused = self.jobs.add([job(1), job(2), job(3), job(4)])[0]
        self.run_until("downloading", "downloading", "downloading", "waiting")
        self.act("pause", paused)
        self.run_until("paused", "downloading", "downloading", "downloading")
        self.assertEqual((paused.speed, paused.left, paused.percent), (None, None, 50.0))
        self.act("resume", paused)
        self.assertEqual(self.states()[0], "waiting")
        self.go.set()
        self.wait_until(lambda: len(self.kept) == 4)
        self.assertEqual((self.save / "Film 1").read_bytes(), b"xx")  # the second attempt went on with the file

    def test_several_at_once(self):
        added = self.jobs.add([job(number) for number in range(1, 6)])
        self.act("pause", *added)
        self.assertEqual(self.states(), ["paused"] * 5)
        self.act("resume", *added[1:])
        self.run_until("paused", "downloading", "downloading", "downloading", "waiting")
        self.jobs.act("pause", [])
        self.jobs.act("pause", ["gone already", 7, None, []])
        self.assertEqual(self.states().count("paused"), 1)
        for action in ("pause-all", "stop", ""):
            with self.assertRaises(Problem):
                self.act(action, *added)

    def test_batches(self):
        """Jobs that were ordered together, while one of them was there already."""
        alone = self.jobs.add([job(1)])[0]
        films, others = {"title": "Films", "link": "f"}, {"title": None, "link": None}
        together = self.jobs.add([job(number) for number in range(1, 6)], films)
        self.assertEqual(len(together), 5)
        self.assertEqual(self.batches, [films | {"count": 4, "saved": 0}])
        self.jobs.add([job(6)], others)
        self.assertEqual(self.batches, [films | {"count": 4, "saved": 0}, others | {"count": 1, "saved": 0}])
        self.assertEqual([bool(one["batch"]) for one in self.listed], [False] + [True] * 5)
        self.assertEqual(self.jobs.add([job(6)], films)[0].title, "Film 6")  # it stays where it was
        self.assertEqual(len(self.batches), 2)

        self.act("cancel", together[4], self.listed[-1])
        self.assertEqual(self.batches, [films | {"count": 3, "saved": 0}])
        self.run_until("downloading", "downloading", "downloading", "waiting")
        self.act("pause", together[3])
        self.go.set()
        self.run_until("paused")
        self.assertEqual(self.batches, [films | {"count": 3, "saved": 2}])
        self.assertIsNone(alone.batch)
        self.act("cancel", together[3])
        self.assertEqual(self.batches, [])

    def test_cancel_in_every_state(self):
        waiting = self.jobs.add([job(number) for number in range(1, 6)])[4]
        self.run_until("downloading", "downloading", "downloading", "waiting", "waiting")
        self.act("cancel", waiting)
        running, paused = self.listed[:2]
        self.act("pause", paused)
        self.act("cancel", running, paused)
        self.assertEqual([one["title"] for one in self.listed], ["Film 3", "Film 4"])
        self.go.set()
        self.wait_until(lambda: len(self.kept) == 2)
        self.wait_until(self.nothing_left)
        self.assertEqual(sorted(os.listdir(self.save)), ["Film 3", "Film 4"])

    def test_stopping_ends_the_program_it_started(self):
        def make(attempt):
            process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            attempt.guard(process)
            started.append(process)
            process.wait()
            attempt.check()

        started = []
        self.jobs._make = make
        one = self.jobs.add([job()])[0]
        self.wait_until(lambda: started)
        self.act("cancel", one)
        self.wait_until(lambda: started[0].poll() is not None)
        self.wait_until(self.nothing_left)


class Trouble(JobsTest):
    def fail(self, *problems) -> None:
        """Let the next attempts go wrong, one after the other."""
        coming = iter(problems)

        def make(attempt):
            problem = next(coming, None)
            if problem:
                raise problem
            return self.make(attempt)
        self.jobs._make = make

    def test_network_trouble_is_tried_again(self):
        self.fail(*[ConnectionError("connection lost")] * 3)
        self.go.set()
        with mock.patch("jobs.RETRY_AFTER", (0.01, 0.01, 0.01)):
            self.jobs.add([job()])
            self.wait_until(lambda: self.kept == ["Film 1"])

    def test_and_given_up_after_the_third_time(self):
        self.fail(*[ConnectionError("connection lost")] * 4)
        with mock.patch("jobs.RETRY_AFTER", (0.01, 0.01, 0.01)):
            one = self.jobs.add([job()])[0]
            self.run_until("failed")
        self.assertEqual((one.error, one.detail, self.jobs.busy), ("offline", "connection lost", False))
        self.go.set()
        self.act("resume", one)
        self.wait_until(lambda: self.kept == ["Film 1"])

    def test_waiting_for_the_network_can_be_paused(self):
        self.fail(ConnectionError("connection lost"))
        one = self.jobs.add([job()])[0]
        self.act("pause", one)
        self.jobs._attempts[one.id].thread.join(1)
        self.assertFalse(self.jobs._attempts[one.id].thread.is_alive())
        self.assertEqual(self.states(), ["paused"])

    def test_other_trouble_is_told_at_once(self):
        self.fail(Problem("private"))
        one = self.jobs.add([job(title="")])[0]
        self.run_until("failed")
        self.assertEqual((one.error, one.title), ("private", "https://example.com/1"))

    def test_a_folder_that_cannot_be_used(self):
        self.save.write_text("this is a file")
        self.jobs.add([job()])
        self.run_until("failed")
        self.assertEqual(self.listed[0]["error"], "folder_unusable")


class Restart(JobsTest):
    def test_unfinished_jobs_come_back_paused(self):
        self.jobs.add([job(number, part=[1, 2.5]) for number in range(1, 5)], {"title": "Films", "link": "f"})
        self.run_until("downloading", "downloading", "downloading", "waiting")
        self.jobs.close(5)
        before = [(one["id"], one["percent"], one["part"], one["batch"]) for one in self.listed]
        self.jobs = self.open()
        self.assertEqual(self.states(), ["paused"] * 4)
        self.assertEqual([(one["id"], one["percent"], one["part"], one["batch"]) for one in self.listed], before)
        self.assertEqual(self.batches, [{"title": "Films", "link": "f", "count": 4, "saved": 0}])
        self.go.set()
        self.act("resume", *self.listed)
        self.wait_until(lambda: len(self.kept) == 4)
        self.assertEqual((self.save / "Film 1").read_bytes(), b"xx")

    def test_failed_jobs_stay_failed(self):
        self.jobs._make = mock.Mock(side_effect=Problem("country"))
        self.jobs.add([job()])
        self.run_until("failed")
        self.jobs.close(5)
        self.jobs = self.open()
        self.assertEqual([(one["state"], one["error"]) for one in self.listed], [("failed", "country")])

    def test_after_a_crash(self):
        """Nobody had the time to note that a job was paused, or to clean up behind another one."""
        self.jobs.add([job()])
        self.run_until("downloading")
        noted = (self.data / "jobs.json").read_text()
        self.jobs.close(5)
        (self.data / "jobs.json").write_text(noted)
        (self.data / "work" / "0123456789ab").mkdir()
        self.jobs = self.open()
        self.assertEqual(self.states(), ["paused"])
        self.wait_until(lambda: len(list((self.data / "work").iterdir())) == 1)

    def test_a_damaged_list(self):
        good = jobs.asdict(job())
        for text in ("{", "[]", '{"jobs": 7}', json.dumps({"jobs": [None, {}, good | {"part": 5}, good | {"x": 1}]})):
            (self.data / "jobs.json").write_text(text)
            self.assertEqual(self.open().public()["jobs"], [], text)
        (self.data / "jobs.json").write_text(json.dumps({"jobs": [good, {}]}))
        self.assertEqual(len(self.open().public()["jobs"]), 1)

    def test_damaged_batches(self):
        """A job must never name a batch that isn't there, and a batch must not stay without jobs."""
        good = {"title": None, "link": None, "count": 2, "saved": 1}
        listed = [jobs.asdict(job(number, batch=name)) for number, name in enumerate(("a", "b", "c", None))]
        for batches in (None, 7, [], {}, {"a": good, "b": 5, "c": good | {"count": "2"}, "d": good, "e": {}}):
            (self.data / "jobs.json").write_text(json.dumps({"jobs": listed, "batches": batches}))
            found = self.open().public()
            whole = {"a": good} if isinstance(batches, dict) and "a" in batches else {}
            self.assertEqual((found["batches"], len(found["jobs"])), (whole, 4))
            self.assertEqual({one["batch"] for one in found["jobs"]}, {None, *whole})

    def test_only_work_folders_would_be_removed(self):
        """Whatever a damaged list names. Nothing is removed here, only written down."""
        ours = self.folder / ".downloader" / "0123456789ab"
        others = [self.folder / "photos", self.save / "0123456789ab", self.folder / ".downloader" / "photos"]
        for folder in (*others, ours):
            folder.mkdir(parents=True)
        listed = [str(folder) for folder in (*others, ours)] + ["0123456789ab", "photos"]
        (self.data / "jobs.json").write_text(json.dumps({"jobs": [], "leftovers": listed}))
        with mock.patch("jobs.shutil.rmtree") as removed:
            self.jobs = self.open()
            self.wait_until(lambda: removed.called)
            time.sleep(0.1)
        self.assertEqual([call.args[0] for call in removed.call_args_list], [ours])


class Places(JobsTest):
    def pretend_other_drive(self) -> None:
        real = os.stat

        def stat(path, **options):
            found = real(path, **options)
            other = str(path).startswith(str(self.save))
            return SimpleNamespace(st_dev=found.st_dev + other, st_mode=found.st_mode)
        patch = mock.patch("jobs.os.stat", stat)
        patch.start()
        self.addCleanup(patch.stop)

    def hidden(self, folder: Path) -> bool:
        seen = subprocess.run(["attrib", str(folder)], capture_output=True, text=True).stdout
        return "H" in seen.split(str(folder.anchor))[0]

    def test_unfinished_files_are_on_the_same_drive(self):
        self.pretend_other_drive()
        one = self.jobs.add([job()])[0]
        self.run_until("downloading")
        place = self.save / ".downloader"
        self.assertEqual(Path(one.work), place / one.id)
        self.assertTrue(self.hidden(place))
        self.go.set()
        self.wait_until(lambda: not place.exists())
        self.assertEqual(os.listdir(self.save), ["Film 1"])

    def test_another_drive_was_chosen_while_paused(self):
        one = self.jobs.add([job()])[0]
        self.run_until("downloading")
        before = Path(one.work)
        self.assertEqual(before.parent, self.data / "work")
        self.act("pause", one)
        self.pretend_other_drive()
        self.go.set()
        self.act("resume", one)
        self.wait_until(lambda: self.kept == ["Film 1"])
        self.wait_until(lambda: not before.exists())


class Closing(JobsTest):
    def test_is_quick_and_starts_nothing_new(self):
        self.jobs.add([job(number) for number in range(1, 7)])
        self.run_until("downloading", "downloading", "downloading", "waiting", "waiting", "waiting")
        begun = time.monotonic()
        self.jobs.close(3)
        self.assertLess(time.monotonic() - begun, 1)
        self.assertEqual((self.states(), len(self.begun)), (["paused"] * 6, 3))
