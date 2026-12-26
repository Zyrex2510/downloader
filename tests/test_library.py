import json
import os
from unittest import mock

import library
from library import Library, link_id
from problems import Problem

from . import TestCase

ZOO = {"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "site": "YouTube", "title": "Me at the zoo", "author": "jawed",
       "seconds": 19, "tall": False, "list": False, "count": 1}
LIST = ZOO | {"url": "https://www.youtube.com/playlist?list=PL1", "title": "Films", "seconds": None, "list": True, "count": 3}


class LibraryTest(TestCase):
    def setUp(self):
        super().setUp()
        self.data = self.folder / "data"
        self.news = 0
        self.library = self.open()

    def open(self) -> Library:
        return Library(self.data, self.announce)

    def announce(self):
        self.news += 1

    def piece(self, name: str, **changes) -> dict:
        file = self.folder / name
        file.write_bytes(b"film")
        return {"kind": "video", "choice": "1080", "label": "1080p", "asked": "1080p", "size": 4, "part": None,
                "files": [str(file)]} | changes

    def saved(self, about: dict = ZOO) -> list[dict]:
        return next(link["saved"] for link in self.library.history() if link["url"] == about["url"])


class Settings(LibraryTest):
    def test_defaults(self):
        found = self.library.settings()
        self.assertEqual({name: found[name] for name in ("after_paste", "theme", "notify")},
                         {"after_paste": "ask", "theme": "system", "notify": True})
        self.assertTrue(os.path.isabs(found["folder"]))

    def test_the_first_language_is_that_of_windows(self):
        languages = {0x0419: "ru", 0x0819: "ru", 0x0443: "uz", 0x0843: "uz", 0x0409: "en", 0x0407: "en"}
        for number, language in languages.items():
            with mock.patch.object(library.ctypes.windll.kernel32, "GetUserDefaultUILanguage", return_value=number):
                self.assertEqual(self.library.settings()["language"], language)
        self.library.change_settings({"language": "en"})
        with mock.patch.object(library.ctypes.windll.kernel32, "GetUserDefaultUILanguage", return_value=0x0419):
            self.assertEqual(self.open().settings()["language"], "en")

    def test_changes_are_kept(self):
        wanted = {"folder": str(self.folder / "Мои видео"), "theme": "dark", "language": "uz", "notify": False}
        changed = self.library.change_settings(wanted)
        self.assertEqual(changed, self.open().settings())
        self.assertEqual({name: changed[name] for name in wanted}, wanted)
        self.assertTrue((self.folder / "Мои видео").is_dir())
        self.assertEqual(self.library.counters["settings"], 1)
        self.assertGreater(self.news, 0)

    def test_nonsense_is_refused(self):
        for wanted in ({"theme": "pink"}, {"notify": 1}, {"language": None}, {"colour": "red"}):
            with self.assertRaises(Problem) as caught:
                self.library.change_settings(wanted)
            self.assertEqual(caught.exception.code, "bad_request")
        file = self.folder / "file"
        file.touch()
        for folder in ("videos", "", 5, str(file), str(file / "inside"), "Q:\\nowhere", "C:\\a\0b"):
            with self.assertRaises(Problem) as caught:
                self.library.change_settings({"folder": folder})
            self.assertEqual(caught.exception.code, "folder_unusable", folder)
        self.assertFalse((self.data / "settings.json").exists())

    def test_damaged_files_are_put_aside(self):
        for name in ("settings", "history"):
            (self.data / f"{name}.json").write_text('{"theme": "da', "utf-8")
        fresh = self.open()
        self.assertEqual((fresh.settings()["theme"], fresh.history()), ("system", []))
        self.assertTrue((self.data / "settings.damaged.json").exists())
        fresh.change_settings({"theme": "dark"})
        self.assertEqual(self.open().settings()["theme"], "dark")

    def test_strange_contents_are_skipped(self):
        for text in ("[]", "null", '{"theme": 7, "language": "ru"}', '{"links": 5}', '{"links": [1, {"id": "x"}]}', "\0\0\0"):
            (self.data / "settings.json").write_text(text, "utf-8")
            (self.data / "history.json").write_text(text, "utf-8")
            fresh = self.open()
            self.assertEqual((fresh.settings()["theme"], fresh.history()), ("system", []), text)

    def test_a_full_disk_does_not_stop_the_program(self):
        with mock.patch("library.os.replace", side_effect=OSError(28, "No space left")), mock.patch("library.write_down"):
            self.assertEqual(self.library.change_settings({"theme": "dark"})["theme"], "dark")


