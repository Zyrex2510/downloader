"""Puts the app's own page into the site, where it runs without the program behind it.

    python app.py --ui ../program/ui --out public/app

The page stays as it is. Only what it needs from the program comes from demo/pretend.js instead. If the app's page changes,
a new build is enough; if something is not where it is expected, the build stops and says what. build.py calls make_app().
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parent / "demo"
SCRIPTS = ("address.js", "pretend.js", "tour.js")

PROGRAM = re.compile(r"(?<=\n)// --- The program -+\n.*?(?=\n// --- The window -+\n)", re.DOTALL)  # in core.js
EXPORT = re.compile(r"^export (?:async )?(?:const|function|class) (\w+)", re.MULTILINE)
IMPORT = re.compile(r'^import \{ (.+?) \} from "\./(.+?)";', re.MULTILINE)

WORDS = """
// --- Words of the demo -------------------------------------------------------------

import { WORDS } from "./pretend.js";

for (const [code, words] of Object.entries(WORDS)) Object.assign(ALL[code].errors, words);
"""


def make_app(ui: Path, out: Path) -> None:
    """Copy the app's page from `ui` to `out`, and let pretend.js answer it there."""
    page, core, text = (read(ui / name) for name in ("index.html", "core.js", "text.js"))
    if "const ALL = { en, ru, uz };" not in text:
        stop("text.js should keep its words in “const ALL = { en, ru, uz };”")
    for name in SCRIPTS:
        if (ui / name).exists():
            stop(f"{ui / name} has the same name as a file of the demo")

    shutil.copytree(ui, out, dirs_exist_ok=True)
    shutil.copytree(DEMO / "covers", out / "covers", dirs_exist_ok=True)
    for name in SCRIPTS:
        write(out / name, read(DEMO / name))
    write(out / "core.js", pretending(core))
    write(out / "text.js", text + WORDS)
    write(out / "index.html", alone(page, sorted(file.name for file in out.glob("*.js"))))
    compare(read(DEMO / "tour.js"), page, out)


def compare(tour: str, page: str, out: Path) -> None:
    """Stop if the app no longer has something that the hand needs."""
    for names, script in IMPORT.findall(tour):
        if missing := set(names.split(", ")) - set(EXPORT.findall(read(out / script))):
            stop(f"demo/tour.js needs {', '.join(sorted(missing))} from {script}")
    if missing := {name for name in re.findall(r'\$\("([\w-]+)"\)', tour) if f'id="{name}"' not in page}:
        stop(f"demo/tour.js looks for things that index.html no longer has: {', '.join(sorted(missing))}")


def pretending(core: str) -> str:
    """core.js, with everything that talked to the program taken from pretend.js."""
    parts = PROGRAM.findall(core)
    if len(parts) != 1:
        stop("core.js should have one part between “// --- The program ---” and “// --- The window ---”")
    names = EXPORT.findall(parts[0])
    if missing := set(names) - set(EXPORT.findall(read(DEMO / "pretend.js"))):
        stop(f"core.js also exports {', '.join(sorted(missing))} now, so demo/pretend.js needs it too")
    line = f"import {{ {', '.join(names)} }} from \"./pretend.js\";\n\nexport {{ {', '.join(names)} }};\n"
    return core.replace(parts[0], "// --- The pretend program ---------------------------------------------------------\n\n" + line)


def alone(page: str, scripts: list[str]) -> str:
    """index.html without a server that fills it in: address.js does that from the address."""
    for old, new in (
        ("__KEY__", "demo"),
        ("__LANGUAGE__", "en"),
        ("__THEME__", "system"),
        (" autofocus", ""),  # inside another page it would take the keyboard away from it, and make it jump
        ('<link rel="stylesheet" href="style.css">', '<meta name="robots" content="noindex">\n<script src="address.js"></script>\n<link rel="stylesheet" href="style.css">'),
        ('<script type="module" src="app.js"></script>', '<script type="module" src="app.js"></script>\n<script type="module" src="tour.js"></script>'),
    ):
        page = swap(page, old, new, "index.html")
    if left := re.findall(r"__[A-Z]+__", page):
        stop(f"index.html has a new placeholder: {', '.join(left)}")
    # Named at once, all scripts load side by side instead of one after the other.
    hints = "".join(f'<link rel="modulepreload" href="{name}">\n' for name in scripts if name != "address.js")
    return swap(page, "</head>", hints + "</head>", "index.html")


def swap(text: str, old: str, new: str, name: str) -> str:
    """Replace something that has to be there exactly once."""
    if text.count(old) != 1:
        stop(f"{name} should contain {old!r} once, not {text.count(old)} times")
    return text.replace(old, new)


def read(file: Path) -> str:
    if not file.is_file():
        stop(f"{file} is missing")
    return file.read_text("utf-8")


def write(file: Path, text: str) -> None:
    file.write_text(text, "utf-8", newline="\n")


def stop(reason: str) -> None:
    sys.exit(f"The demo can't be built: {reason}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ui", type=Path, required=True, help="folder with the app's page")
    parser.add_argument("--out", type=Path, required=True, help="folder to write to")
    chosen = parser.parse_args()
    make_app(chosen.ui, chosen.out)
    print(f"The demo is in {chosen.out}")
