"""Looks up links: what is behind them, and what can be saved from it."""

from __future__ import annotations

import copy
import re
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

import clip
import media
from library import Library, link_id
from links import address, cover_of_link, links_in, playlist_of, site_of, site_of_link
from problems import Problem, problem_from
from reader import LONGEST_LIST, Reader, is_live, is_plain
from runtime import Runtime

if TYPE_CHECKING:
    import yt_dlp  # only imported for real once runtime.py has chosen the version

LOOKUP_LIFETIME = 3600  # seconds; the media addresses behind a link expire after a few hours
KEPT_ITEMS = 60
MOST_LINKS = 50
COVER_FAILURES = 4  # of the line; there may be forty addresses, and each could take ten seconds

ANY_VIDEO = "bv*+ba/b/bv*"
# Instagram also lists files without saying their size; a chosen quality must not land on one of those.
SIZED_VIDEO = "bv*[height>0]+ba/b[height>0]/bv*[height>0]/" + ANY_VIDEO
MUSIC = {
    # choice: (label, format, order of preference)
    "mp3": ("MP3", "ba[format_id!*=drc]/ba/b", ["lang", "channels:2", "acodec:opus"]),
    "m4a": ("M4A", "ba[ext=m4a]/ba/b", ["lang", "channels:2", "acodec:aac"]),
}
MP3_BYTES_PER_SECOND = 245_000 / 8  # average of ffmpeg's best variable-rate MP3
LIST_CHOICES = [("video", "best", "best"), ("video", "1080", "1080p"), ("video", "720", "720p"), ("video", "480", "480p"),
                ("music", "mp3", "MP3"), ("music", "m4a", "M4A")]
FIRST_LANGUAGES = ("en", "ru", "uz")


@dataclass
class Picture:
    """A cover: where it may be found, best first, and what was found."""

    addresses: list[str] = field(default_factory=list)
    data: tuple[bytes, str] | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


@dataclass
class Video:
    """One video. Lists only know a few things about theirs, until one is looked up itself."""

    url: str
    site: str
    inside: str | None = None  # its id, when the address leads to a post with several videos
    title: str | None = None
    author: str = ""
    seconds: float | None = None
    tall: bool = False
    picture: Picture = field(default_factory=Picture)
    info: dict | None = None  # what yt-dlp needs to download it
    subtitles: dict[str, dict] = field(default_factory=dict)
    looked_up: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def fresh(self) -> bool:
        return self.info is not None and time.monotonic() - self.looked_up < LOOKUP_LIFETIME

    @property
    def about(self) -> dict:
        """What the history notes about its link."""
        return {"url": self.url, "site": self.site, "title": self.title or "", "author": self.author,
                "seconds": self.seconds, "tall": self.tall, "list": False, "count": 1}


@dataclass
class Item:
    """What a pasted text turned into: one video, or a list of them."""

    id: str
    url: str | None  # None for several pasted links
    site: str
    videos: list[Video]
    choices: list[dict]
    single: bool
    title: str | None = None
    author: str = ""
    picture: Picture = field(default_factory=Picture)
    playlist: str | None = None
    cut_short: bool = False
    looked_up: float = field(default_factory=time.monotonic)

    def about(self, video: Video) -> dict:
        """What the history notes: the link that was pasted, or one of them if there were several."""
        if self.single or not self.url:
            return video.about
        return {"url": self.url, "site": self.site, "title": self.title or "", "author": self.author,
                "seconds": None, "tall": False, "list": True, "count": len(self.videos)}