class History(LibraryTest):
    def test_the_same_link_is_one_entry_and_moves_to_the_top(self):
        self.library.remember(ZOO)
        self.library.remember(LIST)
        self.library.remember(ZOO | {"title": "New title"})
        found = self.library.history()
        self.assertEqual([link["title"] for link in found], ["New title", "Films"])
        self.assertEqual(found[0]["id"], link_id(ZOO["url"]))
        self.assertEqual((found[0]["saved"], found[0]["cover"]), ([], False))
        self.assertEqual(self.open().history(), found)

    def test_saved_files(self):
        self.library.keep(ZOO, self.piece("a.mp4"))
        self.library.keep(ZOO, self.piece("a.mp3", kind="music", choice="mp3", label="MP3"))
        self.assertEqual([(piece["label"], piece["files"], piece["missing"]) for piece in self.saved()],
                         [("1080p", 1, False), ("MP3", 1, False)])
        (self.folder / "a.mp3").unlink()
        self.assertEqual([piece["missing"] for piece in self.saved()], [False, True])

    def test_saving_again_replaces_only_what_is_gone(self):
        first = self.library.keep(ZOO, self.piece("a.mp4"))
        second = self.library.keep(ZOO, self.piece("a (2).mp4"))
        part = self.library.keep(ZOO, self.piece("part.mp4", part=[1, 2]))
        self.assertEqual([piece["id"] for piece in self.saved()], [first, second, part])
        (self.folder / "a.mp4").unlink()
        third = self.library.keep(ZOO, self.piece("a (3).mp4"))
        self.assertEqual([piece["id"] for piece in self.saved()], [second, part, third])

    def test_files_of_a_list_belong_together(self):
        first = self.library.keep(LIST, self.piece("1.mp4", label="1080p"))
        self.assertEqual(self.library.keep(LIST, self.piece("2.mp4", label="720p")), first)
        self.library.keep(LIST, self.piece("3.mp4", choice="best", label="2160p", asked="best"))
        self.library.keep(LIST, self.piece("4.mp4", choice="best", label="720p", asked="best"))
        self.assertEqual([(piece["label"], piece["files"], piece["size"]) for piece in self.saved(LIST)],
                         [("1080p", 2, 8), ("best", 2, 8)])
        self.assertEqual(len(self.library.files(first)), 2)

    def test_forgetting_never_touches_the_files(self):
        piece = self.library.keep(ZOO, self.piece("a.mp4"))
        self.library.remember(LIST)
        link = link_id(ZOO["url"])
        self.library.cover(link).write_bytes(b"jpg")
        self.library.forget("remove-piece", link, piece)
        self.assertEqual(self.saved(), [])
        self.library.forget("remove", link, None)
        self.assertEqual([link["title"] for link in self.library.history()], ["Films"])
        self.assertFalse(self.library.cover(link).exists())
        self.library.forget("clear", None, None)
        self.assertEqual(self.open().history(), [])
        self.assertTrue((self.folder / "a.mp4").exists())
        for action in ("remove", "remove-piece", "explode"):
            with self.assertRaises(Problem):
                self.library.forget(action, link, None)

    def test_a_cover_that_is_being_looked_at(self):
        link = self.library.remember(ZOO)
        self.library.cover(link).write_bytes(b"jpg")
        with self.library.cover(link).open("rb"):  # Windows doesn't remove a file that is open
            self.library.forget("remove", link, None)
        self.assertEqual(self.library.history(), [])

    def test_only_the_newest_links_are_kept(self):
        with mock.patch("library.KEPT_LINKS", 3), mock.patch("library.os.fsync"):
            for number in range(5):
                self.library.remember(ZOO | {"url": f"https://example.com/{number}"})
                self.library.cover(link_id(f"https://example.com/{number}")).write_bytes(b"jpg")
        self.assertEqual([link["url"][-1] for link in self.library.history()], ["4", "3", "2"])
        self.assertEqual(len(list(self.library.covers.iterdir())), 3)

    def test_a_drive_that_does_not_answer(self):
        self.library.keep(ZOO, self.piece("a.mp4"))
        with mock.patch("library.DRIVE_PATIENCE", 0.05), mock.patch("library.os.listdir", side_effect=lambda _: library.time.sleep(0.5)):
            self.assertEqual([piece["missing"] for piece in self.saved()], [False])

    def test_covers_are_only_looked_for_in_their_folder(self):
        for link in ("", "../settings", "..\\..\\x", "a" * 15, "A" * 16):
            with self.assertRaises(Problem):
                self.library.cover(link)

    def test_the_file_can_be_read_by_people(self):
        self.library.remember(ZOO | {"title": "Привет"})
        self.assertIn("Привет", (self.data / "history.json").read_text("utf-8"))
        json.loads((self.data / "history.json").read_text("utf-8"))
