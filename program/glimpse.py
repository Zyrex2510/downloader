"""Title and cover of a link within a moment, for the time until it is really looked up."""

from __future__ import annotations

import json
import re
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from urllib.parse import quote

import web
from library import Library
from links import links_in, playlist_of

PATIENCE = 4  # seconds; later than that it is of no use
KEPT_COVERS = 20
ABOUT = "https://www.youtube.com/oembed?format=json&url="
COVER = "https://i.ytimg.com/vi/{}/mqdefault.jpg"  # the largest one that every video has without bars
VIDEO_OR_PLAYLIST = re.compile(r"https://www\.youtube\.com/(?:watch\?v=([\w-]{11})|playlist\?list=.+)")


class Glimpses:
    def __init__(self, library: Library) -> None:
        self._library = library
        self._pool = ThreadPoolExecutor(6, thread_name_prefix="glimpse")
        self._covers: OrderedDict[str, Future] = OrderedDict()  # by the id of the video; some still on their way

    def look(self, text: str) -> dict:
        """What can be told at once about whatever was pasted. Often that is nothing."""
        links = links_in(text)
        if len(links) != 1:
            return {}
        url, _ = playlist_of(links[0])
        known = self._library.find(url)
        if known:
            return {name: known[name] for name in ("title", "author", "tall")} | {"cover": f"link={known['id']}"}
        youtube = VIDEO_OR_PLAYLIST.fullmatch(url)
        if not youtube:
            return {}
        if youtube[1]:
            self._fetch_cover(youtube[1])  # at the same time as the title
        try:
            about = json.loads(self._pool.submit(web.get, ABOUT + quote(url, safe=""), PATIENCE).result(PATIENCE))
            video = youtube[1] or re.search(r"/vi/([\w-]{11})/", about["thumbnail_url"])[1]
            if not youtube[1]:
                self._fetch_cover(video)
            return {
                "title": about["title"], "author": about["author_name"].removesuffix(" - Topic"),
                "tall": about["height"] > about["width"], "cover": f"glimpse={video}",
            }
        except Exception:  # whatever is wrong with the link, the look-up will tell
            return {}

    def cover(self, video: str) -> tuple[bytes, str] | None:
        """The picture that belongs to a glimpse, and its kind."""
        fetching = self._covers.get(video)
        try:
            return (fetching.result(PATIENCE), "image/jpeg") if fetching else None
        except Exception:
            return None

    def _fetch_cover(self, video: str) -> None:
        self._covers[video] = self._pool.submit(web.get, COVER.format(video), PATIENCE)
        while len(self._covers) > KEPT_COVERS:
            self._covers.popitem(last=False)