class Engine:
    def __init__(self, library: Library, runtime: Runtime) -> None:
        self.library = library
        self.runtime = runtime
        self.reader = Reader(runtime)
        self.ydl = self.reader.ydl
        self._items: OrderedDict[str, Item] = OrderedDict()
        self._forgotten = lru_cache(KEPT_ITEMS)(Video)  # the same video every time, so that jobs share a look-up
        self._saving_cover = threading.Lock()

    # --- Looking up links ---

    def look_up(self, text: str) -> dict:
        links = links_in(text)
        if not links:
            raise Problem("bad_link")
        if len(links) > 1:
            item = self._pasted(links)
        else:
            url, playlist = playlist_of(links[0])
            item = self._known(url) or self._read(url)
            item.playlist = playlist
            self.save_cover(self.library.remember(item.about(item.videos[0])), item.picture)
        self._items[item.id] = item
        self._items.move_to_end(item.id)
        while len(self._items) > KEPT_ITEMS:
            self._items.popitem(last=False)
        return self._describe(item)

    def look_up_entry(self, item_id: str, index: int) -> dict:
        """Fill in one of several pasted links."""
        item, video = self.find(item_id, index)
        self.fill(video)
        if not item.url:
            self.save_cover(self.library.remember(video.about), video.picture)
        return self._describe_entry(item, index)

    def find(self, item_id: str, index: int | None) -> tuple[Item, Video]:
        item = self._items.get(item_id)
        if not item:
            raise Problem("expired")
        if item.single:
            return item, item.videos[0]
        if type(index) is not int or not 0 <= index < len(item.videos):
            raise Problem("bad_request", "index")
        return item, item.videos[index]

    def batch(self, item_id: str) -> dict:
        """What the downloads from a list have in common."""
        item = self.find(item_id, 0)[0]
        return {"title": item.title, "link": link_id(item.url) if item.url else None}

    def video(self, item_id: str, index: int | None, source: dict) -> Video:
        """The video a job is about, also when its look-up was in an earlier start of the program."""
        try:
            return self.find(item_id, index)[1]
        except Problem:
            return self._forgotten(source["url"], source["site"], source["inside"])

    def fill(self, video: Video, again: bool = False) -> None:
        """Look up a video that is only known by its address, or whose media addresses are too old or refused."""
        with video.lock:
            if video.fresh and not again:
                return
            found = videos_in(self.reader.read(video.url, thorough=again))
            if video.inside:
                found = [entry for entry in found if entry.get("id") == video.inside]
            if not found:
                raise Problem("no_video")
            if "formats" not in found[0]:  # a playlist among several pasted links
                raise Problem("playlist")
            self._learn(video, found[0])
            self._measure([(video, downloadable(video.info)[:1])])

    def _known(self, url: str) -> Item | None:
        return next((item for item in list(self._items.values())[::-1]
                     if item.url == url and time.monotonic() - item.looked_up < LOOKUP_LIFETIME), None)

    def _read(self, url: str) -> Item:
        info = self.reader.read(url)
        found = videos_in(info)
        if not found:
            raise Problem("empty_list" if info.get("_type") == "playlist" else "no_video")
        site = site_of(info)
        if len(found) == 1 and "formats" in found[0]:
            video = Video(url, site)
            self._learn(video, found[0])
            return Item(
                uuid.uuid4().hex, url, site, [video], self._choices(video), single=True,
                title=video.title, author=video.author, picture=video.picture,
            )
        videos = [self._listed(url, site, entry) for entry in found[:LONGEST_LIST]]
        self._measure([(video, downloadable(video.info)[:1]) for video in videos if video.info])
        if len({video.title for video in videos}) == 1:  # the videos of a post are all called the same
            for number, video in enumerate(videos, 1):
                video.title = f"{video.title} {number}"
        silent = all("formats" in entry and not has_sound(entry) for entry in found)
        addresses = pictures_of(info)
        return Item(
            uuid.uuid4().hex, url, site, videos, list_choices(silent), single=False,
            title=info.get("title"), author=author_of(info),
            picture=Picture(addresses) if addresses else videos[0].picture,
            cut_short=len(entries_in(info)) > LONGEST_LIST,
        )

    def _pasted(self, links: list[str]) -> Item:
        videos = []
        for link in links[:MOST_LINKS]:
            url, _ = playlist_of(link)
            known = self._known(url)
            videos.append(known.videos[0] if known and known.single
                          else Video(url, site_of_link(url), picture=Picture(cover_of_link(url))))
        sites = {video.site for video in videos}
        return Item(
            uuid.uuid4().hex, None, sites.pop() if len(sites) == 1 else "", videos, list_choices(), single=False,
            picture=next((video.picture for video in videos if video.picture.addresses), Picture()),
            cut_short=len(links) > MOST_LINKS,
        )

    def _listed(self, url: str, site: str, entry: dict) -> Video:
        """A video in a playlist, or in a post, where everything about it is known at once."""
        if "formats" in entry:
            video = Video(url, site, inside=entry["id"])
            self._learn(video, entry)
            return video
        return Video(
            address(entry.get("url") or entry.get("webpage_url") or ""), site,
            title=entry.get("title") or entry.get("id"), author=author_of(entry),
            seconds=entry.get("duration"), picture=Picture(pictures_of(entry)),
        )

    def _learn(self, video: Video, info: dict) -> None:
        if is_live(info):
            raise Problem("live")
        video.subtitles = subtitles_in(info)
        video.info = {key: value for key, value in info.items() if key not in ("subtitles", "automatic_captions")}
        video.looked_up = time.monotonic()
        video.title = video.title or info.get("title") or info.get("id") or "Video"
        video.author = author_of(info)
        video.seconds = info.get("duration") or video.seconds
        video.picture = Picture(pictures_of(info))
        video.tall = any(stream["height"] > stream["width"] for stream in sized_streams(info))

    # --- What can be saved ---

    def _choices(self, video: Video) -> list[dict]:
        picks: dict[tuple[str, str], list[dict]] = {}
        sizes = qualities(video.info)
        with self.ydl(format=SIZED_VIDEO) as ydl:
            for quality in sizes:
                picks["video", str(quality.name)] = pick(ydl, video.info, video_order(quality))
        if not sizes:  # some posts don't say what size they are
            with self.ydl(format=ANY_VIDEO) as ydl:
                picks["video", "best"] = pick(ydl, video.info, [])
        if has_sound(video.info):
            _, wanted, order = MUSIC["m4a"]
            with self.ydl(format=wanted) as ydl:
                picks["music", "m4a"] = pick(ydl, video.info, order)
        self._measure([(video, [stream for streams in picks.values() for stream in streams])])

        fps = {str(quality.name): quality.fps for quality in sizes}
        choices = [
            {"kind": "video", "choice": choice, "label": f"{choice}p" if choice.isdigit() else "best",
             "fps": fps.get(choice), "size": size_of(streams)}
            for (kind, choice), streams in picks.items() if kind == "video"
        ]
        if ("music", "m4a") in picks:
            mp3 = int(video.seconds * MP3_BYTES_PER_SECOND) if video.seconds else None
            choices += [
                {"kind": "music", "choice": "mp3", "label": "MP3", "size": mp3, "about": True},
                {"kind": "music", "choice": "m4a", "label": "M4A", "size": size_of(picks["music", "m4a"])},
            ]
        if video.picture.addresses:
            choices.append({"kind": "picture", "choice": "jpg", "label": "JPG"})
        return choices + [
            {"kind": "subtitles", "choice": language, "label": found["label"], "auto": found["auto"]}
            for language, found in video.subtitles.items()
        ]

    def _measure(self, wanted: list[tuple[Video, list[dict]]]) -> None:
        """Instagram doesn't say how big or how long its files are, but the files themselves do."""
        unknown = {
            id(stream): (video, stream) for video, streams in wanted for stream in streams
            if not stream.get("filesize") and is_plain(stream)
        }
        if not unknown:
            return
        with self.ydl() as ydl, ThreadPoolExecutor(8) as pool:
            measured = list(pool.map(lambda pair: clip.measure(ydl, pair[1]), unknown.values()))
        for (video, stream), (size, seconds) in zip(unknown.values(), measured):
            stream["filesize"] = size
            if seconds and not video.seconds:
                video.seconds = round(seconds, 2)

    # --- Covers ---

    def cover(self, item_id: str, index: int | None) -> tuple[bytes, str] | None:
        """Fetched here because Instagram doesn't let other pages show its pictures."""
        if index is not None:
            return self.fetch(self.find(item_id, index)[1].picture)
        return self.fetch(self._items[item_id].picture) if item_id in self._items else None

    def fetch(self, picture: Picture) -> tuple[bytes, str] | None:
        """The picture itself and its kind, such as image/jpeg."""
        with picture.lock:
            failures = 0
            for address in () if picture.data else picture.addresses:
                try:
                    with self.ydl() as ydl, ydl.urlopen(address) as reply:
                        kind = reply.headers.get("Content-Type", "")
                        if kind.startswith("image/"):
                            picture.data = (reply.read(8_000_000), kind)
                            break
                except Exception as error:  # some of the addresses are guesses, so the next one may do
                    failures += problem_from(error).code == "offline"
                    if failures == COVER_FAILURES:
                        break
            return picture.data

    def save_cover(self, link: str, picture: Picture) -> None:
        """Make the little picture for the history, in the background."""
        file = self.library.cover(link)
        if picture.addresses and not file.exists():
            threading.Thread(target=self._save_cover, args=(picture, file), name="cover", daemon=True).start()

    def _save_cover(self, picture: Picture, file: Path) -> None:
        found = self.fetch(picture)
        with self._saving_cover:
            if not found or file.exists():
                return
            try:
                media.save_small_cover(self.runtime.ffmpeg, found[0], file)
            except Problem:  # a kind of picture that ffmpeg can't read
                return
        self.library.cover_saved()

    # --- Telling the page ---

    def _describe(self, item: Item) -> dict:
        common = {
            "id": item.id, "url": item.url, "site": item.site, "title": item.title, "author": item.author,
            "cover": bool(item.picture.addresses), "choices": item.choices,
            "link": link_id(item.url) if item.url else None,
        }
        if item.single:
            video = item.videos[0]
            silent = not has_sound(video.info)
            return {"kind": "single", "seconds": video.seconds, "tall": video.tall, "playlist": item.playlist,
                    "silent": silent} | common
        entries = [self._describe_entry(item, index) for index in range(len(item.videos))]
        return {"kind": "list", "cut_short": item.cut_short, "videos": entries} | common

    @staticmethod
    def _describe_entry(item: Item, index: int) -> dict:
        video = item.videos[index]
        return {
            "index": index, "url": video.url, "title": video.title, "author": video.author, "seconds": video.seconds,
            "cover": bool(video.picture.addresses), "known": video.title is not None,
        }


