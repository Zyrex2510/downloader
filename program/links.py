"""Finds links in pasted text, and gives every video one address."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

LINK = re.compile(
    r"""(?:https?://                                     # a full link, or one of ours without the beginning
        |(?<![\w./@-])(?=(?:(?:www|m|music)\.)?(?:youtube\.com|youtu\.be|instagram\.com)/))
        (?:(?!(?<![=/])https?://)[^\s<>"'])+             # two links pasted without a space are still two""",
    re.IGNORECASE | re.VERBOSE,
)
SITES = {"Youtube": "YouTube", "YoutubeTab": "YouTube", "Instagram": "Instagram"}


def links_in(text: str) -> list[str]:
    """The addresses in whatever was pasted: one link, a column of them, or the text of a shared post."""
    found = LINK.findall(text)
    if not found and re.fullmatch(r"[\w-]+(\.[\w-]+)+/\S+", text.strip()):
        found = [text.strip()]
    links = (link.rstrip(".,;:!)]}»”’") for link in found)
    return list(dict.fromkeys(address(link if "://" in link else f"https://{link}") for link in links))


def address(link: str) -> str:
    """The same video always gets the same address, whichever way its link was shared."""
    parts = urlsplit(link)
    host = re.sub(r"^(www|m)\.", "", (parts.hostname or "").lower())
    path = parts.path.rstrip("/")
    query = parse_qs(parts.query)
    if host in ("youtube.com", "youtu.be", "music.youtube.com"):
        inside = re.fullmatch(r"/([\w-]{11})" if host == "youtu.be" else r"/(?:shorts|live|embed|v)/([\w-]{11})", path)
        video = inside[1] if inside else query.get("v", [""])[0] if path == "/watch" else ""
        playlist = query.get("list", [""])[0]
        if video:
            # Lists that YouTube makes up for one person can't be opened by anybody else.
            shared = playlist and not re.match(r"RD|WL|LL|LM", playlist)
            return f"https://www.youtube.com/watch?v={video}" + (f"&list={playlist}" if shared else "")
        if playlist:
            return f"https://www.youtube.com/playlist?list={playlist}"
    if host == "instagram.com":
        post = re.fullmatch(r"(?:/(?!share/)[\w.]+)?/(p|tv|reels?)/([\w-]+)", path)
        if post:
            return f"https://www.instagram.com/{post[1].removesuffix('s')}/{post[2]}/"
    return link


def playlist_of(link: str) -> tuple[str, str | None]:
    """Split the address of a video that was opened from a playlist into the two."""
    video, _, playlist = link.partition("&list=")
    if playlist and video.startswith("https://www.youtube.com/watch?v="):
        return video, f"https://www.youtube.com/playlist?list={playlist}"
    return link, None


def cover_of_link(link: str) -> list[str]:
    """YouTube's covers can be found from the address alone."""
    video = re.fullmatch(r"https://www\.youtube\.com/watch\?v=([\w-]{11})", link)
    return [f"https://i.ytimg.com/vi/{video[1]}/hqdefault.jpg"] if video else []


def site_of(info: dict) -> str:
    key = info.get("extractor_key") or info.get("ie_key") or "Generic"
    return SITES.get(key) or (info.get("webpage_url_domain") or "" if key == "Generic" else key)


def site_of_link(link: str) -> str:
    host = re.sub(r"^www\.", "", urlsplit(link).hostname or "")
    return {"youtube.com": "YouTube", "instagram.com": "Instagram"}.get(host, host)
