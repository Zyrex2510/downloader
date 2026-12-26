import http.client
import json
import os
import subprocess
import sys
import threading
from unittest import mock

import app
from app import Program, Server
from library import link_id

from . import PROGRAM, TestCase

KEY = "a-key-that-only-the-window-knows"
ZOO = {"url": "https://www.youtube.com/watch?v=jNQXAC9IVRw", "site": "YouTube", "title": "Me at the zoo", "author": "jawed",
       "seconds": 19, "tall": False, "list": False, "count": 1}


class ServerTest(TestCase):
    def setUp(self):
        super().setUp()
        self.ui = self.folder / "ui"
        self.ui.mkdir()
        (self.ui / "index.html").write_text('<html lang="__LANGUAGE__" data-theme="__THEME__" data-key="__KEY__">', "utf-8")
        (self.ui / "app.js").write_text("start();", "utf-8")
        (self.ui / "notes.txt").write_text("not for the page", "utf-8")
        patch = mock.patch("app.UI", self.ui)
        patch.start()
        self.addCleanup(patch.stop)
        self.program = Program(self.folder / "data", self.folder / "tools")
        self.program.library.change_settings({"folder": str(self.folder / "save"), "language": "uz"})
        self.server = Server(0, KEY, self.program)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method: str, path: str, body: object = None, **headers: str) -> tuple[http.client.HTTPResponse, bytes]:
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body, {name.replace("_", "-"): value for name, value in headers.items()})
        reply = connection.getresponse()
        return reply, reply.read()

    def get(self, path: str, key: str = KEY) -> tuple[http.client.HTTPResponse, bytes]:
        return self.ask("GET", f"{path}{'&' if '?' in path else '?'}key={key}")

    def post(self, question: str, body: object, key: str = KEY) -> tuple[int, dict]:
        reply, data = self.ask("POST", f"/api/{question}", body if isinstance(body, bytes) else json.dumps(body), X_Key=key)
        return reply.status, json.loads(data)


class Guard(ServerTest):
    def test_the_page_needs_the_key(self):
        reply, page = self.get("/")
        self.assertEqual((reply.status, page.decode()), (200, f'<html lang="uz" data-theme="system" data-key="{KEY}">'))
        for path in ("/", "/api/state", "/api/events", "/api/history", "/api/cover?link=x", "/api/nothing"):
            for key in ("", "wrong", KEY + "x", "%D0%B6"):
                self.assertEqual(self.get(path, key)[0].status, 403, (path, key))
        self.assertEqual(self.ask("GET", "/")[0].status, 403)

    def test_questions_need_the_key_too(self):
        for question in ("settings", "download", "nothing"):
            self.assertEqual(self.post(question, {}, "wrong")[0], 403)
        reply, _ = self.ask("POST", f"/api/settings?key={KEY}", "{}")  # another page could send this, but no header
        self.assertEqual(reply.status, 403)

    def test_other_names_for_this_computer_are_refused(self):
        for host in ("example.com", f"example.com:{self.server.port}", "127.0.0.1", "127.0.0.1:1", ""):
            for path in (f"/?key={KEY}", f"/api/state?key={KEY}", "/app.js"):
                self.assertEqual(self.ask("GET", path, Host=host)[0].status, 403, (host, path))
            self.assertEqual(self.ask("POST", "/api/settings", "{}", Host=host, X_Key=KEY)[0].status, 403, host)
        self.assertEqual(self.ask("GET", f"/?key={KEY}", Host=f"localhost:{self.server.port}")[0].status, 200)

    def test_only_files_of_the_page_are_served(self):
        reply, script = self.ask("GET", "/app.js")
        self.assertEqual((reply.status, reply.headers["Content-Type"], script), (200, "text/javascript; charset=utf-8", b"start();"))
        for path in ("/notes.txt", "/../app.js", "/..%2fapp.js", "/ui/app.js", "/App.js", "/app.js/", "/C:/x.js", "/..\\app.js"):
            self.assertEqual(self.ask("GET", path)[0].status, 404, path)

    def test_every_answer_is_locked_down(self):
        self.program.library.remember(ZOO)
        self.program.library.cover(link_id(ZOO["url"])).write_bytes(b"jpg")
        kept = f"/api/cover?link={link_id(ZOO['url'])}"
        for path in ("/", "/app.js", "/api/state", kept, "/api/cover?link=" + "0" * 16, "/api/cover?item=x", "/api/cover?glimpse=x"):
            headers = self.get(path)[0].headers
            self.assertEqual((headers["Content-Security-Policy"], headers["X-Content-Type-Options"]), (app.RULES, "nosniff"))
            self.assertEqual(headers["Cache-Control"], "private, max-age=86400" if path == kept else "no-store", path)