# --- Reading what yt-dlp found -------------------------------------------------


@dataclass(frozen=True)
class Quality:
    name: int  # 1080 for 1080p
    edge: int  # the real short edge in pixels
    fps: int | None


def entries_in(info: dict) -> list[dict]:
    """What is behind an address: usually one video, several for a playlist or a post."""
    if "entries" not in info:
        return [info]
    if info["entries"] and all("entries" in entry for entry in info["entries"]):  # a channel: videos, shorts, streams
        return entries_in(info["entries"][0])
    return info["entries"]


def videos_in(info: dict) -> list[dict]:
    """The videos among them that can still be watched."""
    return [entry for entry in entries_in(info) if entry.get("title") not in ("[Private video]", "[Deleted video]")]


def author_of(info: dict) -> str:
    return (info.get("channel") or info.get("uploader") or "").removesuffix(" - Topic")


def pictures_of(info: dict) -> list[str]:
    """Addresses of the cover, best first. Those in `thumbnails` are partly guesses, `thumbnail` exists."""
    listed = [picture.get("url") for picture in reversed(info.get("thumbnails") or [])]
    return list(dict.fromkeys(filter(None, [info.get("thumbnail"), *listed])))


def subtitles_in(info: dict) -> dict[str, dict]:
    """The subtitles people wrote, and those YouTube heard if there are none in the video's own language."""
    own = (info.get("language") or "").split("-")[0]
    found = {
        language: {"label": label_of(language, files), "auto": False, "files": files}
        for language, files in (info.get("subtitles") or {}).items() if language != "live_chat"
    }
    for language, files in (info.get("automatic_captions") or {}).items():
        heard = language.removesuffix("-orig")
        if not any(written.split("-")[0] == heard.split("-")[0] for written in found):
            found[language] = {"label": label_of(language, files), "auto": True, "files": files}
            own = own or heard.split("-")[0]

    def place(language: str) -> tuple:
        code = language.split("-")[0]
        first = FIRST_LANGUAGES.index(code) if code in FIRST_LANGUAGES else len(FIRST_LANGUAGES)
        return code != own, first, found[language]["label"]

    return {language: found[language] for language in sorted(found, key=place)}


