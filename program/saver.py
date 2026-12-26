"""Makes the files: fetches what a job needs, puts it together and moves the result into the person's folder."""

from __future__ import annotations

import itertools
import os
import re
import shutil
import time
from collections import deque
from pathlib import Path

import clip
import media
from engine import ANY_VIDEO, MUSIC, SIZED_VIDEO, Engine, Video, has_sound, pick, qualities, video_order
from jobs import Attempt, Job
from library import Library, link_id, patiently, usable_folder
from problems import Problem, problem_from
from runtime import Runtime

SPARE = 20_000_000  # bytes that should stay free on the drive
WINDOW = 8  # seconds over which the speed is averaged
LONGEST_PATH = 240  # Windows' own programs can't open files with a longer path than 259
LOOKALIKES = str.maketrans({"/": "⧸", "\\": "⧹"} | {sign: chr(ord(sign) + 0xFEE0) for sign in '"*:<>?|'})
RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)


class Saver:
    def __init__(self, engine: Engine, library: Library, runtime: Runtime) -> None:
        self.engine = engine
        self.library = library
        self.runtime = runtime

    def job(self, item_id: str, index: int | None, kind: str, choice: str, part: list | None) -> Job:
        """What was asked for, as something the download list can work on."""
        item, video = self.engine.find(item_id, index)
        offered = next((one for one in item.choices if (one["kind"], one["choice"]) == (kind, choice)), None)
        if not offered or part is not None and kind not in ("video", "music"):
            raise Problem("bad_request", "choice")
        if part is not None:
            clip.check(part, video.seconds)
        about = item.about(video)
        return Job(
            item=item.id, index=None if item.single else index, link=link_id(about["url"]), kind=kind, choice=choice,
            label=offered["label"], title=video.title or "", seconds=video.seconds, part=part,
            size=None if part else offered.get("size"),
            source={"url": video.url, "site": video.site, "inside": video.inside, "about": about},
        )

    # --- Making a file ---

    def make(self, attempt: Attempt) -> Path:
        """Make the file of a job in its work folder."""
        job = attempt.job
        make = {"video": self._video, "music": self._music, "picture": self._cover, "subtitles": self._subtitles}[job.kind]
        self.runtime.wait()
        video = self.engine.video(job.item, job.index, job.source)
        for again in (False, True):
            attempt.check()
            self.engine.fill(video, again)
            source = job.source if job.source["about"]["list"] else job.source | {"about": video.about}
            attempt.show(title=video.title, seconds=video.seconds, source=source)
            attempt.check()
            try:
                return make(attempt, video)
            except Exception as error:
                # The addresses may have expired, and YouTube refuses some without any reason.
                if again or problem_from(error).code not in ("refused", "unavailable"):
                    raise
        raise AssertionError("unreachable")

    def _video(self, attempt: Attempt, video: Video) -> Path:
        job = attempt.job
        quality = fitting(qualities(video.info), job.choice)
        with self.engine.ydl(format=SIZED_VIDEO if quality else ANY_VIDEO) as ydl:
            streams = pick(ydl, video.info, video_order(quality) if quality else [])
        attempt.show(label=f"{quality.name}p" if quality else "best")
        files = self._fetch(attempt, video, streams, share=60 if job.part else 98)
        arguments = [*clip.inputs(files, job.part), "-map", "0:v:0", "-map", f"{len(files) - 1}:a:0?"]
        if job.part:
            arguments += [*clip.cut_picture(job.part), *clip.cut_sound(job.part), "-c:a", "aac", "-b:a", "192k"]
        else:
            arguments += ["-c", "copy"]
        return self._finish(attempt, video, [*arguments, "-movflags", "+faststart"], ".mp4")

    def _music(self, attempt: Attempt, video: Video) -> Path:
        job = attempt.job
        if not has_sound(video.info):
            raise Problem("silent")
        # The M4A stream has an index, so that a part of it can be fetched alone.
        _, wanted, order = MUSIC["m4a" if job.part else job.choice]
        with self.engine.ydl(format=wanted) as ydl:
            streams = pick(ydl, video.info, order)
        files = self._fetch(attempt, video, streams, share=60 if job.part else 80 if job.choice == "mp3" else 95)
        arguments = clip.inputs(files, job.part)
        try:
            cover = self._cover(attempt, video)
            arguments += ["-i", cover, "-map", "1:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
        except Problem:  # a song without its picture is better than none
            pass
        arguments += ["-map", "0:a:0", "-map_metadata", -1]
        for name, value in tags_of(video).items():
            arguments += ["-metadata", f"{name}={value}"]
        if job.part:
            arguments += clip.cut_sound(job.part)
        if job.choice == "mp3":
            # Version 3 of the tags is the one that Windows and old players can read.
            return self._finish(attempt, video, [*arguments, "-c:a", "libmp3lame", "-q:a", 0, "-id3v2_version", 3], ".mp3")
        original = not job.part and (streams[0].get("acodec") or "").startswith("mp4a")
        codec = ["-c:a", "copy"] if original else ["-c:a", "aac", "-b:a", "192k"]
        return self._finish(attempt, video, [*arguments, *codec, "-movflags", "+faststart"], ".m4a")

    def _cover(self, attempt: Attempt, video: Video) -> Path:
        """The cover as a JPG, which everything can show."""
        found = self.engine.fetch(video.picture)
        if not found:
            raise Problem("offline" if video.picture.addresses else "unavailable", "The picture didn't arrive.")
        data, kind = found
        file = Path(attempt.job.work, "cover.jpg")
        if kind == "image/jpeg":
            file.write_bytes(data)
        else:
            source = file.with_suffix(".source")
            source.write_bytes(data)
            media.run(self.runtime.ffmpeg, ["-i", source, "-frames:v", 1, "-q:v", 2, file], attempt)
        return file

    def _subtitles(self, attempt: Attempt, video: Video) -> Path:
        found = video.subtitles.get(attempt.job.choice)
        if not found:
            raise Problem("unavailable", "These subtitles are gone.")
        kinds = ("srt", "vtt", "ass", "ttml")  # best first; ffmpeg can read the others
        best = min(found["files"], key=lambda file: kinds.index(file["ext"]) if file["ext"] in kinds else len(kinds))
        file = Path(attempt.job.work, f"subtitles.{best['ext']}")
        if best.get("data"):
            file.write_text(best["data"], "utf-8")
        else:
            with self.engine.ydl() as ydl, ydl.urlopen(best["url"]) as reply:
                file.write_bytes(reply.read())
        return file if best["ext"] == "srt" else self._finish(attempt, video, ["-i", file], ".srt")

    # --- Fetching and putting together ---

    def _fetch(self, attempt: Attempt, video: Video, streams: list[dict], share: int) -> list[tuple[Path, bool]]:
        """Get the streams, or only the pieces of them that a part needs. Tells for each whether it is whole.

        What an earlier attempt already got is used again. `share` is how much of the job this is, in percent.
        """
        job, work = attempt.job, Path(attempt.job.work)
        wait = {"http": lambda n: attempt.check(), "fragment": lambda n: attempt.check()}
        with self.engine.ydl(retry_sleep_functions=wait, skip_unavailable_fragments=False) as ydl:
            pieces = [clip.pieces_for(ydl, stream, job.part) if job.part else None for stream in streams]
            sizes = [found.size if found else stream.get("filesize") or stream.get("filesize_approx")
                     for stream, found in zip(streams, pieces)]
            if all(sizes):
                # Everything is there twice for a moment: as it was fetched, and put together.
                here = sum(file.stat().st_size for file in work.iterdir())
                if shutil.disk_usage(work).free < 2 * sum(sizes) - here + SPARE:
                    raise Problem("disk_full", f"{2 * sum(sizes)} bytes are needed.")
                attempt.show(size=int(sum(sizes)))
            meter = Meter(attempt, sizes, share)
            ydl.add_progress_hook(meter.listen)

            files = []
            for stream, found in zip(streams, pieces):
                # The name says exactly what is inside, so that an unfinished file is never continued with something else.
                inside = f"{found.first}-{found.last}" if found else stream.get("filesize") or "whole"
                file = work / f"{re.sub(r'\W', '-', stream['format_id'])}.{inside}.{stream['ext']}"
                if found:
                    clip.fetch(ydl, stream, found, file, meter.count)
                else:
                    ydl.dl(str(file), {key: value for key, value in video.info.items() if key != "formats"} | stream)
                meter.next()
                files.append((file, not found))
        return files

    def _finish(self, attempt: Attempt, video: Video, arguments: list[object], suffix: str) -> Path:
        """Let ffmpeg make the file."""
        job, begun = attempt.job, attempt.job.percent
        attempt.show(state="finishing", speed=None, left=None)
        file = Path(job.work, "made" + suffix)
        media.run(
            self.runtime.ffmpeg, [*arguments, file], attempt,
            job.part[1] - job.part[0] if job.part else video.seconds,
            lambda done: attempt.show(percent=round(begun + (100 - begun) * done, 1)),
        )
        return file

    # --- Handing it over ---

    def keep(self, job: Job, file: Path) -> str:
        """Move a finished file to where the person wants it and note it in the history."""
        size = file.stat().st_size
        place = move(file, usable_folder(Path(job.folder)), name_of(job), file.suffix)
        about = job.source["about"]
        if not about["list"]:
            self.engine.save_cover(job.link, self.engine.video(job.item, job.index, job.source).picture)
        asked = f"{job.choice}p" if job.choice.isdigit() else "best" if job.kind == "video" else job.label
        return self.library.keep(about, {
            "kind": job.kind, "choice": job.choice, "label": job.label, "asked": asked, "size": size,
            "part": job.part, "files": [str(place)],
        })


class Meter:
    """Turns bytes into percent, speed and time left that are calm enough to read."""

    def __init__(self, attempt: Attempt, sizes: list[int | None], share: int) -> None:
        self._attempt = attempt
        self._share = share
        self._sizes = list(sizes)
        self._file = 0  # which of the files is being fetched
        self._done = 0  # bytes of the files before it
        self._last: int | None = None  # bytes of this one, when it was last heard of
        self._new = 0  # bytes that really came through the line, and not from an earlier attempt
        self._seen: deque[tuple[float, int]] = deque()  # when there were how many new bytes
        self._told = 0.0

    def listen(self, update: dict) -> None:
        """For yt-dlp, which reports its progress in its own way."""
        size = update.get("total_bytes") or update.get("total_bytes_estimate")
        if size:
            self._sizes[self._file] = int(size)
        self.count(int(update.get("downloaded_bytes") or size or 0))

    def next(self) -> None:
        """The next file begins."""
        self._done += self._last or 0
        self._last = None
        self._file += 1

    def count(self, got: int) -> None:
        """Take note of how much of a file has arrived. Ends the attempt if it was stopped."""
        self._attempt.check()
        if self._last is not None:
            self._new += max(0, got - self._last)  # some sites can only start again from the beginning
        self._last = got
        now, arrived = time.monotonic(), self._done + got
        self._seen.append((now, self._new))
        while now - self._seen[0][0] > WINDOW:
            self._seen.popleft()

        news: dict = {"state": "downloading"}
        total = sum(self._sizes) if all(self._sizes) else 0
        if total:
            percent = self._share * min(1.0, arrived / total)
            news["percent"] = round(max(percent, self._attempt.job.percent), 1)
        since, before = self._seen[0]
        if now - self._told >= 1 and now - since >= 1:  # numbers that change more often can't be read
            self._told = now
            speed = (self._new - before) / (now - since)
            news["speed"] = int(speed)
            news["left"] = round((total - arrived) / speed) if total and speed else None
        self._attempt.show(**news)


def fitting(sizes: list, choice: str):
    """The best quality that isn't above the chosen one, or the smallest there is. None if no sizes are known."""
    if not sizes or choice == "best":
        return sizes[0] if sizes else None
    return next((quality for quality in sizes if quality.name <= int(choice)), sizes[-1])


def tags_of(video: Video) -> dict:
    """What music players show about a song."""
    info, date = video.info, video.info.get("upload_date") or ""
    tags = {
        "title": info.get("track") or video.title, "artist": info.get("artist") or video.author, "album": info.get("album"),
        "date": f"{date[:4]}-{date[4:6]}-{date[6:]}" if len(date) == 8 else None, "comment": video.url,
    }
    return {name: value for name, value in tags.items() if value}


# --- Names of files --------------------------------------------------------------


def name_of(job: Job) -> tuple[str, str]:
    """The title, and what comes after it: Title (1080p, 1m05s-1m20s)"""
    notes = [job.label] if job.kind in ("video", "subtitles") and job.label != "best" else []
    if job.part:
        notes.append("-".join(map(spoken, job.part)))
    return job.title, f" ({', '.join(notes)})" if notes else ""


def spoken(seconds: float) -> str:
    minutes, rest = divmod(round(seconds, 2), 60)
    hours, minutes = divmod(int(minutes), 60)
    rest = f"{rest:05.2f}".removesuffix("0").removesuffix(".0")
    return f"{hours}h{minutes:02}m{rest}s" if hours else f"{minutes}m{rest}s"


def safe(text: str) -> str:
    """Replace what Windows doesn't allow in names with signs that look the same."""
    text = re.sub(r"\s+", " ", "".join(sign if sign.isprintable() else " " for sign in text.translate(LOOKALIKES))).strip(" .")
    return f"_{text}" if RESERVED.fullmatch(text) else text


def move(file: Path, folder: Path, name: tuple[str, str], suffix: str) -> Path:
    """Give a file its name in the person's folder, without ever replacing another one."""
    title, notes = safe(name[0]) or "Video", safe(name[1])
    for number in itertools.count(1):
        ending = (f" {notes}" if notes else "") + (f" ({number})" if number > 1 else "") + suffix
        place = folder / (shortened(title, LONGEST_PATH - len(str(folder / ending))) + ending)
        try:
            patiently(lambda: os.rename(file, place))
            return place
        except FileExistsError:
            continue
    raise AssertionError("unreachable")


def shortened(title: str, room: int) -> str:
    """Windows counts a sign such as an emoji as two."""
    while len(title) > 20 and len(title.encode("utf-16-le")) // 2 > room:
        title = title[:-1]
    return title.rstrip(" .")
