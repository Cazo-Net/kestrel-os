"""What takes time, away from the window: worker.main("look" or "copy"). It speaks the lines that valcon_apps.job reads, and ends with "@ " and JSON."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from valcon_apps import sandbox

from . import bookmarks, files, firefox


def read_bookmarks(user):
    """[{title, children}] with one folder for each browser that has bookmarks."""
    places = bookmarks.places(user)
    if not places:
        return []
    here = os.path.abspath(bookmarks.__file__)
    try:
        done = subprocess.run(sandbox.wrap(["/usr/bin/python3", "-I", here, *(f for _n, f in places)], show=[f for _n, f in places]),
                              capture_output=True, text=True, timeout=300)
        found = json.loads(done.stdout)
        return [{"title": f"{name} on Windows", "children": inside} for (name, _f), inside in zip(places, found, strict=True) if inside]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def look(order):
    """What this person has: the size of each kind of file, and the bookmarks of each browser."""
    user = order["user"]
    kinds = {}
    for name, pairs in files.sources(user).items():
        kinds[name] = files.measure(pairs)
    marks = read_bookmarks(user)
    return {"kinds": {n: k for n, k in kinds.items() if k["count"] or k["linked"] or k["unreadable"]}, "free": files.free(),
            "bookmarks": {b["title"]: bookmarks.count(b["children"]) for b in marks}}


def copy(order):
    total, done, last = max(1, order["size"]), 0, 0
    result = {"copied": 0, "there": 0, "linked": 0, "unreadable": 0, "failed": []}

    def moved(size):
        nonlocal done, last
        done += size
        if time.monotonic() - last > .2:
            last = time.monotonic()
            print(f"%% {min(1, done / total):.4f} {done}", flush=True)
    for name, pairs in files.sources(order["user"]).items():
        if name in order["kinds"]:
            print(f"== {name}", flush=True)
            for key, value in files.copy(pairs, moved).items():
                result[key] += value
    result["failed"] = [str(Path(f).name) for f in result["failed"][:20]] + [""] * max(0, len(result["failed"]) - 20)
    if order["bookmarks"]:
        print("== Bookmarks", flush=True)
        try:
            result["bookmarks"] = firefox.put([b for b in read_bookmarks(order["user"]) if b["title"] in order["bookmarks"]])
        except firefox.FirefoxError as e:
            result["firefox"] = str(e)
    return result


def main(what):
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))  # so that a copy that was begun is taken away
    order = json.load(sys.stdin)
    try:
        answer = {"look": look, "copy": copy}[what](order)
        if files.gone(order["user"]):  # each folder then counts as one thing that can't be read, whatever was in it
            answer = {"error": "The disk was disconnected before everything was read. Connect it again. What is copied already is not copied again."}
    except OSError as e:
        answer = {"error": "Valcon's disk is full." if e.errno in (28, 122) else e.strerror or str(e)}
    print("@ " + json.dumps(answer), flush=True)
    return 0
