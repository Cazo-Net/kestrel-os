"""Reads the state of the computer from the kernel. Nothing here needs special rights or changes anything."""
import contextlib
import ipaddress
import os
import pwd
import re
import struct
import time
from collections import defaultdict
from pathlib import Path

import psutil

CORES = psutil.cpu_count() or 1
TEMPORARY = ("/tmp/", "/var/tmp/", "/dev/shm/", "/run/user/")
SESSION = {"systemd", "dbus-daemon", "dbus-broker", "dbus-broker-launch", "kwin_wayland", "kwin_wayland_wrapper", "plasmashell", "Xwayland",
           "startplasma-wayland", "ksmserver", "plasma_session", "pipewire", "wireplumber", "kded6"}
OF_THE_USER = re.compile(r"/app-(?!dbus-)[^/]*(?<!@autostart\.service)(/|$)|/session-[^/]*\.scope$").search   # control groups of what the user started
LANGUAGE = re.compile(r"/usr/bin/(python|perl|ruby|bash|dash|node)[\d.]*$").match   # programs that run scripts


def size(n, each=""):
    """Bytes in words, in steps of 1000 as disks and networks are sold."""
    for unit in ("B", "kB", "MB", "GB"):
        if n < 999.5:
            break
        n /= 1000
    else:
        unit = "TB"
    return f"{n:.0f} {unit}{each}" if unit == "B" or n >= 99.95 else f"{n:.1f} {unit}{each}"


def user(uid):
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


class Load:
    """The load of the whole computer since the last look."""

    def __init__(self, system="/sys"):
        self.system = Path(system)
        self.last, self.hardware = None, set()   # hardware: the kinds of which there was some
        psutil.cpu_percent()
        self.read()

    def real(self, kind, name):
        """Whether this is hardware. Encrypted disks and VPNs sit on top of it and would count twice."""
        return (self.system / kind / name / "device").exists()

    def counted(self, kind, names):
        """Those that are hardware. A container has none, and there all count, but not while the only network card is unplugged."""
        found = {n for n in names if self.real(kind, n)}
        if found:
            self.hardware.add(kind)
        return found if kind in self.hardware else set(names) - {"lo"}

    def total(self, counters, kind, first, second):
        cards = self.counted(kind, counters)
        return tuple(sum(getattr(counters[c], what) for c in cards) for what in (first, second))

    def read(self):
        """Percent of the processor and memory in use, and bytes a second received, sent, read and written."""
        now = time.monotonic()
        counts = (*self.total(psutil.net_io_counters(pernic=True) or {}, "class/net", "bytes_recv", "bytes_sent"),
                  *self.total(psutil.disk_io_counters(perdisk=True) or {}, "block", "read_bytes", "write_bytes"))
        before, self.last = self.last, (now, counts)
        # A counter goes back when a network card is unplugged.
        rates = [max(0, (b - a) / max(.001, now - before[0])) for a, b in zip(before[1], counts)] if before else [0] * 4
        return psutil.cpu_percent(), psutil.virtual_memory(), *rates


def temperature():
    """The processor's temperature in °C, or None where the computer does not tell, as in a virtual machine."""
    try:
        found = psutil.sensors_temperatures()
    except (OSError, AttributeError):
        return None
    for chip in ("coretemp", "k10temp", "zenpower", "cpu_thermal"):
        if found.get(chip):
            return max(t.current for t in found[chip])
    return None


def storage():
    """Mounted disks as (place, free, total). Free is what programs can use: some file systems keep a part for the system."""
    found, seen = [], set()
    places = [(p.mountpoint, p.device) for p in psutil.disk_partitions() if p.fstype not in ("squashfs", "iso9660", "udf")]
    if not any(place == "/" for place, _ in places):
        places.insert(0, ("/", "/"))   # a live system, whose files are in memory
    for place, device in places:
        if device in seen:
            continue
        seen.add(device)
        try:
            u = psutil.disk_usage(place)
        except OSError:
            continue
        if u.total:
            found.append((place, u.free, u.total))
    return found


# Programs

def unit(text):
    """The app that a process belongs to, from its control group. Plasma gives each app one of its own."""
    path = text.strip().rpartition("::")[2]
    last = next((p for p in reversed(path.split("/")) if p.endswith((".scope", ".service"))), "")
    if not last:
        return ""
    m = re.match(r"app-(?:flatpak-|dbus-)?(.+?)(?:@[^@]*\.service|-\d+\.scope|\.service)$", last)
    if m:
        return re.sub(r"(?:\\x[0-9a-f]{2})+", lambda h: bytes.fromhex(h[0].replace("\\x", "")).decode(errors="replace"), m[1])
    return "" if last.startswith(("session-", "user@", "init.")) else last


