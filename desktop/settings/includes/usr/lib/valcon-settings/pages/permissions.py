"""What each app from Flathub may reach. The switches are flatpak's own overrides and the answers given to its questions."""
import configparser
import pathlib
import re
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFileDialog

from pages.apps import DATA, entry
from system import Failed, call, has, run
from widgets import Page, Row, Switch, button

PLACES = (DATA[0] / "flatpak", pathlib.Path("/var/lib/flatpak"))
APP = re.compile(r"[A-Za-z_][\w-]*(\.[\w-]+)+", re.ASCII)
STORE = ("org.freedesktop.impl.portal.PermissionStore", "/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore")
OUTSIDE = "org.freedesktop.Flatpak"
FOLDERS = {"host": "all your files", "home": "your home folder", "~": "your home folder", "xdg-desktop": "Desktop", "xdg-documents": "Documents",
           "xdg-download": "Downloads", "xdg-music": "Music", "xdg-pictures": "Pictures", "xdg-public-share": "Public", "xdg-videos": "Videos",
           "xdg-templates": "Templates", "xdg-config": "the settings of all programs", "xdg-data": "the data of all programs",
           "/media": "USB disks", "/run/media": "USB disks", "/mnt": "other disks"}
SWITCHES = (("network", "Internet", "", "the internet"), ("files", "Your files", "", ""),
            ("devices", "Every device", "Cameras, USB sticks and all others.", "every device"),
            ("sound", "Sound and microphone", "One switch for both.", "sound and microphone"),
            ("outside", "Programs outside the app", "It can start any program as you, so the other switches hold little back.", "other programs"))
# What an app asks for while it runs: table, name in it, title, and the answers for on and off
QUESTIONS = (("devices", "camera", "Camera", ("yes",), ("no",)), ("location", "location", "Location", ("EXACT", "0"), ("NONE", "0")),
             ("screenshot", "screenshot", "Take screenshots", ("yes",), ("no",)),
             ("background", "background", "Run in the background", ("yes",), ("no",)))


def reach(text):
    """What flatpak's description of an app allows. Folders keep the ":ro" of those that it can only read."""
    file = configparser.RawConfigParser(strict=False, delimiters=("=",))
    file.optionxform = str
    file.read_string(text)
    allowed = lambda key: [v for v in file.get("Context", key, fallback="").split(";") if v and not v.startswith("!")]     # noqa: E731
    files = dict((path, mode) for path, _, mode in (f.partition(":") for f in allowed("filesystems")))
    sockets = allowed("sockets")
    talk = file.get("Session Bus Policy", OUTSIDE, fallback="none")
    # Pieces of other programs' folders, such as the color scheme, are no files of the user's.
    mine = {path: mode for path, mode in files.items() if path in FOLDERS or path.startswith(("~/", "/")) and not path.startswith("/run/") or
            path.split("/")[0] in FOLDERS and not path.startswith(("xdg-config/", "xdg-data/"))}
    return {"network": "network" in allowed("shared"), "devices": "all" in allowed("devices"), "files": mine,
            "sound": "pulseaudio" in sockets or "xdg-run/pipewire-0" in files, "outside": "session-bus" in sockets or talk in ("talk", "own")}


def words(files):
    """The folders in words, the widest alone."""
    for wide in ("host", "home", "~"):
        if wide in files:
            return FOLDERS[wide]
    named = set()
    for path in files:
        first, _, rest = path.partition("/")
        named.add(FOLDERS.get(path) or (f"{FOLDERS[first]}/{rest}" if first in FOLDERS and first != "~" else path))
    named = sorted(named, key=lambda name: (name.startswith("~/."), name.lower()))     # what programs keep comes last
    return ", ".join(named[:5]) + (" and more" if len(named) > 5 else "")


def summary(now):
    parts = [short for kind, _title, _note, short in SWITCHES if short and now[kind]]
    if now["files"]:
        parts.insert(0, words(now["files"]))
    said = ", ".join(parts)
    return said[:1].upper() + said[1:] if said else "Nothing outside its own space"


def flags(kind, on, maker):
    """The options of "flatpak override" that turn one thing off, or back to what the maker of the app asked for."""
    if kind == "network":
        return ["--share=network" if on else "--unshare=network"]
    if kind == "devices":
        return ["--device=all"] if on else ["--nodevice=all", "--device=dri"]     # it still needs the graphics card
    if kind == "sound":
        return ["--socket=pulseaudio"] if on else ["--nosocket=pulseaudio", "--nofilesystem=xdg-run/pipewire-0"]
    if kind == "outside":
        return [f"--talk-name={OUTSIDE}"] if on else [f"--no-talk-name={OUTSIDE}", "--nosocket=session-bus"]
    return [f"--filesystem={path}{':' + mode if mode else ''}" if on else f"--nofilesystem={path}" for path, mode in maker["files"].items()]


def override(app, *options):
    run("flatpak", "override", "--user", *options, app)


def answers():
    """{app: {name: on}} of what the user answered when an app asked for the camera and others."""
    found = {}
    for table, name, _title, _on, off in QUESTIONS:
        try:
            given = call(*STORE, "Lookup", "ss", table, name)[0]
        except Failed:
            continue    # nobody asked yet
        for app, said in given.items():
            found.setdefault(app, {})[name] = bool(said) and said[0] != off[0]
    return found


