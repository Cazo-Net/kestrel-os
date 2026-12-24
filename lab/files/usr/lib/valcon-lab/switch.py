#!/usr/bin/python3
"""The switch: looks into a file, decides which side runs it, and remembers what worked.

usage: switch.py FILE [ARGUMENT ...]     open it
       switch.py --look FILE             only say what it is

It goes by what is in the file, not by its name:
  look()   reads the file's own header: Windows or Linux, 32 or 64 bit, .NET, installer, driver, anti-cheat.
  ways()   lists the ways to run it, the one that worked last time first.
  open_()  tries them. A way failed if the app ended with an error before it showed any window.
  grow     (grow.py) fetches what an app lacks: .NET for Windows apps, libraries for Linux apps.
"""
import hashlib
import json
import os
import pathlib
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MEMORY = pathlib.Path(os.environ.get("VALCON_SWITCH_MEMORY", pathlib.Path.home() / ".local/share/valcon-lab/apps.json"))
LOG = pathlib.Path.home() / ".cache/valcon-lab/last-app.log"
EARLY = 20   # seconds; an error after that is the app's own business
ANTICHEAT = {
    "easyanticheat": "Easy Anti-Cheat", "battleye": "BattlEye", "vgk.sys": "Riot Vanguard", "vanguard": "Riot Vanguard",
    "ricochet": "Ricochet", "faceit": "FACEIT", "xigncode": "XIGNCODE3", "gameguard": "nProtect GameGuard",
}


# --- What is it? ---------------------------------------------------------------------------------

def look(path):
    """What the file is: a dictionary with at least "side" ("windows", "linux" or "") and "what"."""
    path = pathlib.Path(path)
    with path.open("rb") as file:
        head = file.read(4096)
    kind = path.suffix.lower()
    if head[:2] == b"MZ":
        return windows_program(path, head)
    if head[:4] == b"\x7fELF":
        return linux_program(path, head)
    if head[:8] == bytes.fromhex("d0cf11e0a1b11ae1") and kind == ".msi":
        return {"side": "windows", "what": "Windows installer", "run": "msi"}
    if head[:4] == bytes.fromhex("4c000000") and kind == ".lnk":
        return {"side": "windows", "what": "Windows shortcut", "run": "start"}
    if kind in (".bat", ".cmd"):
        return {"side": "windows", "what": "Windows script", "run": "start"}
    if head[:8] == b"!<arch>\n" and b"debian-binary" in head[:80]:
        return {"side": "linux", "what": "Linux package", "run": "deb"}
    if head[:2] == b"#!":
        return {"side": "linux", "what": "Linux script", "run": "direct"}
    if head[:4] == b"PK\x03\x04" or path.name.endswith((".tar.gz", ".tgz", ".tar.xz", ".tar.bz2", ".tar.zst")):
        return {"side": "", "what": "Archive", "run": "unpack"}
    return {"side": "", "what": "Not an app", "run": "other"}


def windows_program(path, head):
    facts = {"side": "windows", "what": "Windows app", "run": "exe"}
    try:
        at = struct.unpack_from("<I", head, 60)[0]
        with path.open("rb") as file:
            file.seek(at)
            header = file.read(400)
    except struct.error:
        header = b""
    if header[:2] == b"NE":
        return {**facts, "what": "Windows 3 app (16 bit)", "stop": "It is made for Windows 3 (16 bit). Even 64-bit Windows can't run those any more."}
    if header[:4] != b"PE\0\0" or len(header) < 120:
        return {**facts, "what": "DOS program", "stop": "It is a DOS program. The app DOSBox can run it."}
    machine, magic = struct.unpack_from("<H", header, 4)[0], struct.unpack_from("<H", header, 24)[0]
    flags = struct.unpack_from("<H", header, 22)[0]
    subsystem = struct.unpack_from("<H", header, 24 + 68)[0]
    facts["bits"] = {0x14C: 32, 0x8664: 64}.get(machine, 0)
    if not facts["bits"]:
        return {**facts, "what": "Windows app for another processor", "stop": "It is made for another kind of processor, such as ARM."}
    table = 24 + (112 if magic == 0x20B else 96)
    if len(header) >= table + 15 * 8:
        facts["dotnet"] = struct.unpack_from("<I", header, table + 14 * 8)[0] != 0
    if flags & 0x2000:
        return {**facts, "what": "Part of a Windows app", "stop": "It is a library, a part of an app. Open the app's own .exe file."}
    if subsystem == 1:
        return {**facts, "what": "Windows driver", "stop": "It is a driver. Drivers work only inside Windows' own kernel; this system brings its own."}
    facts["console"] = subsystem == 3
    guard = anticheat(path)
    if guard:
        facts["anticheat"] = guard
    return facts


