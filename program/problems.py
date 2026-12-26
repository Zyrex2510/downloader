"""What can go wrong, as short codes. The interface has the words for them."""

from __future__ import annotations

import errno
import re
import sys
import time
import traceback

CODES = [  # the first match wins, so exact descriptions come before vague ones
    ("unsupported", r"unsupported url|not a valid url|no suitable extractor|looks truncated"),
    ("disk_full", r"no space left|not enough space"),
    ("country", r"in your (country|location)|geo.?restrict"),
    ("rate_limited", r"not a bot|\b429\b|too many requests|been rate.?limited"),
    ("age", r"confirm your age|age.restricted|inappropriate for some users"),
    ("private", r"private|members.only|join this channel"),
    # Instagram answers "empty media response" for everything that visitors may not see.
    ("login", r"empty media response|log ?in|sign(ed)?.in|cookies|registered users|not granting access|rate.?limit reached"),
    ("live", r"live event|premieres|not currently live"),
    ("no_video", r"no video in this post|no video formats"),
    ("offline", r"http error 5\d\d"),
    ("refused", r"\b40[013]\b|forbidden|requested format is not available|only images are available"),
    ("unavailable", r"unavailable|unviewable|not available|removed|terminated|not found|does not exist|\b410\b"),
    ("offline", r"timed? ?out|getaddrinfo|resolve|connection|network|unreachable|remote end closed|\bssl\b"
                r"|bytes read|data blocks|bytes, expected"),
    ("ffmpeg", r"ffmpeg|ffprobe"),
]


class Problem(Exception):
    """Something the person can be told about: a code, plus technical detail for those who want it."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def write_down() -> None:
    """Note the error that is being handled in error.log. The people using the program never see it."""
    print(time.strftime("%Y-%m-%d %H:%M:%S program:"), traceback.format_exc(), file=sys.stderr)


def problem_from(error: Exception) -> Problem:
    """Find the code for an error of yt-dlp, the network or the disk."""
    if isinstance(error, Problem):
        return error
    text = re.sub(r"\x1b\[[\d;]*m", "", str(error)) or type(error).__name__
    detail = re.sub(r"^(ERROR:\s*)?(\[[^\]]+\]\s*)?([\w-]+:\s)?", "", text).split("; please report")[0].strip()[:300]
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return Problem("disk_full", detail)
    described = re.sub(r"https?://\S+", "", text)  # an address may contain any of the words above
    for code, pattern in CODES:
        if re.search(pattern, described, re.IGNORECASE):
            return Problem(code, detail)
    return Problem("unknown", detail)
