"""The download list: what runs, waits or is paused, and what comes back after a restart."""

from __future__ import annotations

import ctypes
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import get_type_hints

from library import Library, read_json, usable_folder, write_json
from problems import Problem, problem_from, write_down

AT_ONCE = 3
RETRY_AFTER = (3, 10, 30)  # seconds; after that it is up to the person
RUNNING = ("starting", "downloading", "finishing")
PRIVATE = ("source", "folder", "work")
ELSEWHERE = ".downloader"  # the hidden folder for unfinished files on other drives
HIDDEN = 2


class Stopped(Exception):
    """The job was paused or cancelled."""


@dataclass
class Job:
    item: str
    index: int | None
    link: str
    kind: str  # video, music, picture or subtitles
    choice: str
    label: str
    title: str  # empty for a pasted link that nobody looked up yet
    seconds: int | float | None
    part: list | None
    size: int | None
    source: dict  # how to find the video again: its address, and what the history notes about it
    batch: str | None = None  # the same for all that were ordered together
    id: str = field(default_factory=lambda: secrets.token_hex(6))
    state: str = "waiting"  # then starting, downloading and finishing, or paused, or failed
    percent: int | float = 0.0
    speed: int | None = None
    left: int | None = None
    error: str | None = None
    detail: str = ""
    folder: str | None = None  # where the file will go
    work: str | None = None  # where it is made

    def public(self) -> dict:
        return {name: value for name, value in vars(self).items() if name not in PRIVATE}


class Attempt:
    """One run of a job. After a pause, the next one waits until this one has let go of the files."""

    def __init__(self, job: Job, update: Callable[[Attempt, dict], None]) -> None:
        self.job = job
        self.thread: threading.Thread | None = None
        self._update = update
        self._stop = threading.Event()
        self._process: subprocess.Popen | None = None

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def check(self) -> None:
        if self.stopped:
            raise Stopped

    def show(self, **news: object) -> None:
        """Change what is known about the job."""
        self._update(self, news)

    def guard(self, process: subprocess.Popen) -> None:
        """Make sure that this program doesn't outlive the attempt."""
        self._process = process
        if self.stopped:
            process.kill()

    def stop(self) -> None:
        self._stop.set()
        if self._process:
            self._process.kill()

    def rest(self, seconds: float) -> bool:
        """Wait a little. False if the attempt was stopped meanwhile."""
        return not self._stop.wait(seconds)


