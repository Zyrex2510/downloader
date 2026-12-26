"""Uses the finished Downloader.exe the way it runs on a PC where nothing else is installed.

    python tests\\smoke.py Downloader.exe [folder for the pictures]

The exe gets a new folder with a difficult name, a PATH with nothing but Windows, and settings that would mislead any
other Python. A Downloader that somebody uses on this PC is left alone: this one keeps its data in the new folder.
"""

from __future__ import annotations

import ctypes
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from ctypes import wintypes
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WINDOWS = Path(os.environ["SystemRoot"])
CLOSE = 0x0010  # the message that the X of a window sends
YOUTUBE = "https://www.youtube.com/watch?v=jNQXAC9IVRw"

user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, wintypes.LPDWORD]


def main() -> None:
    pictures = Path(sys.argv[2] if len(sys.argv) > 2 else "smoke").resolve()
    pictures.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="Ольга, O'Neil 100% ")).resolve()
    exe = home / "Downloader.exe"
    shutil.copy(sys.argv[1], exe)
    environment = os.environ | {
        "LOCALAPPDATA": str(home), "PATH": f"{WINDOWS / 'System32'};{WINDOWS}", "PYTHONHOME": r"C:\nowhere", "PYTHONPATH": r"C:\nowhere",
    }
    try:
        use_window(exe, home, environment, pictures)
        use_program(home, environment)
    except Exception:
        take_picture(pictures / "failed.png")
        print(errors(home), flush=True)
        raise
    finally:
        for number, _ in running_in(home):
            subprocess.run(["taskkill", "/f", "/t", "/pid", str(number)], capture_output=True)
        shutil.rmtree(home, ignore_errors=True)
    print("Everything works.")


# --- The window ----------------------------------------------------------------


def use_window(exe: Path, home: Path, environment: dict, pictures: Path) -> None:
    started = time.monotonic()
    first = subprocess.Popen([exe], env=environment, cwd=home)
    wait_for(lambda: windows_of(first.pid), 30, "a window")
    say(f"the first window is there after {time.monotonic() - started:.1f} s")
    time.sleep(1)
    take_picture(pictures / "1-first-start.png")
    window = wait_for(lambda: page_window(first.pid), 180, "the page")
    # The window writes this down as soon as the page tells it its colours, so the scripts of the page are running.
    wait_for((home / "Downloader" / "data" / "window.json").exists, 60, "a word from the page")
    say(f"the page is there after {time.monotonic() - started:.1f} s, everything unpacked")
    time.sleep(4)
    take_picture(pictures / "2-page.png")

    program = next(number for number, path in running_in(home) if path.name == "pythonw.exe")
    addresses = listening(program)
    check(len(addresses) == 1 and addresses[0].startswith("127.0.0.1:"), f"only this PC can reach the program: {addresses}")
    check(status(f"http://{addresses[0]}/") == 403 and status(f"http://{addresses[0]}/api/state?key=x") == 403, "without the key it does not answer")

    again = subprocess.run([exe], env=environment, cwd=home, timeout=30)
    check(again.returncode == 0 and len(windows_of(first.pid)) == 1, "a second start only brings the window to the front")

    user32.PostMessageW(window, CLOSE, 0, 0)
    check(first.wait(20) == 0, "it closes")
    wait_for(lambda: not running_in(home), 15, "the end of everything that was started")
    say("nothing keeps running")

    started = time.monotonic()
    second = subprocess.Popen([exe], env=environment, cwd=home)
    window = wait_for(lambda: page_window(second.pid), 60, "the page")
    say(f"the second start takes {time.monotonic() - started:.1f} s")
    user32.PostMessageW(window, CLOSE, 0, 0)
    check(second.wait(20) == 0, "it closes again")
    wait_for(lambda: not running_in(home), 15, "the end of everything that was started")
    check(not errors(home), "no errors were written down")


def windows_of(process: int) -> list[int]:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(window: int, _: int) -> bool:
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == process and user32.IsWindowVisible(window) and user32.GetWindowTextLengthW(window):
            found.append(window)
        return True

    user32.EnumWindows(look, 0)
    return found


def page_window(process: int) -> int | None:
    """The window with a web view in it."""
    return next((window for window in windows_of(process) if has_page(window)), None)


def has_page(window: int) -> bool:
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(child: int, _: int) -> bool:
        name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(child, name, 256)
        found.append(name.value)
        return True

    user32.EnumChildWindows(window, look, 0)
    return "Chrome_RenderWidgetHostHWND" in found


def running_in(folder: Path) -> list[tuple[int, Path]]:
    """Every program that was started from this folder."""
    numbers = (wintypes.DWORD * 4096)()
    size = wintypes.DWORD()
    kernel32.K32EnumProcesses(numbers, ctypes.sizeof(numbers), ctypes.byref(size))
    found = []
    for number in numbers[:size.value // 4]:
        handle = kernel32.OpenProcess(0x1000, False, number)  # only to ask for its path
        if not handle:
            continue
        path, length = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)) and Path(path.value).is_relative_to(folder):
            found.append((number, Path(path.value)))
        kernel32.CloseHandle(handle)
    return found


def listening(process: int) -> list[str]:
    command = f"Get-NetTCPConnection -State Listen -OwningProcess {process} | ForEach-Object {{ $_.LocalAddress + ':' + $_.LocalPort }}"
    return powershell(command).split()