class Answers(ServerTest):
    def test_what_the_page_learns_at_the_start(self):
        self.program.library.remember(ZOO)
        state = json.loads(self.get("/api/state")[1])
        self.assertEqual(set(state), {"settings", "history", "jobs", "batches", "finished", "program", "signed_in", "version"})
        self.assertEqual(set(state["settings"]), {"folder", "after_paste", "theme", "language", "notify"})
        self.assertEqual((state["program"], state["signed_in"]), ({"state": "preparing", "engine": ""}, {"instagram": False}))
        self.assertEqual(json.loads(self.get("/api/history")[1]), {"history": state["history"]})
        self.assertEqual(self.post("glimpse", {"text": ZOO["url"]}),
                         (200, {"title": "Me at the zoo", "author": "jawed", "tall": False, "cover": f"link={link_id(ZOO['url'])}"}))

    def test_news_arrive_at_once(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        connection.request("GET", f"/api/events?key={KEY}")
        reply = connection.getresponse()

        def news() -> dict:
            while not (line := reply.readline()).startswith(b"data: "):
                pass
            return json.loads(line[6:])

        first = news()
        self.assertEqual(set(first), {"jobs", "batches", "finished", "library", "settings", "program", "signed_in"})
        self.assertFalse(self.program.pages.gone)
        self.assertEqual(self.post("settings", {"theme": "dark"})[1]["settings"]["theme"], "dark")
        self.assertEqual(news()["settings"], first["settings"] + 1)
        reply.close()
        connection.close()
        with mock.patch.object(self.program.pages, "_patience", 0):
            self.wait_until(lambda: self.program.pages.gone)

    def test_problems_have_codes(self):
        self.assertEqual(self.post("look-up", {"text": "hello"}), (400, {"error": "bad_link", "detail": ""}))
        self.assertEqual(self.post("settings", {"folder": "videos"}), (400, {"error": "folder_unusable", "detail": "folder"}))
        self.assertEqual(self.post("open", {"what": "file", "piece": "x"})[1]["error"], "file_missing")
        wrong = [("look-up", {}), ("look-up", {"text": 5}), ("look-up", b"{"), ("look-up", b"[]"), ("look-up", b"\xff"),
                 ("jobs", {"action": "pause", "job": "x"}), ("jobs", {"action": "pause-all", "jobs": []}),
                 ("look-up", {"text": "x" * app.LONGEST_BODY}), ("sign-in", {"site": "example", "cookies": []})]
        for question, body in wrong:
            status, answer = self.post(question, body)
            self.assertEqual((status, answer["error"]), (400, "bad_request"), (question, str(body)[:50]))
        self.assertEqual(self.post("nothing", {})[0], 404)
        self.assertEqual(self.get("/api/nothing")[0].status, 404)

    def test_surprises_are_written_down(self):
        with mock.patch.object(self.program.library, "history", side_effect=RuntimeError("surprise")), \
                mock.patch("app.write_down") as written:
            reply, data = self.get("/api/history")
        self.assertEqual((reply.status, json.loads(data)), (500, {"error": "unknown", "detail": "RuntimeError: surprise"}))
        written.assert_called_once()

    def test_files_are_opened_by_windows(self):
        file = self.folder / "Фильм, 1.mp4"
        file.touch()
        piece = self.program.library.keep(ZOO, {"kind": "video", "choice": "720", "label": "720p", "asked": "720p", "size": 0,
                                                "part": None, "files": [str(file)]})
        with mock.patch("app.os.startfile") as opened, mock.patch("app.subprocess.Popen") as started:
            self.assertEqual(self.post("open", {"what": "file", "piece": piece}), (200, {}))
            self.assertEqual(self.post("open", {"what": "downloads"}), (200, {}))
            self.assertEqual(self.post("open", {"what": "folder", "piece": piece}), (200, {}))
            self.assertEqual(self.post("open", {"what": "everything", "piece": piece})[0], 400)
        self.assertEqual([str(call.args[0]) for call in opened.call_args_list], [str(file), str(self.folder / "save")])
        self.assertTrue(started.call_args.args[0].endswith(f'\\explorer.exe" /select,"{file}"'))


class Process(TestCase):
    """The real program, the way Downloader.exe starts it."""

    def start(self, *options: str, **environment: str) -> subprocess.Popen:
        data = self.folder / "data"
        data.mkdir()
        (data / "last-update-check").touch()  # no internet in tests
        program = subprocess.Popen(
            [sys.executable, "-B", str(PROGRAM / "app.py"), *options, "--data", str(data), "--tools", str(self.folder)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=os.environ | environment,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.addCleanup(lambda: [stream.close() for stream in (program.stdin, program.stdout, program.stderr)])
        self.addCleanup(program.wait)
        self.addCleanup(program.kill)
        return program

    def test_runs_until_the_window_closes(self):
        program = self.start("--window", DOWNLOADER_KEY=KEY)
        port = json.loads(program.stdout.readline())["port"]
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        self.addCleanup(connection.close)
        connection.request("GET", f"/api/state?key={KEY}")
        self.assertEqual(connection.getresponse().status, 200)
        program.stdin.close()
        self.assertEqual(program.wait(5), 0)
        self.assertEqual(program.stdout.read(), b"")  # nothing else was said

    def test_makes_its_own_key_for_a_browser(self):
        program = self.start("--until-closed")
        said = json.loads(program.stdout.readline())
        self.assertGreaterEqual(len(said["key"]), 43)
        connection = http.client.HTTPConnection("127.0.0.1", said["port"], timeout=10)
        self.addCleanup(connection.close)
        connection.request("GET", f"/api/history?key={said['key']}")
        self.assertEqual(connection.getresponse().status, 200)

    def test_does_not_run_without_a_key(self):
        self.assertEqual(self.start("--window", DOWNLOADER_KEY="").wait(10), 1)