def answer(app, name, on):
    table, _name, _title, yes, no = next(q for q in QUESTIONS if q[1] == name)
    said = yes if on else no
    call(*STORE, "SetPermission", "sbssas", table, "true", name, app, len(said), *said)


def installed():
    """[{id, name, maker, now, changed}] of the installed apps, by name."""
    found = {}
    for place in PLACES:
        for path in place.glob("app/*/current/active/metadata"):
            if APP.fullmatch(app := path.parents[2].name):
                found.setdefault(app, (place, path))

    def look(item):
        app, (place, path) = item
        try:
            maker, now = reach(path.read_text()), reach(run("flatpak", "info", "--user" if place == PLACES[0] else "--system", "--show-permissions", app))
        except (OSError, configparser.Error, Failed):
            return None     # removed in this moment
        own = PLACES[0] / "overrides" / app
        return {"id": app, "name": entry(place / f"exports/share/applications/{app}.desktop").get("Name", app), "maker": maker, "now": now,
                "changed": own.exists() and own.stat().st_size > 0}
    with ThreadPoolExecutor(8) as pool:
        return sorted(filter(None, pool.map(look, found.items())), key=lambda a: a["name"].lower())


class Permissions(Page):
    name, title, icon, again = "permissions", "App permissions", "security-high-symbolic", 0
    also = ("app-permissions", "flatpak")
    note = "What each app from Flathub can reach."
    words = "privacy sandbox camera microphone internet network files location access flatpak"
    more = (("kcm_flatpak", "Every permission of every app"),)

    def build(self):
        self.apps = self.card()
        self.open = self.shown = None

    def load(self):
        if not has("flatpak"):
            return None
        apps, given = installed(), answers()
        return [{**app, "answers": given.get(app["id"], {})} for app in apps]

    def show_state(self, apps):
        if (apps, self.open) == self.shown:
            return
        self.shown = apps, self.open
        rows = []
        for app in apps:
            is_open = app["id"] == self.open
            rows.append(Row(app["name"], summary(app["now"]), button("Close" if is_open else "Change", lambda a=app["id"], o=is_open: self.unfold(apps, None if o else a)),
                            words=app["id"], icon=app["id"] if QIcon.hasThemeIcon(app["id"]) else "application-x-executable"))
            if is_open:
                for row in self.details(app):
                    row.line.setContentsMargins(38, 11, 0, 11)
                    rows.append(row)
        if not rows:
            rows.append(Row("No apps from Flathub are installed", "Those that you install in Matjon, the store, show up here."))
        rows.append(Row("Apps from Debian", "They are not listed, because they can reach everything that you can."))
        self.apps.replace_rows(rows)

    def unfold(self, apps, app):
        self.open = app
        self.show_state(apps)

    def change(self, app, action):
        self.do(action, lambda _: self.tell(app))

    def tell(self, app):
        if app["id"] in run("flatpak", "ps", "--columns=application", check=False).split():
            self.say(f"{app['name']} is open. Close it and open it again for this to count.")

    def details(self, app):
        name, maker, now = app["id"], app["maker"], app["now"]
        for kind, title, note, _short in SWITCHES:
            if not maker[kind] and (kind == "files" or not now[kind]):
                continue    # it never asked for this
            on = any(path in now["files"] for path in maker["files"]) if kind == "files" else now[kind]
            if kind == "files":
                note = f"It can {'read' if set(maker['files'].values()) == {'ro'} else 'read and change'} {words(maker['files'])}." if on else \
                       "Only the files that you open or save in it."
            switch = Switch(title)
            switch.show_value(on)
            switch.chosen.connect(lambda on, k=kind: self.change(app, lambda: override(name, *flags(k, on, maker))))
            yield Row(title, note, switch)
        for _table, key, title, _yes, _no in QUESTIONS:
            if key in app["answers"] and not (key == "camera" and now["devices"]):
                switch = Switch(title)
                switch.show_value(app["answers"][key])
                switch.chosen.connect(lambda on, k=key: self.change(app, lambda: answer(name, k, on)))
                yield Row(title, "", switch)
        for path in now["files"]:
            if path not in maker["files"]:
                yield Row(FOLDERS.get(path, path), "You allowed this.", button("Remove", lambda p=path: self.change(app, lambda: override(name, f"--nofilesystem={p}"))))
        yield Row("Another folder", "Let the app use one more of your folders.", button("Choose", lambda: self.add_folder(app)))
        if app["changed"]:
            yield Row("As its maker set it", "Undo your changes to this app.", button("Reset", lambda: self.change(app, lambda: override(name, "--reset"))))

    def add_folder(self, app):
        folder = QFileDialog.getExistingDirectory(self, f"A folder for {app['name']}", str(pathlib.Path.home()))
        if re.search(r"[:;\\]", folder):
            self.say("The name of this folder holds a sign that can't be used here, such as a colon. Rename it or choose another one.")
        elif folder:
            self.change(app, lambda: override(app["id"], f"--filesystem={folder}"))