def take_picture(file: Path) -> None:
    powershell(
        "Add-Type -AssemblyName System.Drawing, System.Windows.Forms; $s = [System.Windows.Forms.SystemInformation]::VirtualScreen; "
        "$b = New-Object System.Drawing.Bitmap $s.Width, $s.Height; [System.Drawing.Graphics]::FromImage($b).CopyFromScreen($s.Location, [System.Drawing.Point]::Empty, $s.Size); "
        f"$b.Save('{str(file).replace(chr(39), chr(39) * 2)}')")


def powershell(command: str) -> str:
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command], capture_output=True, text=True, timeout=60)
    if done.returncode:
        print(f"powershell: {done.stderr.strip()[:400]}", flush=True)
    return done.stdout


# --- The program without its window ----------------------------------------------


def use_program(home: Path, environment: dict) -> None:
    """Saves a video from a small web server on this PC, because YouTube turns machines in data centres away."""
    app = next((home / "Downloader" / "app").iterdir())
    saved = home / "saved"
    saved.mkdir()
    process = subprocess.Popen(
        [app / "runtime" / "python.exe", app / "program" / "app.py", "--until-closed", "--data", home / "data", "--tools", app / "tools"],
        env=environment, cwd=home, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    try:
        ask = Ask(json.loads(process.stdout.readline()))
        page = ask.stay()
        wait_for(lambda: ask.state()["program"]["state"] != "preparing", 180, "yt-dlp, ffmpeg and Node.js")
        state = ask.state()
        check(state["program"]["state"] == "ready", f"yt-dlp {state['program']['engine']}, ffmpeg and Node.js are ready")
        check(output(app / "tools" / "node.exe", "--version").startswith("v"), "Node.js runs")

        clip = home / "web" / "A small clip.mp4"
        clip.parent.mkdir()
        output(app / "tools" / "ffmpeg.exe", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25", "-f", "lavfi", "-i", "sine=frequency=440",
               "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", clip)
        site = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=clip.parent))
        threading.Thread(target=site.serve_forever, daemon=True).start()

        ask("settings", folder=str(saved))
        item = ask("look-up", text=f"http://127.0.0.1:{site.server_port}/A%20small%20clip.mp4")
        wanted = [next(choice for choice in item["choices"] if choice["kind"] == kind) for kind in ("video", "music")]
        for choice in wanted:
            ask("download", item=item["id"], kind=choice["kind"], choice=choice["choice"], part=None)
        wait_for(lambda: len(list(saved.glob("*.mp4"))) == len(list(saved.glob("*.mp3"))) == 1 and not ask.state()["jobs"], 60, "both files")
        for file in saved.iterdir():
            check(6 - .3 < seconds(app / "tools" / "ffmpeg.exe", file) < 6 + .3, f"{file.name} plays for 6 seconds")

        try:
            print(f"  note  YouTube from here: {ask('look-up', text=YOUTUBE)['title']}", flush=True)
        except urllib.error.HTTPError as error:
            print(f"  note  YouTube from here: {json.load(error)}", flush=True)
        page.close()
        check(process.wait(30) == 0, "it ends by itself once its page is closed")
        log = home / "data" / "error.log"
        check(not log.exists() or not log.read_text("utf-8").strip(), "no errors were written down")
    except Exception:
        log = home / "data" / "error.log"
        print(log.read_text("utf-8") if log.exists() else "no error.log", flush=True)
        raise
    finally:
        process.kill()


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        pass


class Ask:
    """Asks the program what its page would ask."""

    def __init__(self, about: dict) -> None:
        self.home = f"http://127.0.0.1:{about['port']}/api/"
        self.key = about["key"]

    def __call__(self, question: str, **body: object) -> dict:
        request = urllib.request.Request(self.home + question, json.dumps(body).encode(), {"X-Key": self.key})
        with urllib.request.urlopen(request, timeout=90) as answer:
            return json.load(answer)

    def state(self) -> dict:
        with urllib.request.urlopen(f"{self.home}state?key={self.key}", timeout=30) as answer:
            return json.load(answer)

    def stay(self) -> object:
        """Like an open page. The program ends when it is closed."""
        return urllib.request.urlopen(f"{self.home}events?key={self.key}", timeout=600)


def output(*command: object) -> str:
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, check=True).stdout


def seconds(ffmpeg: Path, file: Path) -> float:
    """Plays the file to its end without showing it, and returns how long that is."""
    told = output(ffmpeg, "-v", "error", "-i", file, "-f", "null", "-", "-progress", "pipe:1")
    return max(int(line.partition("=")[2]) for line in told.splitlines() if line.startswith("out_time_us=")) / 1e6


# --- Helpers ---------------------------------------------------------------------


def status(address: str) -> int:
    try:
        with urllib.request.urlopen(address, timeout=10) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


def errors(home: Path) -> str:
    log = home / "Downloader" / "data" / "error.log"
    return log.read_text("utf-8", "replace").strip() if log.exists() else ""


def wait_for(test: Callable[[], object], limit: float, what: str) -> object:
    end = time.monotonic() + limit
    while time.monotonic() < end:
        result = test()
        if result:
            return result
        time.sleep(0.1)
    raise TimeoutError(f"{what} did not come within {limit} seconds")


def check(fine: bool, what: str) -> None:
    if not fine:
        raise AssertionError(what)
    say(what)


def say(what: str) -> None:
    print(f"  ok    {what}", flush=True)


if __name__ == "__main__":
    main()
