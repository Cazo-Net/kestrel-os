"""The user's AppImages: unpack one, run it, put it into the Start menu, and take it away again.

Each has a folder of its own in ~/.local/share/valcon-linux/apps. "app" is the unpacked program, "home" and "tmp" belong to it while it
runs, and all three are hostile, so nothing here follows a path in them. "app.json" beside them is what Valcon knows about it.
"""
import base64
import contextlib
import fcntl
import html
import json
import os
import pathlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

from valcon_apps.addon import Problem
from valcon_windows.apps import clean, png
from valcon_windows.look import key as key_of

from . import look, seal

DATA = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share")
PLACE = DATA / "valcon-linux"
APPS, MENU = PLACE / "apps", DATA / "applications"
FILES = pathlib.Path.home() / "Apps"
PACKAGES = PLACE / "packages.json"
DPKG = pathlib.Path("/var/lib/dpkg/info")
KEY = re.compile(r"[0-9a-f]{24}")
SETTLED = 8        # seconds after which a program counts as one that works
FACTS = 1 << 20    # its name and its icon take less


class App:
    def __init__(self, key):
        if not KEY.fullmatch(key):
            raise Problem("There is no such app.")
        self.key, self.place, self.known = key, APPS / key, {}
        self.icon, self.entry = self.place / "icon.png", MENU / f"valcon-linux-{key}.desktop"
        with contextlib.suppress(OSError, ValueError):
            self.known = json.loads((self.place / "app.json").read_text())

    @property
    def name(self):
        return self.known.get("name") or "App"

    def save(self, **changes):
        self.known.update(changes)
        new = self.place / "app.json.new"
        new.write_text(json.dumps(self.known, indent=1))
        new.replace(self.place / "app.json")

    def show(self):
        """Its place in the Start menu. The name is the program's own, so it is cut down to what is harmless."""
        MENU.mkdir(parents=True, exist_ok=True)
        name = self.name.replace("\\", "\\\\")   # in these files a backslash starts a special sign
        self.entry.write_text(f"[Desktop Entry]\nType=Application\nName={name}\nComment=A program from a file\nTryExec=/usr/bin/valcon-linux-app\n"
                              f"Exec=/usr/bin/valcon-linux-app start {self.key}\nIcon={self.icon if self.icon.exists() else 'application-x-executable'}\n"
                              "Categories=Utility;\nStartupNotify=true\n")

    @contextlib.contextmanager
    def use(self, alone=False):
        """Hold the app while it runs. alone: nobody else may have it open, and None is given if somebody does."""
        seal.folder(self.place)
        with (self.place / "lock").open("w") as lock:
            try:
                fcntl.flock(lock, (fcntl.LOCK_EX if alone else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            except BlockingIOError:
                yield None
                return
            yield lock

    def remove(self):
        with self.use(alone=True) as mine:
            if not mine:
                raise Problem(f"{self.name} is open. Close it first.")
            self.entry.unlink(missing_ok=True)
            delete(self.place)


def delete(place):
    """Delete a folder in which a program may have closed folders to everyone, itself included."""
    for folder, folders, _files in os.walk(place):
        for name in folders:
            path = os.path.join(folder, name)
            if not os.path.islink(path):
                os.chmod(path, 0o700)
    shutil.rmtree(place, ignore_errors=True)
    if place.exists():
        raise Problem("Some of its files could not be deleted.")


def apps():
    found = [App(place.name) for place in APPS.glob("*") if KEY.fullmatch(place.name)]
    return sorted((app for app in found if app.known.get("worked")), key=lambda app: app.name.lower())


def of_file(path):
    return App(key_of(path))


def opens_at_once(path):
    """True if this file ran before, so that a double click opens it."""
    try:
        facts = look.look(path)
        return facts.get("run") == "appimage" and "stop" not in facts and bool(of_file(path).known.get("worked"))
    except (OSError, ValueError, Problem):
        return False


def tell(title, text=""):
    """Say something on the desktop. Its text is HTML, so names in it are made harmless. Whoever started this may end its children with it."""
    print(title, text, sep="\n", file=sys.stderr)
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        subprocess.run(["notify-send", "--app-name=Valcon Store", "--icon=valcon-store", "--", title, html.escape(text)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)


def unpack(app, path):
    """Let the AppImage unpack itself behind the seal. That needs no FUSE, and it starts faster from then on."""
    if (app.place / "app").exists():
        return
    if shutil.disk_usage(app.place).free < 5 * os.path.getsize(path) + 10**8:
        raise Problem("There is not enough room on the disk for this app.")
    with tempfile.TemporaryDirectory(dir=app.place, prefix="new-", ignore_cleanup_errors=True) as new:
        # A copy, because the user's own file may not be marked as a program, and nothing should change it. On Btrfs it takes no room.
        if subprocess.run(["cp", "--reflink=auto", "--", path, f"{new}/file"]).returncode or look.look(f"{new}/file") != {"run": "appimage"}:
            raise Problem("This file could not be read.")
        os.chmod(f"{new}/file", 0o700)
        with contextlib.suppress(subprocess.TimeoutExpired):
            seal.start(seal.command(new, [f"{seal.APP}/file", "--appimage-extract"], writable=True),
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).wait(600)
        os.unlink(f"{new}/file")
        if not (os.path.isdir(f"{new}/squashfs-root") and os.path.lexists(f"{new}/squashfs-root/AppRun")):
            raise Problem("This AppImage could not be unpacked. Is the download complete?")
        name = clean(re.sub(r"[._-]+(x86_64|amd64|linux|appimage)\b", "", path.stem, flags=re.I).replace("_", " "))
        app.save(**{"name": name or "App", **facts(app, new)})
        os.chmod(new, 0o700)
        os.rename(new, app.place / "app")
        os.mkdir(new)   # for the end of this block


def facts(app, folder):
    """The name and the icon that the program gives itself, as the seal tells them."""
    found = {}
    with contextlib.suppress(OSError, ValueError, TypeError, AttributeError, subprocess.TimeoutExpired):
        with seal.start(seal.command(folder, ["/usr/bin/python3", "-I", seal.INSIDE, "facts"]), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL) as sealed:
            late = threading.Timer(60, sealed.kill)
            late.start()
            said = sealed.stdout.read(FACTS).splitlines()
            late.cancel()
            sealed.kill()
        for line in said[:2]:
            word = json.loads(line)
            if name := clean(word.get("name") or ""):
                found = {"name": name}
            if len(pixels := base64.b64decode(word.get("icon") or "")) == 128 * 128 * 4:
                app.icon.write_bytes(png(pixels, 128))
    return found


class Door:
    """Where the program asks for a web page. It opens in the user's browser: only http and https, and not many in a row."""

    def __init__(self, place):
        self.path, self.last, self.line = place / f"door-{os.getpid()}", 0, socket.socket(socket.AF_UNIX)
        self.path.unlink(missing_ok=True)
        self.line.bind(str(self.path))
        self.line.listen()
        threading.Thread(target=self.answer, daemon=True).start()

    def answer(self):
        while True:
            try:
                knock, _ = self.line.accept()
            except OSError:
                return
            with knock, contextlib.suppress(OSError):
                knock.settimeout(5)
                link = knock.recv(4000).decode("ascii", "replace")
                if time.monotonic() - self.last > 1 and re.fullmatch(r"https?://[!-~]+", link):
                    self.last = time.monotonic()
                    subprocess.Popen(["xdg-open", link], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def close(self):
        self.line.close()
        self.path.unlink(missing_ok=True)


def open_file(path, everything=None):
    """Run an AppImage. everything: without the seal, so that it can use the user's own files. None: as the last time."""
    path = pathlib.Path(path).resolve()
    known = look.look(path)
    if known.get("run") != "appimage" or "stop" in known:
        raise Problem(known.get("stop") or "This is not an AppImage.")
    app = of_file(path)
    everything = app.known.get("everything", False) if everything is None else everything
    with app.use(alone=True) as mine:
        if mine:
            for rest in app.place.glob("new-*"):   # the computer went off while one was unpacked
                delete(rest)
            unpack(app, path)
            app.save(everything=everything)
        elif app.known.get("everything", False) != everything:
            raise Problem(f"{app.name} is already open in another way. Close it first.")
    return run(app)


def start(key):
    app = App(key)
    if not app.known.get("worked"):
        raise Problem("This app is not here any more. Open its file again.")
    return run(app)


def run(app):
    everything = app.known.get("everything")
    with app.use(alone=True) as mine:
        if mine and (app.place / "tmp").exists():   # sockets of a run that is over make some programs wait for it
            delete(app.place / "tmp")
    with app.use() as mine:
        if not mine:
            raise Problem(f"{app.name} is just being removed or prepared. Try again in a moment.")
        door = None
        if everything:
            root = app.place / "app/squashfs-root"
            process = subprocess.Popen([root / "AppRun"], env={**os.environ, "APPDIR": str(root)}, cwd=pathlib.Path.home(), stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
        else:
            door = Door(app.place)
            command = seal.command(app.place / "app", [f"{seal.APP}/squashfs-root/AppRun"], seal.folder(app.place / "home"), seal.folder(app.place / "tmp"),
                                   seal.folder(FILES), door.path)
            process = seal.start(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        said = []

        def listen():
            for line in iter(lambda: process.stderr.readline(4096), b""):
                if len(said) < 400:
                    said.append(line)
        threading.Thread(target=listen, daemon=True).start()
        try:
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(SETTLED)
            if process.returncode in (None, 0, -signal.SIGTERM):
                if not app.known.get("worked"):
                    app.save(worked=True, missing="")
                app.show()
                process.wait()
                return 0
        finally:
            if door:
                door.close()
    time.sleep(.2)
    missing = re.search(rb"([\w.+-]+): cannot open shared object file", b"".join(said))
    missing = clean(missing[1].decode()) if missing else ""
    app.save(missing=missing)
    if not app.known.get("worked"):   # it takes no room, but what was learned about it stays
        for part in ("app", "home", "tmp"):
            if (app.place / part).exists():
                delete(app.place / part)
    tell(f"{app.name} did not start", f"It needs {missing}, which is not here. Open the file again to see what helps." if missing else
         "It stopped with an error. Open the file again to see what else can be done.")
    return 1


def packages():
    """The .deb files that the user has installed from a file and that are still here: name, and its entry in the Start menu if it has one."""
    found = {}
    with contextlib.suppress(OSError, ValueError, TypeError):
        for name in json.loads(PACKAGES.read_text()):
            files = next((file for file in (DPKG / f"{name}.list", DPKG / f"{name}:amd64.list") if file.exists()), None)
            if files and re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", name):
                entries = [line for line in files.read_text().splitlines() if re.fullmatch(r"/usr/share/applications/[^/]+\.desktop", line)]
                found[name] = pathlib.Path(entries[0]) if entries else None
    return found


def remember(package):
    seal.folder(PLACE)
    new = PACKAGES.with_suffix(".new")
    new.write_text(json.dumps(sorted({package, *packages()})))
    new.replace(PACKAGES)
