import struct
from unittest import mock

import clip
from problems import Problem

from . import TestCase, needs_ffmpeg
from .pretend import SECONDS, Media, Site


def box(kind: bytes, content: bytes) -> bytes:
    return struct.pack(">I4s", len(content) + 8, kind) + content


def index(version: int, pieces: list[tuple[int, int]], first: int = 0, gap: int = 0, scale: int = 1000) -> bytes:
    """A `sidx` box; every piece has a size and a length."""
    start = struct.pack(">B3xII", version, 1, scale) + struct.pack(">QQ" if version else ">II", first, gap)
    return box(b"sidx", start + struct.pack(">HH", 0, len(pieces)) + b"".join(struct.pack(">III", *piece, 0) for piece in pieces))


class Reading(TestCase):
    def read(self, data: bytes) -> list:
        _, start, end = next(clip.boxes(data))
        return clip.read_index(data, start, end)

    def test_index(self):
        for version in (0, 1):
            data = index(version, [(100, 2000), (50, 500)], first=1000, gap=7)
            after = len(data) + 7
            self.assertEqual(self.read(data), [(1.0, 3.0, after, after + 99), (3.0, 3.5, after + 100, after + 149)])

    def test_an_index_of_indexes_is_no_help(self):
        self.assertEqual(self.read(index(0, [(100 | 1 << 31, 2000)])), [])

    def test_boxes(self):
        data = box(b"ftyp", b"isomiso2") + box(b"free", b"12345678") + struct.pack(">I4sQ", 1, b"mdat", 20) + b"last"
        self.assertEqual([(kind, end - start) for kind, start, end in clip.boxes(data)],
                         [(b"ftyp", 8), (b"free", 8), (b"mdat", 4)])
        for nonsense in (b"", b"\0" * 64, b"<html><body>Not a video</body></html>", b"\0\0\0\3mdat" + b"x" * 20):
            self.assertIsNone(clip.seconds_in(nonsense))

    def test_length_of_a_file(self):
        moov = box(b"moov", box(b"mvhd", struct.pack(">B3xIIII", 0, 0, 0, 600, 7500)))
        self.assertEqual(clip.seconds_in(moov), 12.5)
        unknown = box(b"moov", box(b"mvhd", struct.pack(">B3xIIII", 0, 0, 0, 600, 0)))
        self.assertEqual(clip.seconds_in(unknown + index(0, [(5, 3000), (5, 1500)])), 4.5)


class Part(TestCase):
    def test_sensible_parts(self):
        for part in ([0, 5], [1.5, 2], [0, 60.4], [59, 60]):
            clip.check(part, 60)
        clip.check([100, 200], None)

    def test_the_others(self):
        for part in ([], [1], [1, 2, 3], [5, 5], [6, 5], [-1, 5], [70, 80], [10, 90], ["1", "2"], [None, 5], [True, 5],
                     [float("nan"), 5]):
            with self.assertRaises(Problem) as caught:
                clip.check(part, 60)
            self.assertEqual(caught.exception.code, "bad_part", part)


@needs_ffmpeg
class Fetching(TestCase):
    def setUp(self):
        super().setUp()
        import yt_dlp

        self.site = Site()
        self.addCleanup(self.site.close)
        self.ydl = yt_dlp.YoutubeDL({"quiet": True})
        self.addCleanup(self.ydl.close)
        self.stream = self.site.stream("360.mp4")

    def test_only_the_pieces_that_are_needed(self):
        pieces = clip.pieces_for(self.ydl, self.stream, [5, 7])
        self.assertLess(pieces.size, self.stream["filesize"] * 0.6)
        seen, file = [], self.folder / "part.mp4"
        clip.fetch(self.ydl, self.stream, pieces, file, seen.append)
        self.assertEqual((file.stat().st_size, seen[-1]), (pieces.size, pieces.size))
        data = file.read_bytes()
        self.assertEqual([kind for kind, *_ in clip.boxes(data)][:3], [b"ftyp", b"moov", b"moof"])

    def test_goes_on_where_it_stopped(self):
        pieces = clip.pieces_for(self.ydl, self.stream, [5, 7])
        whole, file = self.folder / "whole.mp4", self.folder / "part.mp4"
        clip.fetch(self.ydl, self.stream, pieces, whole, lambda got: None)
        for already in (0, 10, len(pieces.header), len(pieces.header) + 5000, pieces.size):
            file.write_bytes(whole.read_bytes()[:already])
            self.site.sent.clear()
            with mock.patch("clip.STRETCH", 7000):
                clip.fetch(self.ydl, self.stream, pieces, file, lambda got: None)
            self.assertEqual(file.read_bytes(), whole.read_bytes())
            missing = pieces.size - max(already, len(pieces.header))
            self.assertEqual(self.site.sent.get("360.mp4", 0), missing)

    def test_a_long_index(self):
        whole = clip.pieces_for(self.ydl, self.stream, [5, 7])
        data = (Media.folder() / "360.mp4").read_bytes()
        start = next(start for kind, start, _ in clip.boxes(data) if kind == b"sidx")
        with mock.patch("clip.START", start + 16):
            self.assertEqual(clip.pieces_for(self.ydl, self.stream, [5, 7]), whole)

    def test_files_without_an_index(self):
        for name in ("both.mp4", "sound.webm", "cover.png"):
            self.assertIsNone(clip.pieces_for(self.ydl, self.site.stream(name), [5, 7]), name)
        self.site.whole_only = True
        self.assertIsNone(clip.pieces_for(self.ydl, self.stream, [5, 7]))

    def test_measuring(self):
        size, seconds = clip.measure(self.ydl, self.site.stream("both.mp4"))
        self.assertEqual(size, self.site.stream("both.mp4")["filesize"])
        self.assertAlmostEqual(seconds, SECONDS, delta=0.1)
        self.assertEqual(clip.measure(self.ydl, self.stream)[0], self.stream["filesize"])
        self.assertEqual(clip.measure(self.ydl, self.stream | {"url": "http://127.0.0.1:9/nobody"}), (None, None))
