"""The user's programs for Windows: open one, remember how it runs, put it into the Start menu, and take it away again.

Each has a folder of its own in ~/.local/share/valcon-windows/apps: "home" belongs to the program and is hostile, so nothing here
opens a file in it. "app.json" beside it is what Valcon knows about the program.
"""
import atexit
import base64
import contextlib
import fcntl
import html
import json
import os
import pathlib
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

from valcon_apps.addon import Problem

from . import look, seal, support

APPS = support.PLACE / "apps"
HOME = pathlib.Path.home()
FILES = HOME / "Windows"
LEARNED = support.PLACE / "learned.json"
MENU = support.PLACE.parent / "applications"
MOST = 500
WAYS = ("Windows 10", "Windows 7", "Windows XP", "Windows 10 without 3D")
# Folders where all kinds of files lie together, and those that hold a client's files or secrets.
MIXED = ("Desktop", "Documents", "Downloads", "Music", "Pictures", "Public", "Templates", "Videos", "Windows")
CLOSED = ("engagements", "Vaults")


def learned():
    """How programs ran, by their names. So the next version of a program starts right the first time."""
    try:
        return {str(name): way for name, way in json.loads(LEARNED.read_text()).items() if way in WAYS}
    except (OSError, ValueError, AttributeError):
        return {}


def learn(name, way):
    known = learned()
    if name and known.get(name, WAYS[0]) != way:
        new = LEARNED.with_suffix(f".{os.getpid()}")
        new.write_text(json.dumps(known | {name: way}, indent=1))
        new.replace(LEARNED)


def clean(text, limit=60):
    """A name that a program gave itself, for people to read."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())[:limit].strip()


class App:
    def __init__(self, key):
        if not re.fullmatch(r"[0-9a-f]{24}", key):
            raise Problem("There is no such app.")
        self.key, self.place = key, APPS / key
        self.home, self.note = self.place / "home", self.place / "app.json"
        self.known = {}
        with contextlib.suppress(OSError, ValueError):
            self.known = json.loads(self.note.read_text())

    @property
    def name(self):
        """What its Start menu entry says, or the name of its file."""
        programs = self.known.get("programs", [])
        return programs[0]["name"] if programs else self.known.get("name", "App")

    def save(self, **changes):
        self.known.update(changes)
        new = self.note.with_suffix(".new")
        new.write_text(json.dumps(self.known, indent=1))
        new.replace(self.note)

    def icon(self, number):
        return self.place / f"{number}.png"

    def entry(self, number):
        return MENU / f"valcon-windows-{self.key}-{number}.desktop"

    def make(self, base):
        """Its own small Windows. On Valcon's disk (Btrfs) a copy takes no room until something in it changes."""
        if self.home.exists():
            return
        self.place.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryDirectory(dir=self.place, prefix="new-") as new:
            if subprocess.run(["cp", "--archive", "--reflink=auto", "--", base / "home", f"{new}/home"]).returncode:
                raise Problem("There is not enough room on the disk for this app.")
            os.rename(f"{new}/home", self.home)

    def got_programs(self, programs):
        """An installer has added programs. Their names and pictures come from it, so they are cut down to what is harmless."""
        kept = []
        for program in programs[:40] if isinstance(programs, list) else []:
            name, path = clean(program["name"]), str(program["path"])
            if name and len(path) < 1000:
                kept.append({"name": name, "path": path, "way": next((p.get("way") for p in self.known.get("programs", []) if p["path"] == path), None)})
                pixels = base64.b64decode(program.get("icon") or "")
                if len(pixels) == 128 * 128 * 4:
                    self.icon(len(kept) - 1).write_bytes(png(pixels, 128))
                else:
                    self.icon(len(kept) - 1).unlink(missing_ok=True)
        self.save(programs=kept)
        self.show()

    def show(self):
        MENU.mkdir(parents=True, exist_ok=True)
        wanted = {}
        for number, program in enumerate(self.known.get("programs", [])):
            icon = self.icon(number)
            # In these files a backslash starts a special sign. TryExec hides the entry on a Valcon that went back to before it had this.
            wanted[self.entry(number)] = ("[Desktop Entry]\nType=Application\nName={}\nComment=A program for Windows\n"
                                          "TryExec=/usr/bin/valcon-windows\nExec=/usr/bin/valcon-windows start {} {}\n"
                                          "Icon={}\nCategories=Utility;\nKeywords=windows;\nStartupNotify=true\n").format(
                                              program["name"].replace("\\", "\\\\"), self.key, number, icon if icon.exists() else "application-x-executable")
        for old in MENU.glob(f"valcon-windows-{self.key}-*.desktop"):
            if old not in wanted:
                old.unlink()
        for entry, text in wanted.items():
            entry.write_text(text)

    def remove(self):
        ask(self, "stop")
        for entry in MENU.glob(f"valcon-windows-{self.key}-*.desktop"):
            entry.unlink(missing_ok=True)
        for closed in self.place.glob("changes/work/*"):   # the kernel's own folder there has no rights at all
            closed.chmod(0o700)
        for _ in range(20):
            shutil.rmtree(self.place, ignore_errors=True)
            if not self.place.exists():
                return
            time.sleep(.25)   # its last program is still ending
        raise Problem("Some of its files could not be deleted.")


