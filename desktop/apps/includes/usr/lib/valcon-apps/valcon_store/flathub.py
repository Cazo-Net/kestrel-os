"""Flathub apps, through flatpak's own library. Everything goes in the user's home, without a password.
An app whose makers have a place of their own comes from there, with: install --from THEIR.flatpakrepo APP

Runs as a separate program for each job, so that the window stays fast and a job can be stopped.
Prints one JSON object per line: progress, then done or error.
"""
import configparser
import http.client
import json
import os
import pathlib
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import gi

gi.require_version("Flatpak", "1.0")
from gi.repository import Flatpak, Gio, GLib

from . import catalog, ratings

REPO = "/usr/share/valcon-store/flathub.flatpakrepo"  # has Flathub's key, so its files are checked from the first one on
# An app, or a part that adds something to the graphics of apps, such as a frame limit.
REF = re.compile(r"(app/[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+|runtime/org\.freedesktop\.Platform\.VulkanLayer\.[A-Za-z0-9_-]+)/x86_64/[A-Za-z0-9._-]+")


def say(**what):
    print(json.dumps(what), flush=True)


def connect(source=None):
    """The user's own Flatpak folder, with Flathub and with this source, if one is given."""
    home = Flatpak.Installation.new_user(None)
    known = {r.get_name() for r in home.list_remotes(None)}
    for file in (os.environ.get("VALCON_STORE_REPO", REPO), *([source] if source else [])):
        name = pathlib.Path(source).stem if file == source else "flathub"
        if name not in known:
            with open(file, "rb") as f:
                home.add_remote(Flatpak.Remote.new_from_file(name, GLib.Bytes.new(f.read())), True, None)
    return home


def reachable():
    """Whether Flathub answers. Flatpak's own errors don't tell: without a network it says that an app doesn't exist."""
    try:
        with urllib.request.urlopen("https://dl.flathub.org/repo/config", timeout=8):
            return True
    except urllib.error.HTTPError:
        return True
    except (OSError, http.client.HTTPException):
        return False


class Watch(threading.Thread):
    """Says when a download stands still because the internet is gone. Flatpak waits for it without a word, and goes on by itself."""
    PATIENCE = 15  # seconds, and as many again before Flathub is asked once more

    def __init__(self):
        super().__init__(daemon=True)
        self.moved, self.over = time.monotonic(), threading.Event()

    def run(self):
        waiting, asked = False, -self.PATIENCE
        while not self.over.wait(self.PATIENCE / 15):
            still = time.monotonic() - self.moved > self.PATIENCE
            if still and not waiting and time.monotonic() - asked > self.PATIENCE:
                gone, asked = not reachable(), time.monotonic()
                waiting = gone and time.monotonic() - self.moved > self.PATIENCE and not self.over.is_set()
                if waiting:
                    say(waiting=True)
            elif waiting and not still:
                waiting = False
                say(waiting=False)


def run(home, stop, fill):
    """Do what fill adds to a transaction, and report progress by the amount to download. Returns how many steps it took."""
    t = Flatpak.Transaction.new_for_installation(home, stop)
    t.set_no_interaction(True)
    t.add_default_dependency_sources()
    state = {"done": 0, "total": 1, "last": -1, "worked": 0}
    failures, watch = [], Watch()

    def ready(t):
        state["total"] = sum(max(o.get_download_size(), 1) for o in t.get_operations())
        return True

    def step(_t, op, progress):
        size = max(op.get_download_size(), 1)

        def changed(p):
            watch.moved = time.monotonic()
            percent = min(99, int(100 * (state["done"] + size * p.get_progress() / 100) / state["total"]))
            if percent > state["last"]:
                state["last"] = percent
                say(percent=percent, bytes=state["total"])
        progress.set_update_frequency(200)
        progress.connect("changed", changed)

    def finished(_t, op, _commit, _result):
        state["done"] += max(op.get_download_size(), 1)
        state["worked"] += 1

    def failed(_t, op, error, _details):
        # The Python binding loses the flag that says whether this matters, so decide afterwards:
        # a missing translation doesn't, and an app whose runtime failed fails too.
        failures.append((op.get_ref(), error.message))
        return True

    t.connect("ready", ready)
    t.connect("new-operation", step)
    t.connect("operation-done", finished)
    t.connect("operation-error", failed)
    watch.start()
    try:
        fill(t)
        t.run(stop)
    except GLib.Error as e:
        if not e.matches(Flatpak.Error.quark(), Flatpak.Error.ALREADY_INSTALLED):
            raise
    finally:
        watch.over.set()
    if failures and (not state["worked"] or any(ref.startswith("app/") for ref, _ in failures)):
        raise OSError(failures[0][1])
    return state["worked"]


