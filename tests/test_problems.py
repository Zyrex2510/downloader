import errno

from problems import Problem, problem_from

from . import TestCase

MESSAGES = {  # what sites, yt-dlp, Windows and ffmpeg really say
    "ERROR: [youtube] xxxxxxxxxxx: Video unavailable": "unavailable",
    "ERROR: [youtube] abc: Private video. Sign in if you've been granted access to this video": "private",
    "ERROR: [youtube] abc: Join this channel to get access to members-only content like this video": "private",
    "ERROR: [youtube] abc: Sign in to confirm your age. This video may be inappropriate for some users.": "age",
    "ERROR: [youtube] abc: Sign in to confirm you’re not a bot. Use --cookies-from-browser or --cookies": "rate_limited",
    "ERROR: [youtube] abc: The uploader has not made this video available in your country": "country",
    "ERROR: [youtube] abc: This live event will begin in 3 hours.": "live",
    "ERROR: [youtube] abc: Premieres in 2 days": "live",
    "ERROR: [youtube] abc: This video has been removed by the uploader": "unavailable",
    "ERROR: [Instagram] abc: Instagram sent an empty media response. Check if this post is accessible": "login",
    "ERROR: [Instagram] abc: This content is only available for registered users who follow this account": "login",
    "ERROR: [Instagram] abc: There is no video in this post": "no_video",
    "ERROR: Unsupported URL: https://example.com/private": "unsupported",
    "ERROR: [youtube:truncated_id] abc: Incomplete YouTube ID abc. URL https://www.youtube.com/watch?v=abc looks truncated.":
        "unsupported",
    "ERROR: [generic] Unable to download webpage: HTTP Error 404: Not Found": "unavailable",
    "ERROR: unable to download video data: HTTP Error 403: Forbidden": "refused",
    "ERROR: [youtube] abc: Unable to download API page: HTTP Error 429: Too Many Requests": "rate_limited",
    "ERROR: Unable to download webpage: [Errno 11001] getaddrinfo failed": "offline",
    "ERROR: Unable to download webpage: The read operation timed out": "offline",
    "ERROR: [download] Got error: 1048576 bytes read, 2097152 more expected": "offline",
    "ERROR: Unable to download video: HTTP Error 503: Service Unavailable": "offline",
    "something nobody has seen before": "unknown",
}


class Problems(TestCase):
    def test_messages(self):
        for message, code in MESSAGES.items():
            self.assertEqual(problem_from(Exception(message)).code, code, message)

    def test_detail_is_readable(self):
        found = problem_from(Exception("\x1b[0;31mERROR:\x1b[0m [youtube] abc: Video unavailable; please report this issue"))
        self.assertEqual(found.detail, "Video unavailable")
        self.assertLessEqual(len(problem_from(Exception("x" * 5000)).detail), 300)

    def test_errors_of_windows(self):
        self.assertEqual(problem_from(OSError(errno.ENOSPC, "No space left on device")).code, "disk_full")
        self.assertEqual(problem_from(ConnectionResetError(10054, "An existing connection was forcibly closed")).code, "offline")

    def test_own_problems_stay_what_they_are(self):
        problem = Problem("bad_part")
        self.assertIs(problem_from(problem), problem)
