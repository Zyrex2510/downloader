"""Tries out a new version of yt-dlp in a process of its own: does everything still work that this program uses?

Started by runtime.py with the folders to look in: the new version, the other packages, and the program.
"""

import sys

sys.path[:0] = sys.argv[1:]

import engine  # noqa: E402
import player  # noqa: E402
import reader  # noqa: E402

ADDRESS = "https://example.com/film"
STREAM = {"url": ADDRESS, "ext": "mp4", "protocol": "https", "filesize": 1000}
FILM = {
    "id": "film", "title": "Film", "extractor": "Example", "extractor_key": "Example", "webpage_url": ADDRESS,
    "formats": [
        STREAM | {"format_id": "sound", "vcodec": "none", "acodec": "mp4a.40.2"},
        STREAM | {"format_id": "small", "vcodec": "avc1.4d401e", "acodec": "none", "width": 640, "height": 360},
        STREAM | {"format_id": "large", "vcodec": "avc1.640028", "acodec": "none", "width": 1920, "height": 1080},
    ],
}

if __name__ == "__main__":
    with player.Downloader({"quiet": True, "cachedir": False, "format": engine.SIZED_VIDEO}) as ydl:
        ydl.get_info_extractor("Youtube")
        info = reader.reusable(ydl, ydl.process_ie_result(FILM, download=False))
        for quality, wanted in zip(engine.qualities(info), ("large", "small"), strict=True):
            taken = [stream["format_id"] for stream in engine.pick(ydl, info, engine.video_order(quality))]
            if taken != [wanted, "sound"]:
                sys.exit(f"For {quality.name}p it takes {taken}.")