class Jobs:
    def __init__(
        self,
        data: Path,
        library: Library,
        make: Callable[[Attempt], Path],
        keep: Callable[[Job, Path], str],
        announce: Callable[[], None],
    ) -> None:
        """`make` produces the file of a job in its work folder, `keep` moves it to its place and returns its piece."""
        self._finished: deque[dict] = deque(maxlen=30)
        self._library = library
        self._make = make
        self._keep = keep
        self._announce = announce
        self._lock = threading.RLock()
        self._closing = False
        self._attempts: dict[str, Attempt] = {}
        self._file = data / "jobs.json"
        self._work = data / "work"
        self._work.mkdir(exist_ok=True)
        saved = read_json(self._file)
        self._jobs = {job.id: job for job in map(_job_from, _list(saved, "jobs")) if job}
        self._batches = _batches_from(saved.get("batches"), self._jobs.values())
        # The folders of jobs that are gone, but that could not be removed yet.
        self._leftovers = {folder for folder in _list(saved, "leftovers") if isinstance(folder, str)}
        self._leftovers |= {str(folder) for folder in self._work.iterdir() if folder.name not in self._jobs}
        if self._leftovers:
            threading.Thread(target=self._clean_up, name="clean up", daemon=True).start()

    # --- For the page ---

    def public(self) -> dict:
        """The whole list, as it is at one moment."""
        with self._lock:
            return {
                "jobs": [job.public() for job in self._jobs.values()],
                "batches": {name: dict(batch) for name, batch in self._batches.items()},
                "finished": list(self._finished),
            }

    @property
    def busy(self) -> bool:
        with self._lock:
            return any(job.state in (*RUNNING, "waiting") for job in self._jobs.values())

    def add(self, jobs: list[Job], batch: dict | None = None) -> list[Job]:
        """Queue new jobs. One that is in the list already goes on instead of running twice.

        `batch` is the title and the link of the list they were chosen from, if they were ordered together.
        """
        with self._lock:
            known = {_purpose(job): job for job in self._jobs.values()}
            added = {_purpose(job): known.get(_purpose(job), job) for job in jobs}
            new = [job for job in added.values() if job.id not in self._jobs]
            if batch and new:
                name = secrets.token_hex(6)
                self._batches[name] = batch | {"count": len(new), "saved": 0}
                for job in new:
                    job.batch = name
            for job in added.values():
                self._resume(job)
                self._jobs[job.id] = job
            self._changed()
            return list(added.values())

    def act(self, action: str, ids: list[str]) -> None:
        """Pause, resume or cancel some of the jobs."""
        step = {"pause": self._pause, "resume": self._resume, "cancel": self._cancel}.get(action)
        if not step:
            raise Problem("bad_request", "action")
        with self._lock:
            for job in [job for job in self._jobs.values() if job.id in ids]:  # the others have finished a moment ago
                step(job)
            self._changed()

    def close(self, patience: float) -> None:
        """Pause everything and note it down, so that the next start can go on from here."""
        until = time.monotonic() + patience
        with self._lock:
            self._closing = True
            for job in self._jobs.values():
                self._pause(job)
            self._changed()
        for attempt in list(self._attempts.values()):
            attempt.thread.join(max(0.0, until - time.monotonic()))

    # --- Steps, all of them under the lock ---

    def _pause(self, job: Job) -> None:
        if job.state in RUNNING:
            self._attempts[job.id].stop()
        if job.state in (*RUNNING, "waiting"):
            job.state, job.speed, job.left = "paused", None, None

    def _resume(self, job: Job) -> None:
        if job.state in ("paused", "failed"):
            job.state, job.error, job.detail = "waiting", None, ""

    def _cancel(self, job: Job) -> None:
        self._remove(job, count=-1)
        attempt = self._attempts.pop(job.id, None)
        if attempt:
            attempt.stop()
        if job.work:
            self._discard(job.work, attempt)

    def _remove(self, job: Job, count: int = 0, saved: int = 0) -> None:
        """Take a job off the list, and its batch with the last of its jobs."""
        del self._jobs[job.id]
        if job.batch:
            batch = self._batches[job.batch]
            batch["count"] += count
            batch["saved"] += saved
            if all(other.batch != job.batch for other in self._jobs.values()):
                del self._batches[job.batch]

    def _changed(self) -> None:
        """Start what may start, note everything down and tell the page."""
        running = sum(job.state in RUNNING for job in self._jobs.values())
        for job in self._jobs.values():
            if running < AT_ONCE and job.state == "waiting" and not self._closing:
                running += 1
                job.state = "starting"
                before = self._attempts.get(job.id)
                attempt = self._attempts[job.id] = Attempt(job, self._update)
                attempt.thread = threading.Thread(target=self._run, args=(attempt, before), name=job.kind, daemon=True)
                attempt.thread.start()
        self._note_down()
        self._announce()

    def _note_down(self) -> None:
        write_json(self._file, {
            "jobs": [asdict(job) for job in self._jobs.values()], "batches": self._batches,
            "leftovers": sorted(self._leftovers),
        })

    def _update(self, attempt: Attempt, news: dict) -> None:
        with self._lock:
            if attempt.stopped:  # by now the job may belong to another attempt
                return
            job = attempt.job
            if job.work and news.get("work", job.work) != job.work:
                self._discard(job.work)
            for name, value in news.items():
                setattr(job, name, value)
            if "work" in news:
                self._note_down()
            self._announce()

    # --- Running a job ---

    def _run(self, attempt: Attempt, before: Attempt | None) -> None:
        if before:
            before.thread.join()
        job = attempt.job
        waits = iter(RETRY_AFTER)
        wait = 0
        while wait is not None and attempt.rest(wait):
            reached = job.percent
            try:
                self._find_place(attempt)
                file = self._make(attempt)
                with self._lock:
                    if not attempt.stopped:  # from here on it can't be paused or cancelled any more
                        self._finish(job, self._keep(job, file))
                return
            except Exception as error:
                if attempt.stopped:
                    return  # and that is why it went wrong
                problem = problem_from(error)
                if problem.code == "unknown":
                    write_down()
            if job.percent > reached:
                waits = iter(RETRY_AFTER)  # it was getting somewhere, so be as patient as at first
            wait = next(waits, None) if problem.code == "offline" else None
            attempt.show(state="starting", speed=None, left=None)
        with self._lock:
            if not attempt.stopped:
                job.state, job.error, job.detail = "failed", problem.code, problem.detail
                job.title = job.title or job.source["url"]
                self._changed()

    def _find_place(self, attempt: Attempt) -> None:
        """Decide where the file will go. It is made on the same drive, so that the last step is instant."""
        folder = usable_folder(self._library.folder)
        drive, work = os.stat(folder).st_dev, attempt.job.work
        if not work or not os.path.isdir(work) or os.stat(work).st_dev != drive:
            here = os.stat(self._work).st_dev == drive
            work = str((self._work if here else folder / ELSEWHERE) / attempt.job.id)
        attempt.show(folder=str(folder), work=work)
        attempt.check()
        os.makedirs(work, exist_ok=True)
        if os.path.basename(os.path.dirname(work)) == ELSEWHERE:
            ctypes.windll.kernel32.SetFileAttributesW(os.path.dirname(work), HIDDEN)

    def _finish(self, job: Job, piece: str) -> None:
        self._remove(job, saved=1)
        shown = ("item", "index", "link", "kind", "choice", "label", "part", "title")
        self._finished.append(
            {"job": job.id, "piece": piece, "at": time.time()} | {name: getattr(job, name) for name in shown}
        )
        self._discard(job.work, self._attempts.pop(job.id))
        self._changed()

    # --- Cleaning up ---

    def _discard(self, work: str, attempt: Attempt | None = None) -> None:
        self._leftovers.add(work)
        threading.Thread(target=self._clean_up, args=(attempt,), name="clean up", daemon=True).start()

    def _clean_up(self, attempt: Attempt | None = None) -> None:
        """Remove the folders of jobs that are gone, once nothing uses them any more."""
        if attempt:
            attempt.thread.join()
        with self._lock:
            leftovers = {folder for folder in self._leftovers if self._is_ours(Path(folder))}
        for folder in map(Path, leftovers):
            shutil.rmtree(folder, ignore_errors=True)
            if folder.parent.name == ELSEWHERE:
                try:
                    folder.parent.rmdir()
                except OSError:  # it isn't empty yet
                    pass
        with self._lock:
            # What is on a drive that isn't connected right now stays noted.
            self._leftovers = {
                folder for folder in self._leftovers
                if folder not in leftovers or os.path.exists(folder) or not os.path.exists(Path(folder).anchor)
            }
            self._note_down()

    def _is_ours(self, folder: Path) -> bool:
        """Whatever a damaged list may say, nothing else is ever removed."""
        in_place = folder.parent == self._work or folder.is_absolute() and folder.parent.name == ELSEWHERE
        return in_place and bool(re.fullmatch("[0-9a-f]{12}", folder.name))