class Apps:
    """Names and icons of installed apps, and what services say about themselves, from their own files."""

    FOLDERS = (Path.home() / ".local/share/applications", Path("/usr/local/share/applications"), Path("/usr/share/applications"),
               Path("/var/lib/flatpak/exports/share/applications"))
    SERVICES = (Path("/etc/systemd/system"), Path("/usr/lib/systemd/system"), Path("/usr/lib/systemd/user"))

    def __init__(self):
        self.known = {}

    def read(self, unit, folders, *keys):
        """The values of some keys in the first part of a unit's file."""
        found = self.known.get(unit)
        if found is None:
            found = ("",) * len(keys)
            for folder in folders if unit and "/" not in unit else ():
                try:
                    text = (folder / unit).read_text(errors="replace").split("\n[", 1)[0]
                except (OSError, ValueError):
                    continue   # any program can make a control group, also with a name that no file can have
                found = tuple(m[1].strip() if (m := re.search(rf"^{key}=(.+)$", text, re.M)) else "" for key in keys)
                break
            self.known[unit] = found
        return found

    def find(self, unit):
        return self.read(f"{unit}.desktop", self.FOLDERS, "Name", "Icon", "Categories")[:2]

    def is_terminal(self, unit):
        return "TerminalEmulator" in self.read(f"{unit}.desktop", self.FOLDERS, "Name", "Icon", "Categories")[2]

    def is_browser(self, unit):
        return "WebBrowser" in self.read(f"{unit}.desktop", self.FOLDERS, "Name", "Icon", "Categories")[2].split(";")

    def about(self, service):
        return self.read(re.sub(r"@.*\.", "@.", service), self.SERVICES, "Description")[0]


class Process:
    """One running process, as of the last look.

    Only the program file is certain, and only if the process sees the same disk as we do. A program
    can choose its name and its command line itself.
    """

    __slots__ = ("path", "pid", "parent", "name", "uid", "started", "exe", "command", "unit", "resident", "cpu", "kernel", "mine",
                 "terminal", "by_user", "is_game", "_name", "_stack", "_ticks", "_when", "_part", "_weighed", "_game")

    @property
    def memory(self):
        """Its memory in bytes. Once weigh() has looked, what several processes share counts for each of them in part."""
        return self.resident if self._part is None else round(self.resident * self._part)

    @property
    def script(self):
        """The script that it says it runs, if it gives the full path."""
        found = script_in(self.command) if LANGUAGE(self.exe) else ""
        return os.path.normpath(found) if found.startswith("/") else ""

    @property
    def elsewhere(self):
        """Whether its program file is not the one that has this path here, as in a container."""
        if not self.exe or self.exe.endswith(" (deleted)"):
            return False
        try:
            return not os.path.samefile(f"{self.path}/exe", self.exe)
        except OSError:
            return os.path.lexists(f"{self.path}/exe")   # not if it has just ended

    @property
    def session(self):
        """Whether the desktop needs it, or it says so and hides its program file, as KWin does."""
        return self.name in SESSION and (not self.exe or self.exe.startswith("/usr/") and not self.elsewhere)

    def notes(self, listening=False):
        """What is unusual about it, as facts. None of them proves anything."""
        found = []
        if self.elsewhere:
            found.append("It has its own view of the disk, as in a container. Its program file is not the one that has this path here.")
        if self.mine and not self.exe and self.command:
            found.append("It does not let other programs look into it, so its program file is unknown. Programs that hold passwords do this, and so does malware.")
        if self.exe.endswith(" (deleted)"):
            found.append("Its program file was deleted or replaced after it started. That is normal after an update; start it again to use the new version.")
        if self.exe.startswith(TEMPORARY):
            found.append("It runs from a temporary folder. Installed programs don't.")
        if self.exe and self.command[:1] and self.command[0].startswith("["):
            found.append("It gives itself the name of a kernel process, but it is an ordinary program. Malware does this to hide.")
        if listening:
            found.append("It accepts connections from other computers, unless the firewall blocks them.")
        return found


def script_in(command):
    """The file that a language runs, as the command line has it."""
    for word in command[1:]:
        if not word.startswith("-"):
            return word
        if re.match(r"-[a-zA-Z]*[cme]$", word):
            break   # the program itself, or the name of a module, and not a file
    return ""


def nice_name(name, command, exe=""):
    """The kernel cuts names at 15 characters, and scripts run under the name of their language."""
    if not command:
        return name
    first = os.path.basename(command[0].split(" ")[0]).lstrip("-") or name
    if len(name) == 15 and first.startswith(name):
        name = first
    if re.match(r"(python|perl|ruby|bash|sh|node)[\d.]*$", name) and (not exe or LANGUAGE(exe)):
        return os.path.basename(script_in(command)) or name
    return name