def label_of(language: str, files: list[dict]) -> str:
    name = next((file["name"] for file in files if file.get("name")), language)
    return name.removesuffix(" (Original)")


def sized_streams(info: dict) -> list[dict]:
    return [
        stream for stream in info["formats"]
        if stream.get("width") and stream.get("height") and stream.get("vcodec") != "none"
    ]


def downloadable(info: dict) -> list[dict]:
    """The plain files of a video, smallest first."""
    return sorted(filter(is_plain, info["formats"]), key=lambda stream: stream.get("tbr") or 0)


def has_sound(info: dict) -> bool:
    return any(stream.get("acodec") != "none" for stream in info["formats"])


def qualities(info: dict) -> list[Quality]:
    """Which sizes a video has, best first."""
    streams = sized_streams(info)
    names = {}  # YouTube names the sizes of most of its streams
    for stream in streams:
        named = re.match(r"(\d{3,4})p", stream.get("format_note") or "")
        if named:
            names[stream["width"], stream["height"]] = int(named[1])
    alike: dict[int, list[dict]] = {}
    for stream in streams:
        size = stream["width"], stream["height"]
        alike.setdefault(names.get(size) or quality_name(*size), []).append(stream)

    found = []
    for name in sorted(alike, reverse=True):
        # Two sizes can have the same name, and then only one of them may be there as H.264.
        usual = [stream for stream in alike[name] if (stream.get("vcodec") or "").startswith("avc1")]
        best = usual if usual and name <= 1080 else alike[name]
        edge = max(min(stream["width"], stream["height"]) for stream in best)
        found.append(Quality(name, edge, max(round(stream.get("fps") or 0) for stream in best) or None))
    return [quality for quality in found if quality.name >= 360] or found


