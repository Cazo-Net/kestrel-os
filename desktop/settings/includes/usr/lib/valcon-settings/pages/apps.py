"""Which program opens what, and what starts with the desktop."""
import configparser
import os
import pathlib
from concurrent.futures import ThreadPoolExecutor

from system import open_app, read, run, write
from widgets import Choice, Page, Row, Switch, button

HOME = pathlib.Path.home()
CONFIG = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
OWN = pathlib.Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
DATA = [OWN, *(place / "exports/share" for place in (OWN / "flatpak", pathlib.Path("/var/lib/flatpak"))),   # apps from Flathub
        pathlib.Path("/usr/local/share"), pathlib.Path("/usr/share")]
# Title, the types that one choice covers, and the category that keeps odd candidates out of the list.
KINDS = (("Web browser", ("x-scheme-handler/https", "x-scheme-handler/http", "text/html"), "WebBrowser"),
         ("Email", ("x-scheme-handler/mailto",), "Email"),
         ("File manager", ("inode/directory",), "FileManager"),
         ("Text editor", ("text/plain",), "TextEditor"),
         ("Pictures", ("image/png", "image/jpeg", "image/gif", "image/webp"), None),
         ("PDF documents", ("application/pdf",), None),
         ("Video", ("video/mp4", "video/x-matroska", "video/webm"), None),
         ("Music", ("audio/mpeg", "audio/flac", "audio/ogg"), None))


def entry(path):
    file = configparser.RawConfigParser(strict=False, interpolation=None, delimiters=("=",))
    file.optionxform = str
    try:
        file.read(path, encoding="utf-8")
        return dict(file["Desktop Entry"])
    except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
        return {}


def programs():
    """Installed programs as {file name: entry}; the user's own come first."""
    found = {}
    for folder in DATA:
        for path in sorted((folder / "applications").glob("*.desktop")):
            found.setdefault(path.name, entry(path))
    return {name: details for name, details in found.items() if details.get("Type") == "Application" and details.get("Hidden") != "true"}


def fits(name, details, types, category):
    if name.startswith("valcon-webmail-"):
        return category == "Email"
    if category:
        return category in details.get("Categories", "").split(";") and details.get("NoDisplay") != "true"
    return types[0] in details.get("MimeType", "").split(";") and details.get("NoDisplay") != "true"


def set_default(types, program):
    run("xdg-mime", "default", program, *types)


def terminals(installed):
    return [(name, d["Name"]) for name, d in installed.items() if "TerminalEmulator" in d.get("Categories", "")]


def starting():
    """[(file name, name, on)] of what starts with the desktop and is not part of it."""
    found = {}
    for folder in (CONFIG / "autostart", pathlib.Path("/etc/xdg/autostart")):
        for path in sorted(folder.glob("*.desktop")):
            found.setdefault(path.name, (path, entry(path)))
    shown = []
    for name, (path, details) in found.items():
        only, never = details.get("OnlyShowIn", ""), details.get("NotShowIn", "")
        part = details.get("X-KDE-autostart-phase") or details.get("X-KDE-autostart-condition") or "KDE" in never or (only and "KDE" not in only)
        if path.is_relative_to(CONFIG) or not part and details.get("NoDisplay") != "true":
            shown.append((name, details.get("Name", name), details.get("Hidden") != "true"))
    return shown


def set_starting(name, on):
    """The user's own copy of the file overrides the system's one."""
    own = CONFIG / "autostart" / name
    system = pathlib.Path("/etc/xdg/autostart") / name
    if not own.exists():
        own.parent.mkdir(parents=True, exist_ok=True)
        own.write_text(system.read_text())
    write(str(own), "Desktop Entry", "Hidden", not on)


class Apps(Page):
    name, title, icon, again = "apps", "Apps", "view-grid-symbolic", 0
    also = ("default-apps", "startup-apps")
    note = "What opens your files and links, and what starts by itself."
    words = "default applications programs browser email startup autostart installed"
    more = (("kcm_filetypes", "Every file type"), ("kcm_componentchooser", "More default programs"), ("kcm_autostart", "Add programs and scripts to the start"),
            ("kcm_solid_actions", "When a device is connected"), ("kcm_plasmasearch", "What the launcher searches"),
            ("kcm_krunnersettings", "Search window"), ("kcmspellchecking", "Spelling"), ("kcm_desktoppaths", "Folders for downloads and documents"))

    def build(self):
        card = self.card("Default programs")
        self.defaults = []
        for title, types, category in KINDS:
            row = card.row(title, "", Choice(), words="default open with gmail outlook webmail" if category == "Email" else "default open with")
            row.control.chosen.connect(lambda v, t=types: self.do(lambda: set_default(t, v)))
            self.defaults.append((row, types, category))
        self.terminal = card.row("Terminal", "", Choice(), words="default console shell")
        self.terminal.control.chosen.connect(lambda v: self.do(lambda: self.set_terminal(v)))
        self.start = self.card("Start with the desktop")
        card = self.card()
        card.row("Add or remove apps", "Your apps are under Updates in the store. Open one to remove it.", button("Open", lambda: self.do(lambda: open_app("valcon-store"))), words="uninstall programs install store features")
        card.row("Edit the launcher", "Rename, move or hide programs.", button("Open", lambda: self.do(lambda: open_app("kmenuedit"))), words="start menu", advanced=True)

    def set_terminal(self, name):
        write("kdeglobals", "General", "TerminalService", name)
        write("kdeglobals", "General", "TerminalApplication", self.installed[name]["Exec"].split()[0])

    def load(self):
        installed = programs()
        with ThreadPoolExecutor() as pool:
            now = list(pool.map(lambda kind: run("xdg-mime", "query", "default", kind[1][0], check=False), KINDS))
        return {"programs": installed, "now": now,
                "terminal": read("kdeglobals", "General", "TerminalService", default="org.kde.konsole.desktop"), "start": starting()}

    def show_state(self, state):
        self.installed = state["programs"]
        for (row, types, category), now in zip(self.defaults, state["now"]):
            options = [(name, d.get("Name", name)) for name, d in self.installed.items() if fits(name, d, types, category)]
            row.control.set_options(sorted(options, key=lambda option: option[1].lower()))
            row.control.show_value(now or None, self.installed.get(now, {}).get("Name", now))
            row.set_available(options)
        self.terminal.control.set_options(terminals(self.installed))
        self.terminal.control.show_value(state["terminal"])
        rows = []
        for name, title, on in state["start"]:
            switch = Switch(title)
            switch.show_value(on)
            switch.chosen.connect(lambda on, n=name: self.do(lambda: set_starting(n, on)))
            rows.append(Row(title, "", switch, icon="player-play"))
        self.start.replace_rows(rows or [Row("Nothing extra starts with the desktop", "Add programs under More options.")])
