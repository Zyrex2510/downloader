"""Asks yt-dlp what is behind an address, and YouTube in the quickest way that works."""

from __future__ import annotations

import http.cookiejar
import re
import time
from collections import defaultdict
from collections.abc import Iterable
from typing import TYPE_CHECKING

import clip
from problems import Problem, problem_from, write_down
from runtime import Runtime

if TYPE_CHECKING:
    import yt_dlp  # only imported for real once runtime.py has chosen the version

LONGEST_LIST = 300
VIDEO = re.compile(r"https://www\.youtube\.com/watch\?v=[\w-]{11}")
ONE_FILE = ("format_id", "url", "ext", "protocol", "width", "height", "fps", "tbr", "vcodec", "acodec", "filesize", "http_headers")

FILES = {"extractor_args": {"youtube": {"skip": ["hls", "dash"]}}}  # and no lists of little pieces
WAYS = {
    # Without JavaScript, yt-dlp asks YouTube for addresses that are ready to use. They lead to the same files,
    # but YouTube refuses some visitors all except the first minute, and then only the thorough way is used.
    "quick": FILES | {"js_runtimes": {}},
    "thorough": FILES,
    "complete": {},
}
FINAL = ("offline", "private", "country", "live")  # with these, another way would find nothing else


class _Quiet:
    """Keeps yt-dlp from printing; errors arrive as exceptions instead."""

    def debug(self, message: str) -> None:
        pass

    info = warning = error = debug