def running(name):
    """Whether this app is open. Flatpak's own tool says so, because its library crashes Python with that question."""
    told = subprocess.run(["/usr/bin/flatpak", "ps", "--columns=application"], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL)
    return name in told.stdout.split()


def close(name):
    """End an app before it is removed. Without its files it could only crash, and flatpak would trip over what is still in use."""
    subprocess.run(["/usr/bin/flatpak", "kill", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    until = time.monotonic() + 10
    while running(name) and time.monotonic() < until:
        time.sleep(.1)


def command(name):
    """How the app's own menu entry starts it, which is not always what "flatpak run" does by itself."""
    plain = ["/usr/bin/flatpak", "run", name]
    c = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    try:
        c.read(catalog.FLATPAK / f"exports/share/applications/{name}.desktop", encoding="utf-8")
        words = shlex.split(c.get("Desktop Entry", "Exec", fallback=""))
    except (configparser.Error, ValueError):
        return plain
    words = [w for w in words if not re.fullmatch("%[a-zA-Z]|@@u?", w)]
    return words if words[:2] == plain[:2] and name in words else plain


# Keeps the first messages of an app, and lets all later ones go. It lives as long as the app: without a reader, the app would stand still or end.
READER = ["/bin/sh", "-c", "head -c 65536; exec cat >/dev/null"]


def launch(name, patience=10):
    """Start an app, and watch its first seconds. Returns why it didn't start, or nothing. It runs on without the store."""
    for _ in range(4):
        with tempfile.TemporaryFile() as told:
            reader = subprocess.Popen(READER, stdin=subprocess.PIPE, stdout=told, stderr=subprocess.DEVNULL, start_new_session=True)
            app = subprocess.Popen(command(name), stdout=subprocess.DEVNULL, stderr=reader.stdin, stdin=subprocess.DEVNULL, start_new_session=True, cwd=pathlib.Path.home())
            reader.stdin.close()
            try:
                code = app.wait(patience)
            except subprocess.TimeoutExpired:
                return ""
            try:
                reader.wait(1)  # until it has read everything
            except subprocess.TimeoutExpired:
                pass  # something that the app started still has the line open
            told.seek(0)
            lines = told.read().decode(errors="replace").strip().splitlines()
        if not code:
            return ""  # another window of it was open, and took over
        if not any("merge-dirs" in line for line in lines):
            break
        time.sleep(.3)  # Debian's flatpak gives up when another app starts at the same moment (flatpak issue 6783)
    return next((line.removeprefix("error: ") for line in reversed(lines) if line.startswith("error: ")), "It ended right after the start.")


def permissions(text):
    """What an app may reach outside its own space, from its metadata. Returns [[is it broad, words]]."""
    c = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    c.optionxform = str
    c.read_string(text)
    has = lambda key, section="Context": {v for v in c.get(section, key, fallback="").split(";") if v and not v.startswith("!")}
    files = {f.removesuffix(":ro").removesuffix(":create"): f.endswith(":ro") for f in has("filesystems")}
    bus = set(c["Session Bus Policy"]) if c.has_section("Session Bus Policy") else set()
    found = []
    if "org.freedesktop.Flatpak" in bus:
        found.append([True, "Can run any program outside its sandbox"])
    if "host" in files:
        found.append([True, "Can read all your files" if files["host"] else "Can read and change all your files"])
    elif "home" in files or "~" in files:
        read = files.get("home", files.get("~"))
        found.append([True, "Can read your home folder" if read else "Can read and change your home folder"])
    elif mine := sorted(f.removeprefix("xdg-") for f in files if f.startswith(("xdg-", "~/", "/")) and not f.startswith(("xdg-run", "xdg-config", "xdg-data", "xdg-cache"))):
        found.append([False, "Can use some of your folders: " + ", ".join(mine[:6])])
    if "x11" in has("sockets"):
        found.append([True, "Uses the older window system, where such apps can watch each other"])
    if "network" in has("shared"):
        found.append([False, "Can use the network"])
    if "all" in has("devices"):
        found.append([True, "Can use every device, such as cameras and USB sticks"])
    if "pulseaudio" in has("sockets"):
        found.append([False, "Can play sound and use the microphone"])
    return found or [[False, "Has no special access"]]


def main(argv):
    stop = Gio.Cancellable()
    signal.signal(signal.SIGTERM, lambda *_: stop.cancel())
    job, refs, source = argv[0], argv[1:], None
    closing = refs[:1] == ["--close"]
    refs = refs[closing:]
    if refs[:1] == ["--from"]:  # Valcon's own file about another place, with that place's key
        source, refs = refs[1], refs[2:]
    try:
        if any(not REF.fullmatch(r) for r in refs):
            raise ValueError("This is not the name of an app on Flathub")
        if job == "launch":
            signal.signal(signal.SIGTERM, signal.SIG_DFL)  # the store closes; the app stays
            if why := launch(refs[0].split("/")[1]):
                raise ValueError(why)
            say(done=True)
            return 0
        home = connect(source)
        if job == "refresh":
            home.update_appstream_full_sync("flathub", "x86_64", None, stop)
            changed = catalog.refresh()
            try:
                ratings.refresh()
            except (OSError, ValueError, http.client.HTTPException):
                pass  # the store works without them, and tries again tomorrow
            say(done=True, changed=changed)
        elif job == "install":
            place = pathlib.Path(source).stem if source else "flathub"
            run(home, stop, lambda t: [t.add_install(place, r, None) for r in refs])
            for r in map(Flatpak.Ref.parse, refs):  # flatpak says "already installed" too when an old removal stopped halfway
                home.get_installed_ref(r.get_kind(), r.get_name(), r.get_arch(), r.get_branch(), None)
            say(done=True)
        elif job == "remove":
            if open_ones := [n for r in refs if running(n := r.split("/")[1])]:
                if not closing:
                    say(error="It is still open. What you haven't saved in it is lost when it is closed.", open=True)
                    return 1
                for n in open_ones:
                    close(n)
            run(home, stop, lambda t: [t.add_uninstall(r) for r in refs])
            unused = [r.format_ref() for r in home.list_unused_refs(None, stop)]
            if unused:
                run(home, stop, lambda t: [t.add_uninstall(r) for r in unused])
            say(done=True)
        elif job == "updates":
            found = home.list_installed_refs_for_update(stop)
            if not found and home.list_installed_refs(stop) and not reachable():
                raise OSError("Flathub can't be reached")  # flatpak finds nothing then, which isn't "up to date"
            say(done=True, updates=[r.format_ref() for r in found])
        elif job == "update":
            every = [r.format_ref() for r in home.list_installed_refs_for_update(stop)]
            if not run(home, stop, lambda t: [t.add_update(r, None, None) for r in refs or every]) and not reachable():
                raise OSError("Flathub can't be reached")
            say(done=True)
        elif job == "about":
            ref = Flatpak.Ref.parse(refs[0])
            remote = home.fetch_remote_ref_sync("flathub", ref.get_kind(), ref.get_name(), ref.get_arch(), ref.get_branch(), stop)
            say(done=True, download=remote.get_download_size(), installed=remote.get_installed_size(),
                permissions=permissions(remote.get_metadata().get_data().decode()), old=remote.get_eol() or "")
        else:
            raise ValueError(f"Unknown job: {job}")
    except (GLib.Error, OSError, ValueError) as e:
        if stop.is_cancelled():
            say(stopped=True)
        else:
            offline = {} if job == "remove" or isinstance(e, ValueError) or reachable() else {"offline": True}
            say(error=getattr(e, "message", None) or str(e), **offline)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
