"""Find everything that belongs to an app, and end it. Needs neither Qt nor a display."""
import configparser
import locale
import os
import pathlib
import re
import signal
import subprocess
import time

HOME = pathlib.Path.home()
# Ending one of these ends the session, so they are never taken for a frozen app.
DESKTOP = {"kwin_wayland", "kwin_wayland_wrapper", "Xwayland", "plasmashell", "ksmserver", "kded6", "startplasma-wayland",
           "systemd", "(sd-pam)", "dbus-daemon", "pipewire", "wireplumber", "pipewire-pulse", "sddm-helper",
           "kscreenlocker_greet", "polkit-kde-authentication-agent-1", "kglobalacceld"}
# Steam in its sandbox has several of these units: for itself, for its own browser, and one for each Windows game.
STEAM = "app-flatpak-com.valvesoftware.Steam-"


def read(path):
    try:
        return pathlib.Path(path).read_text(errors="replace")
    except OSError:
        return ""


class Process:
    """A process as it was when this was made. started tells it from a later one with the same number."""

    def __init__(self, pid):
        self.pid = int(pid)
        line = read(f"/proc/{pid}/stat")
        if not line:
            raise ProcessLookupError(pid)
        self.name = line[line.index("(") + 1:line.rindex(")")]
        rest = line[line.rindex(")") + 2:].split()
        self.state, self.parent, self.group, self.terminal, self.started = rest[0], int(rest[1]), int(rest[2]), int(rest[4]), int(rest[19])
        self.uid = os.stat(f"/proc/{pid}").st_uid
        self.args = read(f"/proc/{pid}/cmdline").split("\0")[:-1]
        path = read(f"/proc/{pid}/cgroup").rpartition("::")[2].strip()
        # Only what the user's own service manager runs has a unit that it can end.
        inside = path.partition(f"/user@{os.getuid()}.service/")[2].split("/")
        self.slice = inside[0]
        self.unit = next((part for part in reversed(inside) if part.endswith((".service", ".scope"))), "")

    @property
    def alive(self):
        return self.state not in "ZX"


def processes():
    """All living processes of this user, by number."""
    found = {}
    for entry in os.scandir("/proc"):
        if entry.name.isdigit():
            try:
                p = Process(entry.name)
            except (OSError, ValueError, IndexError):
                continue
            if p.uid == os.getuid() and p.alive:
                found[p.pid] = p
    return found


def below(tops, everything):
    """These processes and all that they started, as long as the parents are still known."""
    found, more = {}, [everything[pid] for pid in tops if pid in everything]
    while more:
        p = more.pop()
        if p.pid not in found:
            found[p.pid] = p
            more += [c for c in everything.values() if c.parent == p.pid]
    return found


def is_helper(p):
    return "SteamLaunch" in p.args and p.args[0].endswith("/reaper")


def steam_game(p, everything):
    """Steam's helper above a game. All that the game starts stays below it, Windows helpers too. In its sandbox, a Windows game
    gets another sandbox that is not below it."""
    top = p
    seen = set()
    while p and p.pid not in seen:
        seen.add(p.pid)
        if is_helper(p):
            return p
        p = everything.get(p.parent)
    if top.unit.startswith(STEAM) and top.unit not in {q.unit for q in everything.values() if q.name in ("steam", "steamwebhelper")}:
        helpers = [q for q in everything.values() if is_helper(q)]
        return helpers[0] if len(helpers) == 1 else None
    return None


def windows_game(p, everything):
    """What waits for a Windows game without Steam, and the game's name in the menu. All that the game starts stays below it."""
    seen = set()
    while p and p.pid not in seen:
        seen.add(p.pid)
        if p.args[-4:-1] == ["/usr/bin/valcon-gaming", "play", "proton"]:
            return p, f"valcon-game-{p.args[-1]}"
        p = everything.get(p.parent)
    return None, ""


def unescape(text):
    """Undo systemd's escaping in unit names."""
    return re.sub(rb"\\x([0-9a-f]{2})", lambda m: bytes([int(m[1], 16)]), text.encode()).decode(errors="replace")


