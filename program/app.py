"""The program behind the window: a small web server that only this computer can reach.

Downloader.exe starts it with --window. To work on the interface, run:  python app.py --dev
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import select
import socketserver
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # the Python inside Downloader.exe doesn't look here by itself

from engine import Engine  # noqa: E402
from glimpse import Glimpses  # noqa: E402
from jobs import Jobs  # noqa: E402
from library import Library, usable_folder  # noqa: E402
from problems import Problem, write_down  # noqa: E402
from runtime import Runtime  # noqa: E402
from saver import Saver  # noqa: E402

VERSION = "2.0"
UI = HERE / "ui"
TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".woff2": "font/woff2",
}
RULES = (
    "default-src 'none'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'; font-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)
DEV_PORT = 47900
LONGEST_BODY = 256 * 1024
LARGEST_LOG = 200_000


class NotFound(Exception):
    pass


class News:
    """Lets every open page know that something changed."""

    def __init__(self) -> None:
        self._moved = threading.Condition()
        self._count = 0

    def announce(self) -> None:
        with self._moved:
            self._count += 1
            self._moved.notify_all()

    def wait(self, seen: int, timeout: float) -> int:
        with self._moved:
            self._moved.wait_for(lambda: self._count != seen, timeout)
            return self._count


class Pages:
    """Counts open pages, so that the program can stop once the last one is closed."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open = 0
        self._patience = 90  # seconds for the first page to open; later 5, enough to load a page again
        self._empty_since = time.monotonic()

    def __enter__(self) -> None:
        with self._lock:
            self._open += 1
            self._patience = 5

    def __exit__(self, *_: object) -> None:
        with self._lock:
            self._open -= 1
            self._empty_since = time.monotonic()

    @property
    def gone(self) -> bool:
        with self._lock:
            return not self._open and time.monotonic() - self._empty_since > self._patience


class Program:
    """Connects the parts and answers what the page asks for."""

    def __init__(self, data: Path, tools: Path) -> None:
        self.news = News()
        self.pages = Pages()
        self.library = Library(data, self.news.announce)
        self.runtime = Runtime(data, tools, self.news.announce)
        self.glimpses = Glimpses(self.library)
        self.engine = Engine(self.library, self.runtime)
        self.saver = Saver(self.engine, self.library, self.runtime)
        self.jobs = Jobs(data, self.library, self.saver.make, self.saver.keep, self.news.announce)

    def live(self) -> dict:
        """What changes all the time."""
        return self.jobs.public() | {"program": self.runtime.public(), "signed_in": self.engine.reader.signed_in}

    def state(self) -> dict:
        return self.live() | {
            "settings": self.library.settings(), "history": self.library.history(), "version": VERSION,
        }

    def answer(self, question: str, body: Body) -> dict:
        match question:
            case "glimpse":
                return self.glimpses.look(body.read("text", str))
            case "look-up":
                return self.engine.look_up(body.read("text", str))
            case "look-up-entry":
                return self.engine.look_up_entry(body.read("item", str), body.read("index", int))
            case "download":
                job = self.saver.job(
                    body.read("item", str), None, body.read("kind", str), body.read("choice", str),
                    body.read("part", list, type(None)),
                )
                return self.jobs.add([job])[0].public()
            case "download-list":
                item, kind, choice = body.read("item", str), body.read("kind", str), body.read("choice", str)
                jobs = [self.saver.job(item, index, kind, choice, None) for index in body.read("indexes", list)]
                return {"jobs": len(self.jobs.add(jobs, self.engine.batch(item)))}
            case "jobs":
                self.jobs.act(body.read("action", str), body.read("jobs", list))
            case "history":
                self.library.forget(
                    body.read("action", str), body.read("link", str, type(None)), body.read("piece", str, type(None)),
                )
            case "open":
                self.open(body.read("what", str), body.read("piece", str, type(None)))
            case "settings":
                return {"settings": self.library.change_settings(body)}
            case "sign-in":
                if body.read("site", str) != "instagram":
                    raise Problem("bad_request", "site")
                self.engine.reader.sign_in(body.read("cookies", list))
                self.news.announce()
            case _:
                raise NotFound
        return {}

    def open(self, what: str, piece: str | None) -> None:
        """Open a saved file, or the folder it is in, the way a double-click would."""
        if what == "downloads":
            return os.startfile(usable_folder(self.library.folder))
        file = next(filter(os.path.isfile, self.library.files(piece)), None)
        if not file:
            raise Problem("file_missing")
        if what == "file":
            os.startfile(file)
        elif what == "folder":
            subprocess.Popen(f'"{os.environ["SystemRoot"]}\\explorer.exe" /select,"{file}"')
        else:
            raise Problem("bad_request", "what")