def quality_name(width: int, height: int) -> int:
    """Name a size the way sites do: 1920x804 is 1080p because it fills a 1080p screen."""
    lines = max(min(width, height), max(width, height) * 9 / 16)
    for name in (144, 240, 360, 480, 720, 1080, 1440, 2160, 4320):
        if abs(lines - name) <= name * 0.02:
            return name
    return round(lines)


def video_order(quality: Quality) -> list[str]:
    """Best picture up to this size.

    Up to 1080p that means H.264, which plays everywhere. YouTube has no H.264 above
    that, so larger sizes take AV1, which is about half the size of the alternative.
    Streams without sound come first, because only those can be fetched in part.
    """
    codec = "vcodec:h264" if quality.name <= 1080 else "vcodec"
    return [f"res:{quality.edge}", "fps", "hdr:sdr", codec, "+hasaud", "lang", "channels:2", "acodec:aac", "proto"]


def pick(ydl: yt_dlp.YoutubeDL, info: dict, order: list[str]) -> list[dict]:
    """Ask yt-dlp which streams it would take: picture and sound, or one file with both."""
    ydl.params["format_sort"] = order
    picked = ydl.process_ie_result(copy.deepcopy(info), download=False)
    taken = [stream["format_id"] for stream in picked.get("requested_formats") or [picked]]
    return [next(stream for stream in info["formats"] if stream["format_id"] == name) for name in taken]


def size_of(streams: list[dict]) -> int | None:
    sizes = [stream.get("filesize") or stream.get("filesize_approx") for stream in streams]
    return int(sum(sizes)) if all(sizes) else None


def list_choices(silent: bool = False) -> list[dict]:
    """For lists the sizes are limits: what each video really has is found out when its turn comes."""
    return [
        {"kind": kind, "choice": choice, "label": label, "size": None}
        for kind, choice, label in LIST_CHOICES if kind == "video" or not silent
    ]