def desktop_file(unit):
    """The .desktop file that a unit was started from, or None."""
    m = re.fullmatch(r"app-(?:flatpak-|gnome-|KDE-)?(.+?)(?:@[^@]*|-[0-9]+)?\.(?:service|scope)", unit)
    if not m:
        return None
    name = unescape(m[1])
    if "/" in name:
        return None
    folders = [os.environ.get("XDG_DATA_HOME") or HOME / ".local/share",
               *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    return next((f for d in folders if (f := pathlib.Path(d, "applications", name + ".desktop")).is_file()), None)


def entry(file):
    """What a .desktop file says about its app."""
    parser = configparser.RawConfigParser(strict=False, interpolation=None, delimiters="=", comment_prefixes="#")
    parser.optionxform = str
    try:
        parser.read_string(pathlib.Path(file).read_text(errors="replace"))
        return dict(parser["Desktop Entry"])
    except (OSError, KeyError, configparser.Error):
        return {}


def title(file):
    """The app's name in the user's language."""
    try:
        locale.setlocale(locale.LC_MESSAGES, "")   # Python starts with English
    except locale.Error:
        pass
    e, language = entry(file), (locale.getlocale(locale.LC_MESSAGES)[0] or "").split(".")[0]
    return e.get(f"Name[{language}]") or e.get(f"Name[{language.split('_')[0]}]") or e.get("Name") or file.stem


class App:
    """What to end for one window, what to call it and how to open it again."""

    def __init__(self, pid):
        everything = processes()
        p = everything.get(pid)
        if not p:
            raise ProcessLookupError(pid)
        self.main, self.unit, self.top, self.again = p, "", (p.pid, p.started), None
        # Its processes are in units. In boxes, every process belongs to it.
        self.boxes, self.units = set(), {p.unit}
        words = [pathlib.Path(a).name for a in p.args if a and not a.startswith("-")]
        if len(words) > 1 and re.fullmatch(r"(python|perl|ruby|node|java|bash|sh)[0-9.]*", words[0]):
            words.pop(0)   # the script says more than what runs it
        self.name = words[0] if words else p.name
        if p.name in DESKTOP or not p.slice:
            raise PermissionError(self.name)
        game = steam_game(p, everything)
        file = desktop_file(p.unit)
        player, own = windows_game(p, everything)
        if player:
            # The window that started it can have started Steam too, and that stays.
            self.top = player.pid, player.started
            self.name = title(HOME / f".local/share/applications/{own}.desktop")
            self.again = ["/usr/bin/kstart", "--application", own]
        elif game:
            self.top = game.pid, game.started
            if p.unit != game.unit:
                self.boxes, self.units = {p.unit}, {p.unit, game.unit}
            number = next((a[6:] for a in game.args if re.fullmatch(r"AppId=[0-9]+", a)), "")
            steam = pathlib.Path(game.args[0]).parent.parent  # Debian's Steam has its own place for this folder
            m = re.search(r'"name"\s+"([^"]+)"', read(steam / f"steamapps/appmanifest_{number}.acf")) if number else None
            self.name = m[1] if m else "the game"
            if number:
                self.again = ["valcon-gaming", "steam" if "/.var/app/" in game.args[0] else "play", f"steam://rungameid/{number}"]
        elif p.terminal:
            # Started in a terminal: end the program, never the terminal or its shell.
            self.top = None
            self.group = p.group
        elif file and p.slice == "app.slice":
            self.unit, self.name, self.top = p.unit, title(file), None
            self.boxes = self.units = {q.unit for q in everything.values() if q.unit.startswith(STEAM)} if p.unit.startswith(STEAM) else {p.unit}
            self.again = ["/usr/bin/kstart", "--application", file.stem]
        elif p.slice == "session.slice" and p.unit != "dbus.service":
            raise PermissionError(self.name)

    def members(self):
        everything = processes()
        tops = [p.pid for p in everything.values() if p.unit in self.boxes]
        if self.top:
            pid, started = self.top
            tops += [pid] if pid in everything and everything[pid].started == started else []
        elif not self.boxes:
            tops = [p.pid for p in everything.values() if p.group == self.group and p.terminal == self.main.terminal]
        found = below(tops, everything)
        found.pop(os.getpid(), None)
        # What an app started in a unit of its own, such as another app, is not a part of it.
        return [p for p in found.values() if p.name not in DESKTOP and p.unit in self.units]

    def end(self, patience=2.0):
        """Ask everything to end, then force it. Returns what is still there after that."""
        known = {}

        def left():
            for p in self.members():
                known[p.pid, p.started] = p
            return [p for p in known.values() if alive(p)]

        top = self.top[0] if self.top else 0
        for p in left():
            send(p, signal.SIGTERM)
        until = time.monotonic() + patience
        while left() and time.monotonic() < until:
            time.sleep(.1)
        until = time.monotonic() + 5
        while (rest := left()) and time.monotonic() < until:
            # Steam's helper goes last: when it ends, Steam takes the game as over.
            for p in [p for p in rest if p.pid != top] or rest:
                send(p, signal.SIGKILL)
            time.sleep(.1)
        return rest


def alive(p):
    try:
        now = Process(p.pid)
    except (OSError, ValueError, IndexError):
        return False
    return now.started == p.started and now.alive


def send(p, number):
    """Signal exactly this process, never a new one that got its number."""
    try:
        fd = os.pidfd_open(p.pid)
    except OSError:
        return
    try:
        if alive(p):
            signal.pidfd_send_signal(fd, number)
    except OSError:
        pass
    finally:
        os.close(fd)


def open_again(command):
    """Start an app in a unit of its own, because this program's unit ends together with it."""
    subprocess.run(["systemd-run", "--user", "--quiet", "--collect", "--slice=app.slice", "--property=ExitType=cgroup", "--", *command],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
