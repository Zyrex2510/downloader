"""Makes the web site in site/public/: one page in three languages, and the app's own page for the window in it.

    python site/build.py                 takes the app's page from program/ui
    python site/build.py --ui <folder>   takes it from another folder

page.html has gaps like {{get}}. They are filled from texts.json, once for every language. {{file style.css}} copies a file
to public/files/ and stands for its address there. That name has a fingerprint of the content in it, so browsers may keep
such a file for ever: when it changes, its name changes too.

The build stops if a language lacks a text, if a text is never used, if a page refers to something that is not there,
or if it contains what the security policy in _headers would block.
"""
import argparse, hashlib, json, re, shutil
from html.parser import HTMLParser
from pathlib import Path

from app import make_app

HERE = Path(__file__).resolve().parent
PUBLIC = HERE / "public"
FILES = PUBLIC / "files"
PAGES = {"en": "/", "uz": "/uz/", "ru": "/ru/"}


class Problem(Exception):
    pass


def main():
    options = argparse.ArgumentParser(description="Makes the web site in site/public/.")
    options.add_argument("--ui", type=Path, default=HERE.parent / "program" / "ui", help="the folder with the app's page")
    shutil.rmtree(PUBLIC, ignore_errors=True)
    FILES.mkdir(parents=True)
    try:
        build(options.parse_args().ui)
    except (Problem, SystemExit) as problem:
        shutil.rmtree(PUBLIC)  # half a site must not be published by mistake
        raise SystemExit(f"Nothing was built. {problem}")


def build(ui):
    texts = json.loads((HERE / "texts.json").read_text("utf-8"))
    everywhere = texts.pop("all")
    same_names(texts)

    used = set()
    for language, path in PAGES.items():
        gaps = everywhere | texts[language] | {"lang": language, "path": path} | {f"here {other}": ' aria-current="page"' if other == language else "" for other in PAGES}
        write(PUBLIC / path[1:] / "index.html", fill("page.html", gaps, used))
    gaps = everywhere | {f"{language} {name}": text for language in PAGES for name, text in texts[language].items()}
    write(PUBLIC / "404.html", fill("404.html", gaps, used))

    unused = set(texts["en"]) - {name.removeprefix("en ") for name in used}
    if unused: raise Problem(f"texts.json has texts that no page shows: {', '.join(sorted(unused))}")

    for name in ("_headers", "robots.txt"): shutil.copy(HERE / name, PUBLIC)
    make_app(ui, PUBLIC / "app")
    for page in PUBLIC.rglob("*.html"): check(page, everywhere["site"])
    report()


def same_names(texts):
    """Every language has the same texts, and none of them is empty."""
    for language in PAGES:
        for name in set().union(*texts.values()):
            if not texts[language].get(name): raise Problem(f"texts.json has no “{name}” for {language}.")


def fill(name, gaps, used):
    """Fills the gaps of a page. A text can have gaps too, and so can the name of a file, so this goes on until none is left."""
    def gap(match):
        what = match[1]
        if what.startswith("file "): return file(what.removeprefix("file "))
        if what not in gaps: raise Problem(f"{name} asks for “{what}”, and texts.json does not have it.")
        used.add(what)
        return gaps[what]

    page, left = (HERE / name).read_text("utf-8"), 1
    while left: page, left = re.subn(r"\{\{([^{}]+)\}\}", gap, page)
    return page


def file(name):
    """Copies a file to public/files/ and returns its address."""
    source = HERE / name
    if not source.is_file(): raise Problem(f"There is no file site/{name}.")
    content = source.read_bytes()
    copy = FILES / f"{source.stem}.{hashlib.sha256(content).hexdigest()[:10]}{source.suffix}"
    copy.write_bytes(content)
    return f"/files/{copy.name}"


def write(page, text):
    page.parent.mkdir(exist_ok=True)
    page.write_text(text, "utf-8", newline="\n")


class References(HTMLParser):
    """Collects what a page refers to, the ids in it, and what the security policy would block."""
    def __init__(self, page):
        super().__init__()
        self.ids, self.addresses, self.blocked = set(), set(), []
        self.feed(page.read_text("utf-8"))

    def handle_starttag(self, tag, attributes):
        attributes = dict(attributes)
        self.ids.add(attributes.get("id"))
        self.addresses.update(value for name, value in attributes.items() if name in ("href", "src") or name == "content" and value.startswith("https:"))
        self.blocked += [name for name in attributes if name == "style" or name.startswith("on")]
        if tag == "style" or tag == "script" and "src" not in attributes: self.blocked.append(f"<{tag}>")


def check(page, site):
    """Everything on this site that a page refers to has to exist."""
    found, name = References(page), page.relative_to(PUBLIC).as_posix()
    if found.blocked: raise Problem(f"{name} has {', '.join(found.blocked)} in it, which the security policy blocks.")
    for address in found.addresses:
        path, _, part = address.removeprefix(site).partition("#")
        path = path.partition("?")[0]
        if part and not path and part not in found.ids: raise Problem(f"{name} refers to #{part}, and nothing has that id.")
        if address.startswith(site) or path.startswith("/"):
            target = PUBLIC / path.lstrip("/")
            if not (target / "index.html" if target.is_dir() else target).is_file(): raise Problem(f"{name} refers to {address}, and it is not there.")


def report():
    size = lambda *files: f"{sum(file.stat().st_size for file in files) / 1000:.0f} KB"
    app = [file for file in (PUBLIC / "app").rglob("*") if file.is_file()]
    print(f"Built {PUBLIC}")
    print(f"  the page {size(PUBLIC / 'index.html', *FILES.glob('*.css'), *FILES.glob('*.js'), *FILES.glob('*.svg'))}, the app in it {size(*app)}, before compression")


if __name__ == "__main__":
    main()