def game_number(command):
    """Steam's number for the game that a process starts, or nothing. Steam starts every game through a program named reaper."""
    if command and os.path.basename(command[0]) == "reaper" and "SteamLaunch" in command[1:3]:
        return next((w[6:] for w in command if re.fullmatch(r"AppId=\d+", w)), "")
    return ""


def game_name(command):
    """The game's name, going by its folder. Tools that it needs, such as Proton, come before it on the command line."""
    folders = [m[1] for word in command if (m := re.search(r"/steamapps/common/([^/]+)/", word))]
    return folders[-1] if folders else f"Steam game {game_number(command)}"


def small_file(path):
    """The text of a file in /proc, with fewer calls to the kernel than open() makes. This runs every second for every process."""
    file = os.open(path, os.O_RDONLY)
    try:
        return os.read(file, 4096).decode(errors="replace")
    finally:
        os.close(file)


def program_file(path):
    """What a process runs. Empty where the kernel does not tell: for those of others, and for those that hide it."""
    try:
        return os.readlink(f"{path}/exe")
    except OSError:
        return ""


class Programs:
    """All processes. look() is cheap for those that were there before."""

    def __init__(self, root="/proc"):
        self.root, self.all, self.room = Path(root), {}, 1000
        self.tick = os.sysconf("SC_CLK_TCK")
        self.page = os.sysconf("SC_PAGE_SIZE")
        self.me = os.getuid()

    def look(self):
        now, found = time.monotonic(), {}
        for entry in os.scandir(self.root):
            if not entry.name.isdigit():
                continue
            try:
                p, rest = self.see(entry.path)
            except (OSError, ValueError, IndexError):
                continue   # it ended while we looked
            ticks = int(rest[11]) + int(rest[12])
            p.cpu = 0.0 if p._when is None else max(0.0, (ticks - p._ticks) / self.tick / max(.001, now - p._when) / CORES * 100)
            p._ticks, p._when, p.resident = ticks, now, int(rest[21]) * self.page
            found[p.pid] = p
        self.all, self.room = found, 2 * len(found) + 1000
        return found

    def find(self, pid):
        """One process as it is now, also if it started after the last look. None if it has ended."""
        if len(self.all) > self.room:   # nobody looks at all of them while only the traffic is shown, which can be for days
            self.all = {n: p for n, p in self.all.items() if os.path.exists(p.path)}
            self.room = 2 * len(self.all) + 1000
        try:
            self.all[pid], _ = self.see(f"{self.root}/{pid}")
        except (OSError, ValueError, IndexError):
            return None
        return self.all[pid]

    def see(self, path):
        """A process, and the values in its stat file. It is a new object once it runs another program."""
        text = small_file(f"{path}/stat")
        at = text.rindex(")")
        name, rest = text[text.index("(") + 1:at], text[at + 2:].split()
        p = self.all.get(int(os.path.basename(path)))
        if p is None or p.started != int(rest[19]):
            p = self.meet(path, name, rest)
        elif p.mine and (p._stack != rest[25] or p.exe != program_file(path)):   # exec keeps the number and the start time
            old, p = p, self.meet(path, name, rest)
            p._ticks, p._when = old._ticks, old._when
        elif p._name != name and not p.is_game:
            p._name, p.name = name, nice_name(name, p.command, p.exe)
        return p, rest

    def meet(self, path, name, rest):
        p = Process()
        p.path, p.pid, p.parent, p.started = path, int(os.path.basename(path)), int(rest[1]), int(rest[19])
        p._name, p._stack = name, rest[25]     # the stack starts at another place each time a program starts
        p._ticks, p._when, p.cpu, p.resident = int(rest[11]) + int(rest[12]), None, 0.0, 0
        p._part, p._weighed, p._game = None, None, None
        p.terminal = rest[4] != "0"
        p.uid = os.stat(path).st_uid
        p.mine = p.uid == self.me
        p.kernel = p.pid == 2 or p.parent == 2
        p.command, p.unit, p.exe, p.by_user = [], "", "", False
        if not p.kernel:
            with open(f"{path}/cmdline", "rb") as f:
                p.command = [c.decode(errors="replace") for c in f.read(100_000).rstrip(b"\0").split(b"\0") if c]
            p.exe = program_file(path)
            with contextlib.suppress(OSError):
                group = small_file(f"{path}/cgroup")
                p.unit, p.by_user = unit(group), bool(OF_THE_USER(group.rstrip()))
        p.is_game = game_number(p.command)
        p.name = game_name(p.command) if p.is_game else nice_name(name, p.command, p.exe)
        return p

    def began(self, p):
        """When it started, by the clock as it is now, which can have been set since."""
        return time.time() - time.clock_gettime(time.CLOCK_BOOTTIME) + p.started / self.tick

    def weigh(self, processes):
        """Find out which part of their memory counts for each process, as what they share would count several times.

        The kernel needs some milliseconds for a big program. So this stops early, and goes on at
        the next call with those that were not looked at for longest.
        """
        start = time.monotonic()
        for p in sorted((p for p in processes if p.mine), key=lambda p: p._weighed or (0, 0)):
            if p._weighed and start - p._weighed[0] < 30 and abs(p.resident - p._weighed[1]) <= p._weighed[1] / 20:
                continue
            if time.monotonic() - start > (.01 if p._weighed else .1):
                break
            p._weighed = start, p.resident
            with contextlib.suppress(OSError):   # it hides this, or has ended
                found = re.search(r"^Pss: +(\d+) kB", small_file(f"{p.path}/smaps_rollup"), re.M)
                if found and p.resident:
                    p._part = min(1, int(found[1]) * 1024 / p.resident)

    def game(self, p):
        """The process that started the Steam game which this one belongs to, or None. Everything that a game starts stays below it."""
        if p._game is None:
            p._game, above, seen = 0, p, set()
            while above and above.pid > 1 and above.pid not in seen:
                if above.is_game:
                    p._game = above.pid
                    break
                seen.add(above.pid)
                above = self.all.get(above.parent) or self.find(above.parent)
        return self.all.get(p._game)

    def groups(self, everything=False):
        """Processes by app: a list of (key, the main process, all of them)."""
        found = defaultdict(list)
        for p in list(self.all.values()):
            if everything or p.mine:
                start = self.game(p) if p.mine else None
                found[("kernel",) if p.kernel else (p.uid, start.pid) if start else (p.uid, p.unit) if p.unit else (p.uid, p.pid)].append(p)
        result = []
        for key, group in found.items():
            pids = {p.pid for p in group}
            main = min(group, key=lambda p: (p.parent in pids, p.started, p.pid))
            result.append((key, main, sorted(group, key=lambda p: p.pid)))
        return result