def _purpose(job: Job) -> tuple:
    return job.source["url"], job.source["inside"], job.kind, job.choice, *(job.part or ())


def _list(saved: dict, name: str) -> list:
    return saved[name] if isinstance(saved.get(name), list) else []


def _batches_from(saved: object, jobs: Iterable[Job]) -> dict[str, dict]:
    """The batches from the last time. A job whose batch got lost is one on its own."""
    shape = {"title": (str, type(None)), "link": (str, type(None)), "count": int, "saved": int}
    batches = {
        name: batch for name, batch in (saved.items() if isinstance(saved, dict) else ())
        if isinstance(batch, dict) and batch.keys() == shape.keys()
        and all(isinstance(batch[key], kind) for key, kind in shape.items())
    }
    for job in jobs:
        if job.batch not in batches:
            job.batch = None
    return {job.batch: batches[job.batch] for job in jobs if job.batch}


def _job_from(saved: object) -> Job | None:
    """A job from the last time. Whatever it was doing then, now it is paused."""
    shape = get_type_hints(Job)
    if not isinstance(saved, dict) or saved.keys() != shape.keys():
        return None
    if not all(isinstance(saved[name], kind) for name, kind in shape.items()):
        return None
    if saved["source"].keys() != {"url", "site", "inside", "about"}:
        return None
    job = Job(**saved)
    if job.state != "failed":
        job.state, job.speed, job.left = "paused", None, None
    return job
