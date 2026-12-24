"""Runs behind the seal, next to the program for Windows, and starts it. What it says is believed no more than the program itself.

    inside.py prepare     make the small Windows that each program gets a copy of
    inside.py             read one JSON object per line from standard input, and answer the same way
"""
import base64
import ctypes
import json
import os
import pathlib
import queue
import re
import struct
import subprocess
import sys
import threading
import time

HOME = pathlib.Path(os.environ["HOME"])
DRIVE = HOME / ".wine/drive_c"
LOG = HOME / "last.log"
EARLY = 20   # seconds; an error after that is the program's own business
# Name, Windows version, more environment. The first is for nearly all; each other one has helped some program.
WAYS = {"Windows 10": (None, {}), "Windows 7": ("win7", {}), "Windows XP": ("winxp64", {}), "Windows 10 without 3D": (None, {"WINED3D_CONFIG": "renderer=gdi"})}
MENUS = ("users/*/AppData/Roaming/Microsoft/Windows/Start Menu", "ProgramData/Microsoft/Windows/Start Menu", "users/*/Desktop")
HELPERS = re.compile(r"unins|setup|install|redist|dotnet|crash|report|updat|readme|read me|manual|website|web site|license|on the web|release notes|documentation|\bhelp\b|\bfaq\b", re.I)
SERVICES = {b"services", b"winedevice", b"plugplay", b"svchost", b"explorer", b"rpcss", b"tabtip", b"conhost", b"wineboot", b"spoolsv"}
OWN = {"common files", "internet explorer", "windows media player", "windows nt"}   # what every Windows has


def wine(*command, **more):
    return subprocess.run(["wine", *command], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **more).returncode


def setting(key, name, value, kind="REG_SZ"):
    wine("reg", "add", key, "/v", name, "/t", kind, "/d", str(value), "/f")


def prepare():
    if wine("wineboot", "-i"):
        return 1
    setting(r"HKCU\Software\Wine\WineDbg", "ShowCrashDialog", 0, "REG_DWORD")
    for name, value, kind in (("FontSmoothing", 2, "REG_SZ"), ("FontSmoothingType", 2, "REG_DWORD"), ("FontSmoothingOrientation", 1, "REG_DWORD")):
        setting(r"HKCU\Control Panel\Desktop", name, value, kind)
    for name in ("MS Shell Dlg", "MS Shell Dlg 2"):
        setting(r"HKLM\Software\Microsoft\Windows NT\CurrentVersion\FontSubstitutes", name, "Inter")
    for name, ours in (("Segoe UI", "Inter"), ("Verdana", "Noto Sans"), ("Calibri", "Carlito"), ("Cambria", "Caladea"), ("Consolas", "Cascadia Mono")):
        setting(r"HKCU\Software\Wine\Fonts\Replacements", name, ours)
    subprocess.run(["wineserver", "-w"])
    # What a program saves in "Documents" or "Downloads" lands in the folder that the user sees too.
    for name in ("Documents", "Downloads"):
        place = DRIVE / "users/windows" / name
        if place.is_symlink():
            place.unlink()
        elif place.exists():
            place.rmdir()
        place.symlink_to(HOME / "Files")
    return 0


def running():
    """The programs that run now, without the services of Windows."""
    found = set()
    for place in pathlib.Path("/proc").glob("[0-9]*/cmdline"):
        try:
            name = place.read_bytes().partition(b"\0")[0].lower().replace(b"/", b"\\").rpartition(b"\\")[2]
        except OSError:
            continue
        if b".exe" in name and name.partition(b".exe")[0] not in SERVICES:
            found.add(place.parent.name)
    return found


class Screen:
    """Which windows are open, asked from the X server."""

    def __init__(self):
        self.x = x = ctypes.CDLL("libX11.so.6")
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XInternAtom.restype = x.XDefaultRootWindow.restype = ctypes.c_ulong
        self.quiet = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda *_: 0)   # a window can close while it is asked
        x.XSetErrorHandler(self.quiet)
        self.display = ctypes.c_void_p(x.XOpenDisplay(None))
        if not self.display:
            raise OSError("no screen")
        self.root = ctypes.c_ulong(x.XDefaultRootWindow(self.display))

    def ask(self, window, name):
        kind, form, count, rest, data = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), ctypes.POINTER(ctypes.c_ubyte)()
        atom = ctypes.c_ulong(self.x.XInternAtom(self.display, name, 0))
        if self.x.XGetWindowProperty(self.display, window, atom, ctypes.c_long(0), ctypes.c_long(1 << 16), 0, ctypes.c_ulong(0), ctypes.byref(kind),
                                     ctypes.byref(form), ctypes.byref(count), ctypes.byref(rest), ctypes.byref(data)) or not data:
            return b""
        found = ctypes.string_at(data, count.value * {8: 1, 16: 2, 32: 8}.get(form.value, 0))
        self.x.XFree(data)
        return found

    def windows(self):
        """Those of programs for Windows. Their class is the name of the program's file."""
        told = self.ask(self.root, b"_NET_CLIENT_LIST")
        return {w for w in struct.unpack(f"{len(told) // 8}L", told) if b".exe" in self.ask(ctypes.c_ulong(w), b"WM_CLASS").lower()}

    def scale(self):
        found = re.search(rb"^Xft\.dpi:\s*(\d+)", self.ask(self.root, b"RESOURCE_MANAGER"), re.M)
        return min(480, max(96, int(found[1]))) if found else 96