# Connections

STATES = {1: "Connected", 2: "Connecting", 3: "Connecting", 4: "Closing", 5: "Closing", 6: "Closing", 7: "Closed", 8: "Closing", 9: "Closing",
          10: "Waiting", 11: "Closing"}


class Socket:
    __slots__ = ("kind", "local", "port", "remote", "remote_port", "state", "uid", "inode", "pid", "name")

    @property
    def open_to_network(self):
        """Whether other computers can start talking to it, as far as the program is concerned."""
        if self.remote or self.local.is_loopback:
            return False
        return self.state == "Waiting" if self.kind == "TCP" else self.port < FIRST_OWN_PORT


def first_own_port(path="/proc/sys/net/ipv4/ip_local_port_range"):
    """Ports from here on are given to programs that only want answers."""
    try:
        return int(Path(path).read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return 32768


FIRST_OWN_PORT = first_own_port()


def where(text):
    """An address and port as /proc/net writes them."""
    address, port = text.split(":")
    raw = b"".join(struct.pack("=I", int(address[i:i + 8], 16)) for i in range(0, len(address), 8))
    ip = ipaddress.ip_address(raw)
    return getattr(ip, "ipv4_mapped", None) or ip, int(port, 16)


def sockets(root="/proc", owners=True):
    """Every network socket of this computer. Those of other users have no program, only the user."""
    found = []
    for kind in ("tcp", "tcp6", "udp", "udp6"):
        try:
            rows = (Path(root) / "net" / kind).read_text().splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            part = row.split()
            try:
                s = Socket()
                s.kind = kind[:3].upper()
                s.local, s.port = where(part[1])
                s.remote, s.remote_port = where(part[2])
                if not s.remote_port:
                    s.remote = None
                state = int(part[3], 16)
                s.state = STATES.get(state, "") if s.kind == "TCP" else "Connected" if s.remote else "Open"
                s.uid, s.inode, s.pid, s.name = int(part[7]), part[9], None, ""
            except (ValueError, IndexError):
                continue
            if s.state not in ("Closing", "Closed"):
                found.append(s)
    if not owners:
        return found
    pids, wanted = {}, {s.inode for s in found}
    for entry in os.scandir(root):
        if not entry.name.isdigit():
            continue
        try:
            for fd in os.scandir(f"{entry.path}/fd"):
                link = ""
                with contextlib.suppress(OSError):   # closed by now, but the others are still there
                    link = os.readlink(fd.path)
                if link.startswith("socket:[") and link[8:-1] in wanted:
                    pids.setdefault(link[8:-1], int(entry.name))
        except OSError:
            continue
    for s in found:
        s.pid = pids.get(s.inode)
    return found