def linux_program(path, head):
    facts = {"side": "linux", "what": "Linux app", "run": "direct", "bits": 64 if head[4] == 2 else 32}
    if head[8:10] == b"AI":
        facts.update(what="Linux app (AppImage)", run="appimage")
    machine = struct.unpack_from("<H", head, 18)[0]
    if machine == 3:
        return {**facts, "stop": "It is a 32-bit Linux app. This small system has only the 64-bit parts."}
    if machine != 62:
        return {**facts, "what": "Linux app for another processor", "stop": "It is made for another kind of processor, such as ARM."}
    return facts


def anticheat(path):
    """The anti-cheat that lies beside a game, by the names of its files. Only the game's own folder is read."""
    names = [path.name.lower()]
    try:
        for entry in path.parent.iterdir():
            names.append(entry.name.lower())
            if len(names) > 500:
                break
    except OSError:
        pass
    # In a folder with many programs, such as Downloads, neighbors say nothing about this one.
    if sum(name.endswith(".exe") for name in names) > 6:
        names = names[:1]
    return next((title for key, title in ANTICHEAT.items() if any(key in name for name in names)), None)


# --- How to run it? ------------------------------------------------------------------------------

def ways(path, facts, known=None):
    """The ways to run it, best first: (name, command, extra environment, Windows version)."""
    path, run = str(path), facts["run"]
    if facts["side"] == "linux":
        found = [("Linux", [path] + (["--appimage-extract-and-run"] if run == "appimage" else []), {}, None)]
    else:
        command = {"exe": ["wine", path], "msi": ["wine", "msiexec", "/i", path], "start": ["wine", "start", "/wait", "/unix", path]}[run]
        found = [("Windows 10", command, {}, None)]
        if run == "exe":
            found += [("Windows 7", command, {}, "win7"), ("Windows XP", command, {}, "winxp64" if facts.get("bits") == 64 else "winxp"),
                      ("Windows 10 without 3D", command, {"WINED3D_CONFIG": "renderer=gdi"}, None)]
    if known:
        found.sort(key=lambda way: way[0] != known)
    return found


def as_version(name, version):
    """Tell Wine which Windows this one app should see."""
    place = rf"HKCU\Software\Wine\AppDefaults\{name}"
    if version:
        command = ["wine", "reg", "add", place, "/v", "Version", "/d", version, "/f"]
    else:
        command = ["wine", "reg", "delete", place, "/v", "Version", "/f"]
    subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={**os.environ, "WINEDEBUG": "-all"})


# --- What worked? --------------------------------------------------------------------------------

def key(path):
    """The same app is known again after it was moved or renamed."""
    with open(path, "rb") as file:
        return hashlib.sha256(file.read(1 << 20) + str(os.path.getsize(path)).encode()).hexdigest()[:24]


def remembered():
    try:
        return json.loads(MEMORY.read_text())
    except (OSError, ValueError):
        return {}