class Starter:
    def __init__(self):
        self.screen, self.lock, self.told, self.known = Screen(), threading.Lock(), threading.Lock(), None

    def say(self, **what):
        with self.told:
            os.write(1, json.dumps(what).encode() + b"\n")

    def windows(self):
        with self.lock:
            return self.screen.windows()

    def look_of_text(self):
        """Large text on a sharp screen, as everywhere else in Valcon."""
        dpi, note = self.screen.scale(), HOME / ".scale"
        if (note.read_text() if note.exists() else "96") != str(dpi):
            setting(r"HKCU\Control Panel\Desktop", "LogPixels", dpi, "REG_DWORD")
            note.write_text(str(dpi))

    def attempt(self, command, environment, folder, worked):
        """Start it. True if it worked, so if it showed a window, ended well or ran for a while."""
        before, others, began, seen = self.windows(), running(), time.monotonic(), False
        with LOG.open("ab") as log:
            program = subprocess.Popen(command, cwd=folder, env={**os.environ, **environment}, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
            # Many programs only start another one and end.
            while program.poll() is None or not seen and running() - others:
                if not seen and self.windows() - before:
                    seen = True
                    worked()
                time.sleep(.3)
        return seen or program.returncode == 0 or time.monotonic() - began > EARLY

    def start(self, order):
        """Try the ways to run a program, the one that worked last time first."""
        path, known = str(order["path"]), order.get("way")
        if not path.startswith("/"):
            path = str(DRIVE / path)
        name, kind = os.path.basename(path), path.lower().rpartition(".")[2]
        ways = sorted(WAYS, key=lambda way: way != known) if kind == "exe" else ["Windows 10"]
        command = {"exe": ["wine", path], "msi": ["wine", "msiexec", "/i", path]}.get(kind, ["wine", "start", "/wait", "/unix", path])
        if order.get("console"):   # in a window that stays, so that its words can be read
            command = ["wine", "wineconsole", "cmd", "/k", "call", "Z:" + path.replace("/", "\\")]
        LOG.write_bytes(b"")
        for way in ways:
            version, more = WAYS[way]
            place = rf"HKCU\Software\Wine\AppDefaults\{name}"
            if version:
                setting(place, "Version", version)
            elif way != ways[0] or known:
                wine("reg", "delete", place, "/v", "Version", "/f")
            noted = []

            def worked(way=way, noted=noted):
                if not noted:
                    noted.append(way)
                    self.say(event="worked", program=order.get("program"), way=way)
            if self.attempt(command, more, os.path.dirname(path), worked):
                worked()
                return
        missing = re.findall(r"Library (\S+) \(which is needed by [^\n]*not found", LOG.read_text("utf-8", "replace")[-100000:])
        self.say(event="failed", program=order.get("program"), tried=ways, missing=missing[-1:])

    def programs(self, thorough=False):
        """Say what installers have put into the Start menu, when that changed. thorough: or else the largest programs."""
        files = {}
        for file in sorted(file for menu in MENUS for folder in DRIVE.glob(menu) for file in folder.rglob("*.lnk")):
            if not HELPERS.search(file.stem):
                files.setdefault(file.stem, file)
        if not files and thorough:
            found = [file for folder in DRIVE.glob("Program Files*") for file in folder.rglob("*.exe") if file.is_file() and not HELPERS.search(file.stem)
                     and not OWN.intersection(part.lower() for part in file.relative_to(DRIVE).parts)]
            files = {file.stem: file for file in sorted(found, key=lambda file: -file.stat().st_size)[:3]}
        if (now := sorted(map(str, files.values()))) != self.known and (now or self.known):
            self.known = now
            self.say(event="programs", programs=[{"name": name, "path": str(file.relative_to(DRIVE)), "icon": icon(file)} for name, file in list(files.items())[:40]])


def target(data):
    """The program that a shortcut starts, and the file with its icon (Microsoft's MS-SHLLINK)."""
    flags, at = struct.unpack_from("<I", data, 20)[0], 76
    if flags & 1:
        at += 2 + struct.unpack_from("<H", data, at)[0]
    found = []
    if flags & 2:
        size, _header, kinds, _volume, base = struct.unpack_from("<5I", data, at)
        if kinds & 1:
            found.append(data[at + base:data.index(b"\0", at + base)].decode("cp1252", "replace"))
        at += size
    for bit in (4, 8, 16, 32, 64):
        if flags & bit:
            count, wide = struct.unpack_from("<H", data, at)[0], 2 if flags & 128 else 1
            if bit == 64:
                found.insert(0, data[at + 2:at + 2 + count * wide].decode("utf-16-le" if wide == 2 else "cp1252", "replace").rstrip("\0"))
            at += 2 + count * wide
    return found


def on_disk(path):
    """The file for a path on drive C:, where large and small letters are the same."""
    path = path.replace("%ProgramFiles(x86)%", r"C:\Program Files (x86)").replace("%ProgramFiles%", r"C:\Program Files").replace("%SystemRoot%", r"C:\windows")
    if path[:3].lower() != "c:\\":
        return None
    place = DRIVE
    for part in path[3:].split("\\"):
        place = next((entry for entry in place.iterdir() if entry.name.lower() == part.lower()), None) if place.is_dir() else None
        if place is None:
            return None
    return place


def icon_file(data):
    """The first icon of a program, as the content of an .ico file."""
    if data[:4] == b"\0\0\1\0":
        return data
    pe = struct.unpack_from("<I", data, 60)[0]
    sections, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    wide = struct.unpack_from("<H", data, pe + 24)[0] == 0x20B
    place = struct.unpack_from("<I", data, pe + 24 + (112 if wide else 96) + 2 * 8)[0]
    # Of each section: its size in memory, its address, its size in the file and its place in the file.
    table = [struct.unpack_from("<4I", data, pe + 24 + optional + 40 * n + 8) for n in range(sections)]

    def offset(address):
        return next(raw + address - start for size, start, raw_size, raw in table if start <= address < start + max(size, raw_size))
    root = offset(place)

    def children(directory):
        named, numbered = struct.unpack_from("<2H", data, root + directory + 12)
        return [struct.unpack_from("<2I", data, root + directory + 16 + 8 * n) for n in range(named + numbered)]

    def content(where):
        for _ in range(4):
            if not where & 0x80000000:
                break
            where = children(where & 0x7FFFFFFF)[0][1]
        address, size = struct.unpack_from("<2I", data, root + where)
        return data[offset(address):offset(address) + size]
    kinds = dict(children(0))
    group, images = content(children(kinds[14] & 0x7FFFFFFF)[0][1]), dict(children(kinds[3] & 0x7FFFFFFF))
    count = struct.unpack_from("<H", group, 4)[0]
    head, body = group[:6], b""
    for n in range(count):
        entry = group[6 + 14 * n:20 + 14 * n]
        image = content(images[struct.unpack_from("<H", entry, 12)[0]])
        head += entry[:8] + struct.pack("<2I", len(image), 6 + 16 * count + len(body))
        body += image
    return head + body


def icon(file):
    """A program's icon as 128 x 128 plain pixels, so that nothing outside has to read a picture that a stranger made."""
    from PySide6.QtCore import QBuffer, QByteArray, Qt
    from PySide6.QtGui import QImage, QImageReader
    try:
        sources = [on_disk(path) for path in target(file.read_bytes())] if file.suffix.lower() == ".lnk" else [file]
    except (OSError, ValueError, struct.error):
        return ""
    for source in filter(None, sources):
        try:
            data = QByteArray(icon_file(source.read_bytes()))
        except (OSError, ValueError, KeyError, IndexError, StopIteration, struct.error):
            continue
        buffer = QBuffer(data)
        buffer.open(QBuffer.OpenModeFlag.ReadOnly)
        reader, best = QImageReader(buffer, b"ico"), QImage()
        for n in range(max(1, reader.imageCount())):
            reader.jumpToImage(n)
            image = reader.read()
            if image.width() > best.width() or image.width() == best.width() and image.depth() > best.depth():
                best = image
        if not best.isNull():
            best = best.scaled(128, 128, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_RGBA8888)
            return base64.b64encode(bytes(best.constBits())).decode()
    return ""


def main():
    starter, orders = Starter(), queue.Queue()

    def listen():
        for line in sys.stdin:
            orders.put(json.loads(line))
    threading.Thread(target=listen, daemon=True).start()
    starter.look_of_text()
    working, first = [], True
    while first or working or not orders.empty():
        try:
            order = orders.get(timeout=1)
            first = False
            starter.say(event="took")

            def run(order=order):
                starter.start(order)
                subprocess.run(["wineserver", "-w"])   # what it started may still run, such as the program that an installer opens
            working.append(threading.Thread(target=run))
            working[-1].start()
        except queue.Empty:
            pass
        working = [thread for thread in working if thread.is_alive()]
        starter.programs()
    starter.known = starter.known and []   # again, now that every picture is there
    starter.programs(thorough=True)
    return 0


if __name__ == "__main__":
    sys.exit(prepare() if sys.argv[1:] == ["prepare"] else main())