def png(pixels, width):
    """Write plain RGBA pixels as a PNG picture."""
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + pixels[at:at + width * 4] for at in range(0, len(pixels), width * 4))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">2I5B", width, len(pixels) // width // 4, 8, 6, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b"")


def apps():
    found = [App(place.name) for place in APPS.glob("*") if re.fullmatch(r"[0-9a-f]{24}", place.name)]
    return sorted((app for app in found if app.known.get("worked")), key=lambda app: app.name.lower())


def of_file(path):
    """The app that this file belongs to. A newer installer may have been used to update an app that was here before."""
    key = look.key(path)
    return next((app for app in apps() if key in app.known.get("files", [])), None) or App(key)


def older(path):
    """An installed app that this installer seems to be another version of, by the name that both give themselves."""
    name, mine = look.product(path), of_file(path)
    return next((app for app in apps() if name and app.key != mine.key and app.known.get("programs") and app.known.get("product") == name), None)


def named_folders():
    """The user's folders for downloads and such, which have other names in other languages. Their list is a small file of xdg-user-dirs."""
    try:
        text = (HOME / ".config/user-dirs.dirs").read_text("utf-8", "replace")
    except OSError:
        return set()
    return {(HOME / name).resolve() for name in re.findall(r'^XDG_\w+_DIR="\$HOME/([^"\n]+)"', text, re.M)}


def may_show_folder(path):
    """True if a program may see the folder that it lies in, once the user says so. Never one with all kinds of files, or a client's."""
    folder = pathlib.Path(path).resolve().parent
    if folder in named_folders():
        return False
    for base in (HOME.resolve(), pathlib.Path("/run/media") / HOME.name, pathlib.Path("/media") / HOME.name):
        if folder.is_relative_to(base):
            parts = folder.relative_to(base).parts
            return bool(parts) and not any(part.startswith(".") for part in parts) and (
                len(parts) > 1 if base != HOME.resolve() else parts[0] not in CLOSED and (len(parts) > 1 or parts[0] not in MIXED))
    return False


def opens_at_once(path):
    """True if this file ran before, so that a double click opens it. An installer that did its work is not run again unasked."""
    try:
        facts = look.look(path)
        if not facts or "stop" in facts or not support.ready():
            return False
        known = of_file(path).known
        return bool(known.get("worked") and not known.get("programs") and known.get("folder") in (None, str(pathlib.Path(path).resolve().parent)))
    except (OSError, ValueError, Problem):
        return False


def door(app):
    return pathlib.Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / f"valcon-windows-{app.key}"


def ask(app, order):
    """Hand an order to the one that runs this app now. True if it took it, None if nothing runs."""
    with socket.socket(socket.AF_UNIX) as line:
        line.settimeout(5)
        try:
            line.connect(str(door(app)))
            line.sendall(json.dumps(order).encode() + b"\n")
            answer = line.recv(2)
        except OSError:
            return None
    if answer == b"no":
        raise Problem(f"{app.name} is already open from another place. Close it first.")
    return True if answer else None