class Body(dict):
    """What the page sent along."""

    def read(self, name: str, *kinds: type) -> object:
        if not isinstance(self.get(name), kinds):
            raise Problem("bad_request", name)
        return self.get(name)


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    request_queue_size = 64
    allow_reuse_address = False  # on Windows, this would let two programs share one port and mix up replies

    def __init__(self, port: int, key: str, program: Program) -> None:
        super().__init__(("127.0.0.1", port), Handler)
        self.port = self.server_address[1]
        self.key = key
        self.program = program

    def handle_error(self, *_: object) -> None:
        if not isinstance(sys.exception(), OSError):  # that is only a page that was closed
            write_down()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    server: Server

    def log_message(self, *_: object) -> None:
        pass

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        query = {name: values[0] for name, values in parse_qs(url.query).items()}
        needs_key = url.path == "/" or url.path.startswith("/api/")
        if not self._is_local() or needs_key and not self._is_key(query.get("key", "")):
            return self._json({"error": "bad_request", "detail": "not allowed"}, 403)
        self._reply(lambda: self._get(url.path, query))

    def _get(self, path: str, query: dict) -> None:
        program = self.server.program
        match path:
            case "/":
                return self._page()
            case "/api/state":
                return self._json(program.state())
            case "/api/history":
                return self._json({"history": program.library.history()})
            case "/api/events":
                return self._events()
            case "/api/cover":
                return self._send(*self._cover(query), keep="private, max-age=86400")
        file = next((file for file in UI.iterdir() if f"/{file.name}" == path and file.suffix in TYPES), None)
        if not file:
            raise NotFound
        self._send(file.read_bytes(), TYPES[file.suffix])

    def do_POST(self) -> None:
        raw = self._body()  # read in any case: an answer to a question that is still being sent gets lost
        if not self._is_local() or not self._is_key(self.headers.get("X-Key", "")):
            return self._json({"error": "bad_request", "detail": "not allowed"}, 403)
        self._reply(lambda: self._json(self._answer(raw)))

    def _body(self) -> bytes | None:
        """What was sent along. None if that is too much."""
        length = self.headers.get("Content-Length", "")
        left = int(length) if length.isdecimal() else 0
        if left <= LONGEST_BODY:
            return self.rfile.read(left)
        while left > 0 and self.rfile.read(min(left, LONGEST_BODY)):
            left -= LONGEST_BODY
        return None

    def _answer(self, raw: bytes | None) -> dict:
        if raw is None:
            raise Problem("bad_request", "too long")
        try:
            body = json.loads(raw or b"{}")
        except ValueError as error:
            raise Problem("bad_request", str(error)) from error
        if not isinstance(body, dict):
            raise Problem("bad_request", "not an object")
        return self.server.program.answer(urlsplit(self.path).path.removeprefix("/api/"), Body(body))

    def _reply(self, action: Callable[[], None]) -> None:
        try:
            action()
        except Problem as problem:
            self._json({"error": problem.code, "detail": problem.detail}, 400)
        except NotFound:
            self._json({"error": "bad_request", "detail": "not found"}, 404)
        except ConnectionError:
            raise
        except Exception as error:
            write_down()
            self._json({"error": "unknown", "detail": f"{type(error).__name__}: {error}"}, 500)

    def _page(self) -> None:
        settings = self.server.program.library.settings()
        page = (UI / "index.html").read_text("utf-8")
        for name, value in (("KEY", self.server.key), ("LANGUAGE", settings["language"]), ("THEME", settings["theme"])):
            page = page.replace(f"__{name}__", value)
        self._send(page.encode(), TYPES[".html"])

    def _cover(self, query: dict) -> tuple[bytes, str]:
        program = self.server.program
        if "glimpse" in query:
            found = program.glimpses.cover(query["glimpse"])
        elif "item" in query:
            index = int(query["index"]) if query.get("index", "").isdecimal() else None
            found = program.engine.cover(query["item"], index)
        else:
            file = program.library.cover(query.get("link", ""))
            found = (file.read_bytes(), "image/jpeg") if file.is_file() else None
        if not found:
            raise NotFound
        return found

    def _events(self) -> None:
        """Push every change to the page for as long as it stays open."""
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self._safe_headers()
        self.end_headers()
        program, seen = self.server.program, -1
        with program.pages:
            while not select.select([self.connection], [], [], 0)[0]:  # a page only says something here by leaving
                latest = program.news.wait(seen, timeout=2)
                if latest == seen:
                    self.wfile.write(b": still here\n\n")
                else:
                    seen = latest
                    news = program.live() | program.library.counters
                    self.wfile.write(b"data: " + json.dumps(news).encode() + b"\n\n")
                time.sleep(0.12)

    def _is_local(self) -> bool:
        # Blocks other websites from reaching this server under a made-up host name.
        return self.headers.get("Host") in (f"127.0.0.1:{self.server.port}", f"localhost:{self.server.port}")

    def _is_key(self, key: str) -> bool:
        return secrets.compare_digest(key.encode(), self.server.key.encode())

    def _json(self, data: dict, status: int = 200) -> None:
        self._send(json.dumps(data).encode(), "application/json", status)

    def _send(self, body: bytes, kind: str, status: int = 200, keep: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self._safe_headers(keep)
        self.end_headers()
        self.wfile.write(body)

    def _safe_headers(self, keep: str = "no-store") -> None:
        self.send_header("Cache-Control", keep)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", RULES)


# --- Starting and stopping -----------------------------------------------------


def options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--window", action="store_true", help="for Downloader.exe: runs until stdin is closed")
    mode.add_argument("--until-closed", action="store_true", help="for a normal browser: runs until the page is closed")
    mode.add_argument("--dev", action="store_true", help=f"always port {DEV_PORT} and key “dev”, runs until Ctrl+C")
    parser.add_argument("--data", type=Path, default=Path(os.environ["LOCALAPPDATA"], "Downloader", "data"))
    parser.add_argument("--tools", type=Path, default=HERE.parent / "tools", help="folder with ffmpeg.exe and node.exe")
    return parser.parse_args()


def log_errors(file: Path) -> None:
    """Without a console, whatever goes wrong is written to a file."""
    try:
        if file.stat().st_size > LARGEST_LOG:
            os.replace(file, file.with_suffix(".old.log"))
    except OSError:  # there is none yet, or it is open somewhere
        pass
    sys.stderr = file.open("a", encoding="utf-8", errors="replace", buffering=1)


def main() -> None:
    chosen = options()
    data = chosen.data.resolve()
    data.mkdir(parents=True, exist_ok=True)
    key = os.environ.pop("DOWNLOADER_KEY", "")  # not for the programs that this one starts
    if chosen.dev:
        key = "dev"
    elif chosen.until_closed:
        key = secrets.token_urlsafe(32)
    if not key:
        sys.exit("DOWNLOADER_KEY is not set.")
    if not chosen.dev:
        log_errors(data / "error.log")

    program = Program(data, chosen.tools.resolve())
    server = Server(DEV_PORT if chosen.dev else 0, key, program)
    threading.Thread(target=server.serve_forever, name="server", daemon=True).start()
    if chosen.dev:
        print(f"Open http://127.0.0.1:{server.port}/?key={key}  (Ctrl+C stops it)", flush=True)
    else:
        print(json.dumps({"port": server.port} | ({"key": key} if chosen.until_closed else {})), flush=True)
        sys.stdout = sys.stderr  # nothing else belongs there
    program.runtime.start()

    try:
        if chosen.window:
            sys.stdin.buffer.read()  # comes back when the window closes it, or is gone
        while chosen.dev or chosen.until_closed and (program.jobs.busy or not program.pages.gone):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    threading.Timer(4, os._exit, [0]).start()  # whatever happens now, it must not take longer
    program.jobs.close(patience=3)
    sys.stderr.flush()
    os._exit(0)  # without waiting for threads that still talk to a site or a sleeping drive


if __name__ == "__main__":
    main()