def remember(path, facts, way, worked):
    import fcntl
    MEMORY.parent.mkdir(parents=True, exist_ok=True)
    with open(MEMORY.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        apps = remembered()
        old = apps.get(key(path), {})
        apps[key(path)] = {"name": pathlib.Path(path).name, "side": facts["side"], "what": facts["what"], "way": way,
                           "worked": worked, "opened": old.get("opened", 0) + 1, "last": int(time.time())}
        new = MEMORY.with_suffix(".new")
        new.write_text(json.dumps(apps, indent=1))
        new.replace(MEMORY)


# --- Run it --------------------------------------------------------------------------------------

def windows_on_screen(side):
    """The open windows: for the Windows side only those of Windows apps."""
    def ask(*command):
        return subprocess.run(["xprop", *command], capture_output=True, text=True).stdout
    if not os.environ.get("DISPLAY"):
        return set()
    found = {part.strip() for part in ask("-root", "_NET_CLIENT_LIST").partition("#")[2].split(",") if part.strip()}
    if side == "linux":
        return found
    return {window for window in found if '.exe"' in ask("-id", window, "WM_CLASS").lower()}


def attempt(facts, way, folder, arguments, worked):
    """Run one way. True: it worked. False: it failed before it showed anything. worked() is called at its first window."""
    _name, command, extra, _version = way
    LOG.parent.mkdir(parents=True, exist_ok=True)
    before = windows_on_screen(facts["side"])
    began, seen = time.monotonic(), False
    environment = {**os.environ, **extra}
    environment.setdefault("WINEDEBUG", "fixme-all")
    typed = sys.stdout.isatty() or not os.environ.get("DISPLAY")   # started by a command: its output belongs there
    # A command-line tool may end with any code. A Windows program made for the screen should have shown a window.
    own_business = typed and not (facts["run"] == "exe" and not facts.get("console") and os.environ.get("DISPLAY"))
    with LOG.open("w") as log:
        app = subprocess.Popen(command + arguments, cwd=folder, env=environment, stdout=None if typed else log,
                               stderr=None if typed and facts["side"] == "linux" else log)
        while app.poll() is None:
            if not seen and time.monotonic() - began < 120:
                seen = bool(windows_on_screen(facts["side"]) - before)
                if seen:
                    worked()
            time.sleep(.4)
    return app.returncode == 0 or seen or own_business or time.monotonic() - began > EARLY, app.returncode


def open_(path, arguments=()):
    path, arguments = pathlib.Path(path).absolute(), list(arguments)
    if not path.is_file():
        return say("File not found", str(path))
    facts = look(path)
    if facts.get("stop"):
        return say(f"{path.name} can't run here", facts["stop"])
    run = facts["run"]
    if run == "unpack":
        return unpack(path)
    if run == "other":
        return subprocess.run(["xdg-open", path]).returncode
    if run == "deb":
        code = subprocess.run(["lxterminal", "--no-remote", "-e", f"/usr/lib/valcon-lab/in-terminal deb '{path}'"]).returncode
        remember(path, facts, "Linux", code == 0)
        return code
    if facts.get("anticheat") and not ask_anyway(path, facts["anticheat"]):
        return 0
    if run == "exe" and facts.get("console") and not sys.stdout.isatty() and os.environ.get("DISPLAY"):
        # A Windows command-line program that was clicked gets a window of its own.
        remember(path, facts, "Windows 10", True)
        return subprocess.run(["wine", "wineconsole.exe", "cmd.exe", "/k", "Z:" + str(path).replace("/", "\\")], cwd=path.parent,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    import grow
    if facts.get("dotnet") and not grow.dotnet():
        return say(f"{path.name} needs .NET", "It could not be downloaded. Check the internet connection and open the app again.")
    if facts["side"] == "linux":
        path.chmod(path.stat().st_mode | 0o100)
        missing = grow.missing_libraries(path) if run == "direct" and facts["what"] == "Linux app" else []
        if missing and not grow.libraries(missing):
            return say(f"{path.name} needs more parts", "Debian doesn't have these: " + ", ".join(grow.missing_libraries(path)))
    known = remembered().get(key(path), {})
    choices = ways(path, facts, known.get("way") if known.get("worked") else None)
    changed = False
    for way in choices:
        if facts["side"] == "windows" and run == "exe" and (way[3] or changed):
            as_version(path.name, way[3])
            changed = bool(way[3])
        noted = []

        def note(way=way, noted=noted):
            if not noted:
                noted.append(way)
                remember(path, facts, way[0], True)
        worked, code = attempt(facts, way, path.parent, arguments, note)
        if worked:
            note()
            return code
    if changed:
        as_version(path.name, None)
    remember(path, facts, choices[0][0], False)
    end = "\n".join(LOG.read_text(errors="replace").splitlines()[-6:])
    tried = ", ".join(way[0] for way in choices)
    return say(f"{path.name} did not start", f"Tried: {tried}.\n\nThe end of its messages:\n{end}\n\nAll of them: {LOG}")


# --- Words on the screen -------------------------------------------------------------------------

def say(title, text, question=None):
    """A message. With a question: True if the person presses that button."""
    if not os.environ.get("DISPLAY"):
        print(f"{title}: {text}", file=sys.stderr)
        return False if question else 1
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    box = Gtk.MessageDialog(message_type=Gtk.MessageType.INFO, text=title, secondary_text=text, title="Valcon Lab")
    box.add_button("Close", Gtk.ResponseType.CLOSE)
    if question:
        box.add_button(question, Gtk.ResponseType.YES)
    box.set_position(Gtk.WindowPosition.CENTER)
    answer = box.run()
    box.destroy()
    return answer == Gtk.ResponseType.YES if question else 1


def ask_anyway(path, guard):
    return say(f"This game uses {guard}",
               "Its maker decides on which systems it runs. This small test system isn't on anyone's list, so the game will most likely "
               "refuse to start, or end when you go online. Valcon never hides from an anti-cheat, because that gets players banned.",
               "Try it anyway")


def unpack(path):
    folder, count = path.with_name(path.name + " unpacked"), 1
    while folder.exists():
        count += 1
        folder = path.with_name(f"{path.name} unpacked {count}")
    folder.mkdir()
    try:
        if path.suffix.lower() == ".zip":
            import zipfile
            with zipfile.ZipFile(path) as archive:
                archive.extractall(folder)
        else:
            subprocess.run(["tar", "-xf", path, "-C", folder], check=True)
    except Exception as error:
        return say("This archive could not be unpacked", str(error))
    subprocess.Popen(["pcmanfm", folder])
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--look":
        print(json.dumps(look(sys.argv[2]), indent=1))
    elif len(sys.argv) > 1:
        sys.exit(open_(sys.argv[1], sys.argv[2:]))
    else:
        sys.exit(__doc__)
