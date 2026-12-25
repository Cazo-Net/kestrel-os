"""Reads the bookmarks of Windows browsers. Runs shut in, because it opens files that others wrote: bookmarks.py BROWSER-FOLDER..."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

LOCAL, ROAMING = "AppData/Local", "AppData/Roaming"
CHROME = (("Chrome", f"{LOCAL}/Google/Chrome/User Data"), ("Edge", f"{LOCAL}/Microsoft/Edge/User Data"), ("Brave", f"{LOCAL}/BraveSoftware/Brave-Browser/User Data"),
          ("Vivaldi", f"{LOCAL}/Vivaldi/User Data"), ("Chromium", f"{LOCAL}/Chromium/User Data"), ("Opera", f"{ROAMING}/Opera Software/Opera Stable"),
          ("Opera GX", f"{ROAMING}/Opera Software/Opera GX Stable"))
FIREFOX = ("Firefox", f"{ROAMING}/Mozilla/Firefox/Profiles")
MOST, DEEP = 50_000, 40


def places(user):
    """[(browser, folder)] for the browsers that this user has."""
    return [(name, str(Path(user) / where)) for name, where in (*CHROME, FIREFOX) if os.path.isdir(Path(user) / where)]


def link(title, url):
    """Only addresses of pages: a bookmark can also hold a script."""
    if isinstance(url, str) and url.lower().startswith(("http://", "https://", "ftp://")) and len(url) < 8000:
        return {"title": str(title or "")[:500], "url": url}
    return None


def chrome(folder):
    """Every profile keeps its bookmarks in a JSON file."""
    found = []

    def read(node, deep=0):
        if not isinstance(node, dict) or deep > DEEP:
            return None
        if node.get("type") == "url":
            return link(node.get("name"), node.get("url"))
        inside = [r for c in node.get("children") or [] if (r := read(c, deep + 1))]
        return {"title": str(node.get("name") or "")[:500], "children": inside} if inside else None
    for file in sorted([*Path(folder).glob("*/Bookmarks"), *Path(folder).glob("Bookmarks")]):
        try:
            roots = json.loads(file.read_bytes())["roots"]
            found += [r for n in ("bookmark_bar", "other", "synced") if (r := read(roots.get(n)))]
        except (OSError, ValueError, KeyError, AttributeError, TypeError, RecursionError):
            continue
    return found


def firefox(folder):
    found = []
    for file in sorted(Path(folder).glob("*/places.sqlite")):
        with tempfile.TemporaryDirectory() as own:
            try:
                for end in ("", "-wal"):  # the newest bookmarks can still be in the second file
                    if (f := Path(f"{file}{end}")).is_file():
                        shutil.copyfile(f, f"{own}/places.sqlite{end}")
                db = sqlite3.connect(f"{own}/places.sqlite")
                rows = db.execute("""SELECT b.id, b.type, b.parent, b.title, p.url, b.guid FROM moz_bookmarks b LEFT JOIN moz_places p ON p.id = b.fk
                                     ORDER BY b.parent, b.position LIMIT 200000""").fetchall()
                db.close()
            except (OSError, sqlite3.Error):
                continue
        below = {}
        for row in rows:
            below.setdefault(row[2], []).append(row)

        def read(parent, deep=0):
            inside = []
            for number, kind, _p, title, url, _g in below.get(parent, []) if deep < DEEP else []:
                if kind == 1 and (one := link(title, url)):
                    inside.append(one)
                elif kind == 2 and (more := read(number, deep + 1)):
                    inside.append({"title": str(title or "")[:500], "children": more})
            return inside
        names = {"toolbar_____": "Bookmarks bar", "menu________": "Bookmarks menu", "unfiled_____": "Other bookmarks", "mobile______": "Phone"}
        for row in rows:
            if row[5] in names and (inside := read(row[0])):
                found.append({"title": names[row[5]], "children": inside})
    return found


def count(nodes):
    return sum(count(n["children"]) if "children" in n else 1 for n in nodes)


def main(folders):
    print(json.dumps([firefox(f) if Path(f).name == "Profiles" else chrome(f) for f in folders]))


if __name__ == "__main__":
    main(sys.argv[1:])