class Reader:
    def __init__(self, runtime: Runtime) -> None:
        self._runtime = runtime
        self._cookies: list[http.cookiejar.Cookie] = []
        self._spare: dict[str, list[yt_dlp.YoutubeDL]] = defaultdict(list)  # for each way, those not in use right now
        self._quick = True  # until YouTube refuses what was found that way

    def read(self, url: str, thorough: bool = False) -> dict:
        """What is behind an address. `thorough` is for when the files that were found before are refused."""
        if not VIDEO.fullmatch(url):
            return self._read_others(url)
        if not thorough and (info := self._read_quickly(url)):
            return info
        try:
            return self._ask(url, "thorough")
        except Problem as problem:
            if problem.code not in ("no_video", "refused"):
                raise
        return self._ask(url, "complete")

    def _read_quickly(self, url: str) -> dict | None:
        """None if it takes more than that."""
        if not self._quick:
            return None
        try:
            info = self._ask(url, "quick")
        except Problem as problem:
            if problem.code in FINAL:
                raise
            return None
        files = [stream for stream in info.get("formats", []) if is_plain(stream) and stream.get("filesize")]
        pictures = [stream for stream in files if stream.get("acodec") == "none"]
        if not pictures or not any(stream.get("vcodec") == "none" for stream in files):
            return None
        if not self._gives_away(max(pictures, key=lambda stream: stream["filesize"])):
            self._quick = False
            return None
        return info

    def _gives_away(self, stream: dict) -> bool:
        """Whether YouTube lets us have the end of a file too, and not only the first minute."""
        last = stream["filesize"] - 1
        try:
            with self.ydl(socket_timeout=3) as ydl, clip.open_range(ydl, stream, last, last):
                return True
        except Exception as error:  # without an answer the download will show it
            return problem_from(error).code != "refused"

    def _read_others(self, url: str) -> dict:
        for tries_left in (2, 1, 0):
            try:
                return self._ask(url)
            except Problem as problem:
                if problem.code != "login":
                    raise
                if self._cookies:  # only now, so that the account is touched as little as possible
                    return self._ask(url, cookies=self._cookies)
                # Instagram sometimes sends nothing for a public post, then works a moment later.
                if not tries_left or "empty media response" not in problem.detail:
                    raise
            time.sleep(1)
        raise AssertionError("unreachable")

    def _ask(self, url: str, way: str = "complete", cookies: Iterable[http.cookiejar.Cookie] = ()) -> dict:
        self._runtime.wait()
        try:
            reader = self._spare[way].pop()  # it still has its connections and what YouTube told it about itself
        except IndexError:
            reader = self.ydl(extract_flat="in_playlist", playlist_items=f"1-{LONGEST_LIST + 1}", **WAYS[way])
        try:
            for cookie in cookies:
                reader.cookiejar.set_cookie(cookie)
            found = reader.extract_info(url, download=False, process=False)
            if is_live(found):
                raise Problem("live")  # the next step would only complain that there are no files
            info = reusable(reader, reader.process_ie_result(found, download=False))
        except Exception as error:
            problem = problem_from(error)
            if problem.code == "login" and "instagram.com/" not in url:  # signing in works only there
                problem = Problem("members", problem.detail)
            elif problem.code == "login" and cookies:
                problem = Problem("hidden", problem.detail)
            if problem.code == "unknown":
                write_down()
            raise problem from error
        if not cookies:
            self._spare[way].append(reader)
        return info

    def ydl(self, **options: object) -> yt_dlp.YoutubeDL:
        import player

        return player.Downloader({
            "logger": _Quiet(),
            "quiet": True,
            "noprogress": True,
            "noplaylist": True,
            "color": {"stdout": "never", "stderr": "never"},
            "js_runtimes": {"node": {"path": str(self._runtime.node)}},  # YouTube needs one
            "ffmpeg_location": str(self._runtime.ffmpeg),
            "cachedir": str(self._runtime.cache),
            "compat_opts": {"no-certifi"},  # web.py makes this trust both lists of certificates
            "socket_timeout": 10,
            "retries": 5,
            "fragment_retries": 10,
            "concurrent_fragment_downloads": 8,
            "windowsfilenames": True,
            "updatetime": False,
        } | options)

    # --- Signing in ---

    def sign_in(self, cookies: list[dict]) -> None:
        """Remember an account's cookies until the program ends. An empty list signs out."""
        try:
            self._cookies = [
                http.cookiejar.Cookie(
                    version=0, name=str(cookie["name"]), value=str(cookie["value"]), port=None, port_specified=False,
                    domain=cookie["domain"], domain_specified=True, domain_initial_dot=cookie["domain"].startswith("."),
                    path=str(cookie.get("path") or "/"), path_specified=True, secure=bool(cookie.get("secure")),
                    expires=None, discard=True, comment=None, comment_url=None, rest={},
                )
                for cookie in cookies if re.fullmatch(r"\.?([\w-]+\.)*instagram\.com", cookie["domain"])
            ]
        except (KeyError, TypeError) as error:
            raise Problem("bad_request", "cookies") from error

    @property
    def signed_in(self) -> dict:
        return {"instagram": any(cookie.name == "sessionid" and cookie.value for cookie in self._cookies)}


def reusable(ydl: yt_dlp.YoutubeDL, info: dict) -> dict:
    """Strip a look-up down to what is shown and what a later download needs."""
    clean = ydl.sanitize_info(info, remove_private_keys=True)
    for bulky in ("comments", "heatmap", "chapters"):
        clean.pop(bulky, None)
    if "formats" in clean:
        clean["formats"] = [stream for stream in clean["formats"] if stream.get("ext") != "mhtml"]
        spoken = clean.get("automatic_captions") or {}
        clean["automatic_captions"] = {key: files for key, files in spoken.items() if key.endswith("-orig")}
    elif clean.get("_type", "video") == "video":  # some sites have just one file, and then no list of them
        clean["formats"] = [{key: value for key, value in clean.items() if key in ONE_FILE}]
    if "entries" in info:  # the first line drops these
        clean["entries"] = [reusable(ydl, entry) for entry in info["entries"] or [] if entry]
    return clean


def is_live(info: dict) -> bool:
    return info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming")


def is_plain(stream: dict) -> bool:
    """Whether a stream is one file, and not a row of small ones."""
    return stream.get("protocol") in ("http", "https")