told = []


def tell(title, text="", icon="valcon-store"):
    """Say something on the desktop. Its text is HTML, so names in it are made harmless."""
    print(title, text, sep="\n", file=sys.stderr)
    told.append(subprocess.Popen(["notify-send", "--app-name=Windows apps", f"--icon={icon}", "--", title, html.escape(text)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True))


@atexit.register
def finish_telling():
    """Whatever started this process may end its children with it, so the last message gets a moment to arrive. Without a desktop it never would."""
    end = time.monotonic() + 10
    for message in told:
        with contextlib.suppress(subprocess.TimeoutExpired):
            message.wait(max(0, end - time.monotonic()))


def open_file(path, folder=False, into=None):
    """Run the program in this file. With folder it sees everything that lies beside it. into is the key of an app that it updates."""
    from valcon_apps import way   # here, because it needs this file
    if of := way.client(path):
        raise Problem(f"It belongs to the client {clean(of.name)}. Open it in the client's workspace.")
    path = pathlib.Path(path).resolve()
    facts, base = look.look(path), support.ready()
    if not facts or "stop" in facts:
        raise Problem(facts.get("stop") or "This is not a program for Windows.")
    if not base:
        raise Problem("Get Windows support in Valcon Store first.")
    app, key, product = App(into) if into else of_file(path), look.key(path), look.product(path)
    if into and not app.known.get("programs"):
        raise Problem("The app to update is not here any more.")
    folder = folder or app.known.get("folder") == str(path.parent)
    if folder and not may_show_folder(path):
        raise Problem("Programs for Windows can't see this folder, because other files lie there too. Move the program into a folder of its own.")
    return run(app, {"path": f"{seal.FOLDER if folder else seal.FILE}/{path.name}", "way": app.known.get("way") or learned().get(product),
                     "console": facts.get("console")}, base,
               {"name": app.known.get("name") or clean(path.stem), "product": product, "files": [*(k for k in app.known.get("files", []) if k != key), key][-20:]},
               path, path.parent if folder else None)


def start(key, number):
    """Run a program that an installer has put here."""
    app = App(key)
    base, programs = support.ready(), app.known.get("programs", [])
    if not base or not 0 <= number < len(programs):
        raise Problem("This app is not here any more. Open its installer again.")
    way = programs[number].get("way") or learned().get(look.same_name(programs[number]["name"]))
    return run(app, {"path": programs[number]["path"], "way": way, "program": number}, base)


def run(app, order, base, facts=None, file=None, folder=None):
    if ask(app, order):
        return 0
    app.make(base)
    with (app.place / "lock").open("w") as lock:
        for _ in range(20):   # two clicks in a row: one of them runs it, and the other one asks that one
            with contextlib.suppress(BlockingIOError):
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            if ask(app, order):
                return 0
            time.sleep(.25)
        else:
            raise Problem(f"{app.name} is still closing. Try again in a moment.")
        if facts:
            app.save(**facts)
        FILES.mkdir(exist_ok=True)
        while order:
            order = look_after(app, order, base, file, folder)
        if not app.known.get("worked"):   # only what was learned about it stays
            shutil.rmtree(app.home, ignore_errors=True)
        return 0


def look_after(app, order, base, file, folder):
    """Keep the seal open while the app runs, and write down what comes out of it. Returns an order that came when it was closing."""
    waiting = []
    changes = app.place / "changes" if folder and not on_overlay(app.place) else None
    command = seal.command(base, app.home, seal.INSIDE, FILES, file, folder, changes, screen=True, net=support.net())
    place, opened = door(app), order["path"]
    place.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX) as knocks, seal.start(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as sealed:
        knocks.bind(str(place))
        knocks.listen()

        def pass_on(order):
            waiting.append(order)
            sealed.stdin.write(json.dumps(order).encode() + b"\n")
            sealed.stdin.flush()

        def answer():
            while True:
                try:
                    line, _ = knocks.accept()
                    with line:
                        line.settimeout(5)
                        order = json.loads(line.makefile().readline(1 << 16))
                        if order == "stop":
                            sealed.kill()
                        elif str(order["path"]).startswith("/") and order["path"] != opened:
                            line.sendall(b"no")
                            continue
                        else:
                            pass_on(order)
                        line.sendall(b"ok")
                except (ValueError, KeyError, TypeError):   # an order that makes no sense
                    continue
                except OSError:
                    if knocks.fileno() < 0 or sealed.poll() is not None:
                        return
        with contextlib.suppress(BrokenPipeError):
            pass_on(order)
        threading.Thread(target=answer, daemon=True).start()
        try:
            for n, line in enumerate(iter(lambda: sealed.stdout.readline(8 << 20), b"")):
                if n > MOST:   # nothing honest says so much
                    continue
                with contextlib.suppress(ValueError, KeyError, TypeError, AttributeError):   # whatever a program may have sent instead
                    word = json.loads(line)
                    if word["event"] == "took" and waiting:
                        waiting.pop(0)
                    elif word["event"] == "needs":
                        got = get_net(app, str(word["kind"]), int(word["version"]), word["late"])
                        sealed.stdin.write(json.dumps({"got": got}).encode() + b"\n")
                        sealed.stdin.flush()
                    else:
                        heard(app, word, file, folder)
            with contextlib.suppress(subprocess.TimeoutExpired):
                sealed.wait(5)
        finally:
            place.unlink(missing_ok=True)
            sealed.kill()
    if waiting and sealed.returncode > 0:   # the seal itself could not be made
        raise Problem("Something in Windows support is broken. Remove it in Valcon Store under My apps, and open the file again.")
    return waiting[0] if waiting and sealed.returncode == 0 else None


def get_net(app, kind, wanted, late):
    """A program needs .NET. True if that is here now. It is only ever the one that support.py names, whatever the program says."""
    if not (versions := support.net_missing(kind, wanted)):
        return False
    tell(f"Getting .NET for {app.name}", f"Microsoft's own, {support.NET_MB * len(versions)} MB. This is needed only once.")
    try:
        for version in versions:
            support.add_net(kind, version)
    except (Problem, OSError) as error:
        tell(".NET could not be fetched", f"{app.name} needs it. {error}")
        return False
    if late:
        tell(".NET is here", "Open the program again.")
    return True


def heard(app, word, file, folder):
    number, programs = word.get("program"), app.known.get("programs", [])
    mine = isinstance(number, int) and 0 <= number < len(programs)
    if word["event"] == "worked" and word["way"] in WAYS:
        if mine:
            programs[number]["way"] = word["way"]
            app.save(programs=programs)
            learn(look.same_name(programs[number]["name"]), word["way"])
        else:
            learn(app.known.get("product"), word["way"])
            app.save(worked=True, missing="", way=word["way"], file=str(file), folder=str(folder) if folder else None)
    elif word["event"] == "programs":
        before = {program["path"] for program in programs}
        app.got_programs(word["programs"])
        if new := [program["name"] for program in app.known["programs"] if program["path"] not in before]:
            tell(f"{new[0]} is ready", "You find it in the Start menu.", str(app.icon(0)) if app.icon(0).exists() else "valcon-store")
    elif word["event"] == "failed":
        name = programs[number]["name"] if mine else app.name
        missing = clean(word["missing"][0]) if word.get("missing") else ""
        if not mine:
            app.save(missing=missing)
        tell(f"{name} did not start", f"It needs {missing}, which is not here. Open the file again to see what helps." if missing and not mine else
             f"It needs {missing}, which is not here." if missing else "It also did not run the way older versions of Windows do it. Not every program for Windows runs here.")


def on_overlay(place):
    """True in a live session, whose disk can't hold a second layer."""
    return subprocess.run(["stat", "--file-system", "--format=%T", "--", place], capture_output=True, text=True).stdout.strip() == "overlayfs"


def remove_all():
    """Windows support and every program in it. The folder "Windows" with the user's own files stays."""
    for place in list(APPS.glob("*")):
        App(place.name).remove()
    shutil.rmtree(support.PLACE, ignore_errors=True)
    if support.PLACE.exists():
        raise Problem("Some files could not be deleted.")
