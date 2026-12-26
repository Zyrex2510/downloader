"""Builds Downloader.exe: one file with the program, Python, yt-dlp, ffmpeg and Node.js inside.

    python build.py --out Downloader.exe

Needs 64-bit Windows and Python 3.14 from python.org, which goes into the exe. Everything else is downloaded in
exactly the wanted version: the packages in requirements.txt from PyPI, and Node.js from nodejs.org unless that
version is installed. The first build takes a few minutes, mostly for packing ffmpeg and Node.js. All of this is kept
in %TEMP%\\downloader-build, so the next build takes a few seconds.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import importlib.util
import io
import lzma
import marshal
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import urllib.request
import zipfile
from collections.abc import Callable, Iterable
from http.client import HTTPException
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
PROGRAM = HERE.parent / "program"
WINDOW = HERE.parent / "window"
CACHE = Path(tempfile.gettempdir()) / "downloader-build"

NODE_VERSION = "24.18.0"
NODE_SHA256 = "9a4eb5f1c29c6a2e93852ead46b999e284a6a5ca8bab4d4e241d587d025a52de"
NODE_ADDRESS = f"https://nodejs.org/dist/v{NODE_VERSION}/win-x64/node.exe"  # hashes: SHASUMS256.txt in the folder above

PYTHON = Path(sys.base_prefix)
PYTHON_NAME = f"python{sys.version_info.major}{sys.version_info.minor}"
PYTHON_FILES = ("python.exe", "pythonw.exe", "python3.dll", f"{PYTHON_NAME}.dll", "vcruntime140.dll", "vcruntime140_1.dll")
# Parts of Python that the program never uses: tests, the graphics toolkit Tk, installers, help texts, and the files
# for debugging and free threading that its installer can add.
NO_LIBRARY = re.compile(r"(test|idlelib|tkinter|turtledemo|ensurepip|venv|lib2to3|pydoc_data|site-packages|__pycache__)/|turtle\.py|.*/tests?/")
NO_BINARY = re.compile(r"_test.*|_ctypes_test.*|_tkinter.*|tcl.*|tk.*|zlib1.*|.*_d\..*|.*\.cp.*")
# Parts of packages that nobody needs at run time.
NO_PACKAGE = re.compile(r"Cryptodome/SelfTest/|.*\.(pyi|pxd|c)$|.*\.data/|.*\.dist-info/(?!METADATA$)")

WEBVIEW = {  # file inside pywebview -> file in window\
    "Microsoft.Web.WebView2.Core.dll": "Microsoft.Web.WebView2.Core.dll",
    "Microsoft.Web.WebView2.WinForms.dll": "Microsoft.Web.WebView2.WinForms.dll",
    "runtimes/win-x64/native/WebView2Loader.dll": "x64/WebView2Loader.dll",
    "runtimes/win-arm64/native/WebView2Loader.dll": "arm64/WebView2Loader.dll",
}
COMPILER = Path(os.environ.get("SystemRoot", ""), "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe")
FRAMEWORK = ("System", "System.Core", "System.Drawing", "System.IO.Compression", "System.Web.Extensions", "System.Windows.Forms")

Files = dict[str, bytes]  # path inside the unpacked program -> content


def main() -> None:
    parser = argparse.ArgumentParser(description="Builds Downloader.exe.")
    parser.add_argument("--out", type=Path, required=True, help="where to write the exe")
    out = parser.parse_args().out.resolve()
    check_this_pc()

    CACHE.mkdir(exist_ok=True)
    wheels = fetch_wheels()
    ffmpeg = wheels.pop("imageio-ffmpeg")
    webview = wheels.pop("pywebview")

    files: Files = {}
    files |= runtime()
    files |= site(wheels.values())
    files |= program()
    files |= webview_libraries(webview)
    files |= licences(wheels)
    files["tools.tar.xz"] = tools(ffmpeg)

    pack(files)
    compile_window(files, out)
    unpacked = sum(map(len, files.values()))
    print(f"Done: {out.stat().st_size / 1e6:.1f} MB, unpacks to {len(files)} files with {unpacked / 1e6:.1f} MB")


def check_this_pc() -> None:
    system = sysconfig.get_platform()
    if sys.version_info[:2] != (3, 14) or system != "win-amd64":
        sys.exit(f"This needs Python 3.14 for 64-bit Windows from https://www.python.org, not {sys.version.split()[0]} for {system}.")
    for path in (*(PYTHON / name for name in (*PYTHON_FILES, "DLLs", "Lib", "LICENSE.txt")), COMPILER):
        if not path.exists():
            sys.exit(f"{path} is missing. It belongs to {'Windows' if path == COMPILER else 'Python from https://www.python.org'}.")


# --- What goes in ------------------------------------------------------------


def fetch_wheels() -> dict[str, Path]:
    """The packages in requirements.txt, by name. Files are recognised by their hash, wherever they came from."""
    requirements = HERE / "requirements.txt"
    pinned = dict(re.findall(r"^([\w-]+)==\S+ --hash=sha256:(\w+)$", requirements.read_text("utf-8"), re.MULTILINE))
    folder = CACHE / "wheels"
    folder.mkdir(exist_ok=True)

    def found() -> dict[str, Path]:
        by_hash = {sha256(path.read_bytes()): path for path in folder.glob("*.whl")}
        return {name: by_hash[digest] for name, digest in pinned.items() if digest in by_hash}

    if len(found()) < len(pinned):
        command = [sys.executable, "-m", "pip", "download", "--disable-pip-version-check", "--no-deps", "--only-binary", ":all:",
                   "--dest", str(folder), "--requirement", str(requirements)]
        if subprocess.run(command).returncode:
            sys.exit("The packages could not be downloaded.")
    return found()


def fetch_node() -> bytes:
    """node.exe, which yt-dlp needs for YouTube."""
    installed = shutil.which("node.exe")
    node = Path(installed).read_bytes() if installed else b""
    if sha256(node) != NODE_SHA256:
        print(f"Downloading {NODE_ADDRESS} (93 MB) ...", flush=True)
        try:
            with urllib.request.urlopen(NODE_ADDRESS, timeout=60) as answer:
                node = answer.read()
        except (OSError, HTTPException) as error:
            sys.exit(f"Node.js could not be downloaded: {error}")
        if sha256(node) != NODE_SHA256:
            sys.exit("The downloaded node.exe is not the expected file.")
    return node


def runtime() -> Files:
    """Python itself, cut off from any other Python on the PC by its ._pth file."""
    files = {name: (PYTHON / name).read_bytes() for name in PYTHON_FILES}
    for path in (PYTHON / "DLLs").iterdir():
        if path.suffix in (".pyd", ".dll") and not NO_BINARY.fullmatch(path.name):
            files[path.name] = path.read_bytes()

    library: Files = {}
    for path in (PYTHON / "Lib").rglob("*.py"):
        relative = path.relative_to(PYTHON / "Lib").as_posix()
        if not NO_LIBRARY.match(relative):
            library[relative + "c"] = compiled(path.read_bytes(), "Lib/" + relative)
    files[f"{PYTHON_NAME}.zip"] = archive(library)
    files[f"{PYTHON_NAME}._pth"] = f"{PYTHON_NAME}.zip\n.\n..\\site\n..\\program\n".encode()
    return under("runtime", files)


def site(wheels: Iterable[Path]) -> Files:
    files: Files = {}
    for wheel in wheels:
        with zipfile.ZipFile(wheel) as packed:
            files |= {name: packed.read(name) for name in packed.namelist() if not NO_PACKAGE.match(name)}
    return under("site", with_byte_code(files))


def program() -> Files:
    files = {path.relative_to(PROGRAM).as_posix(): path.read_bytes() for path in PROGRAM.rglob("*") if path.is_file()}
    return under("program", with_byte_code({name: data for name, data in files.items() if "__pycache__/" not in name}))


def webview_libraries(wheel: Path) -> Files:
    with zipfile.ZipFile(wheel) as packed:
        return under("window", {target: packed.read(f"webview/lib/{source}") for source, target in WEBVIEW.items()})


def licences(wheels: dict[str, Path]) -> Files:
    """The licence texts of everything inside. The ones that no package carries are kept in the folder licences."""
    files = {path.name: path.read_bytes() for path in (HERE / "licences").iterdir()}
    files |= {f"Downloader {name}": (HERE.parent / name).read_bytes() for name in ("LICENSE", "THIRD-PARTY.md")}
    files["Python.txt"] = (PYTHON / "LICENSE.txt").read_bytes()
    for name, wheel in wheels.items():
        with zipfile.ZipFile(wheel) as packed:
            texts = [packed.read(path) for path in packed.namelist() if re.search(r"\.dist-info/.*(LICEN|COPYING|NOTICE)", path)]
        if not texts:
            sys.exit(f"There is no licence text in {wheel.name}.")
        files[f"{name}.txt"] = b"\n\n".join(texts)
    return under("licences", files)


def tools(ffmpeg_wheel: Path) -> bytes:
    """ffmpeg.exe and node.exe as .tar.xz, which the program unpacks on its first start."""
    return kept(f"tools-node-{NODE_VERSION}-{ffmpeg_wheel.stem}.tar.xz", lambda: pack_tools(ffmpeg_wheel))


def pack_tools(ffmpeg_wheel: Path) -> bytes:
    programs = {"node.exe": fetch_node()}
    with zipfile.ZipFile(ffmpeg_wheel) as packed:
        programs["ffmpeg.exe"] = next(packed.read(name) for name in packed.namelist() if name.endswith(".exe"))
    print("Packing ffmpeg and Node.js, which takes about a minute ...", flush=True)
    # The x86 filter makes program code much easier to pack: Node.js shrinks from 93 to 22 MB, ffmpeg from 105 to 28 MB.
    filters = [{"id": lzma.FILTER_X86}, {"id": lzma.FILTER_LZMA2, "preset": 6, "dict_size": 64 << 20}]
    content = io.BytesIO()
    with lzma.open(content, "wb", filters=filters) as stream, tarfile.open(fileobj=stream, mode="w") as together:
        for name, data in programs.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            together.addfile(info, io.BytesIO(data))
    return content.getvalue()


# --- Putting it together -----------------------------------------------------


def with_byte_code(files: Files) -> Files:
    """Adds the byte code of every module, so that Python does not have to compile it on the first start."""
    for name, data in list(files.items()):
        if name.endswith(".py"):
            path = PurePosixPath(name)
            files[f"{path.parent}/__pycache__/{path.stem}.{sys.implementation.cache_tag}.pyc"] = compiled(data, name)
    return files


def compiled(source: bytes, name: str) -> bytes:
    """Byte code of the kind that Python never compares with the source file, whose date changes when it is unpacked (PEP 552)."""
    code = compile(source, name, "exec", dont_inherit=True)
    return importlib.util.MAGIC_NUMBER + (1).to_bytes(4, "little") + importlib.util.source_hash(source) + marshal.dumps(code)


def under(folder: str, files: Files) -> Files:
    return {f"{folder}/{name.removeprefix('./')}": data for name, data in files.items()}


def pack(files: Files) -> None:
    """Writes payload.zip and a note about it into the cache. The same content always gives the same payload.

    Python and the packages are many small files, which are far smaller when packed as one piece. That takes half a
    minute, but they rarely change. See Payload.cs for the other direction.
    """
    small = {name: data for name, data in files.items() if name.startswith(("runtime/", "site/", "window/", "licences/"))}
    others = {name: data for name, data in files.items() if name not in small}
    together = archive(small)
    payload = archive(others | {"files": kept(f"files-{sha256(together)[:16]}.lzms", lambda: squeeze(together))})
    (CACHE / "payload.zip").write_bytes(payload)
    (CACHE / "payload.txt").write_text(f"{sha256(payload)} {sum(map(len, files.values()))}", "ascii")


def archive(files: Files) -> bytes:
    """A .zip file without compression, which only holds the files together.

    The largest files come first, because several are unpacked at the same time.
    """
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w", zipfile.ZIP_STORED) as together:
        for name in sorted(files, key=lambda name: (-len(files[name]), name)):
            together.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), files[name])
    return content.getvalue()


def squeeze(data: bytes) -> bytes:
    """Packs with LZMS, the strongest compression that every Windows since version 8 can unpack by itself."""
    print("Packing Python and the packages, which takes half a minute ...", flush=True)
    windows = ctypes.WinDLL("cabinet", use_last_error=True)
    lzms, block_size = 5, 1
    handle, size, result = ctypes.c_void_p(), ctypes.c_size_t(), ctypes.create_string_buffer(len(data))
    whole = ctypes.c_uint32(64 << 20)  # look for repetitions in all of the data
    if not (
        windows.CreateCompressor(lzms, None, ctypes.byref(handle))
        and windows.SetCompressorInformation(handle, block_size, ctypes.byref(whole), ctypes.sizeof(whole))
        and windows.Compress(handle, data, ctypes.c_size_t(len(data)), result, ctypes.c_size_t(len(data)), ctypes.byref(size))
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    windows.CloseCompressor(handle)
    return result.raw[:size.value]


def compile_window(files: Files, out: Path) -> None:
    """Runs in the cache folder, because the compiler does not understand a comma in the path of a resource or library."""
    libraries = [name for name in files if re.fullmatch(r"window/[^/]+\.dll", name)]
    for name in libraries:
        path = CACHE / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(files[name])
    out.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(COMPILER), "/nologo", "/noconfig", "/utf8output", "/optimize+", "/warn:4", "/warnaserror+",
        "/target:winexe", "/platform:anycpu", f"/win32manifest:{WINDOW / 'app.manifest'}", f"/win32icon:{HERE / 'icon.ico'}",
        "/resource:payload.zip", "/resource:payload.txt",
        *(f"/reference:{name}.dll" for name in FRAMEWORK), *(f"/reference:{name}" for name in libraries),
        f"/out:{out}", *map(str, sorted(WINDOW.glob("*.cs"))),
    ]
    if subprocess.run(command, cwd=CACHE).returncode:
        sys.exit("The window could not be compiled.")


def kept(name: str, make: Callable[[], bytes]) -> bytes:
    """What make() returns, or what it returned in an earlier build."""
    path = CACHE / name
    if not path.exists():
        unfinished = path.with_suffix(".part")
        unfinished.write_bytes(make())
        unfinished.replace(path)
    return path.read_bytes()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


if __name__ == "__main__":
    main()
