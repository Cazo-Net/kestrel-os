"""What the switch fetches by itself when an app lacks it. Each part comes once, from its own maker."""
import gzip
import hashlib
import os
import pathlib
import re
import subprocess
import sys
import urllib.request

STORE = pathlib.Path.home() / ".local/share/valcon-lab"
# .NET for Windows apps: Mono, built by the Wine project. This is the version Wine 11.0 asks for.
MONO = ("https://github.com/wine-mono/wine-mono/releases/download/wine-mono-10.4.1/wine-mono-10.4.1-x86.msi", "071f4b2887e1c97a11d791ff3d65be9429eed6dec4c2708888bfd546ba358e23")
CONTENTS = "https://deb.debian.org/debian/dists/trixie/main/Contents-amd64.gz"


def with_notice(text, work):
    """Do the work while a small window says what is going on."""
    if not os.environ.get("DISPLAY"):
        print(text, file=sys.stderr)
        return work()
    import threading
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    window = Gtk.Window(title="Valcon Lab", window_position=Gtk.WindowPosition.CENTER, resizable=False, deletable=False)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, border_width=24)
    box.add(Gtk.Label(label=text, wrap=True, max_width_chars=46))
    bar = Gtk.ProgressBar()
    box.add(bar)
    window.add(box)
    window.show_all()
    answer = []

    def do():
        try:
            answer.append(work())
        except Exception as error:
            print(error, file=sys.stderr)
            answer.append(False)
        GLib.idle_add(Gtk.main_quit)
    GLib.timeout_add(120, lambda: bar.pulse() or True)
    threading.Thread(target=do, daemon=True).start()
    Gtk.main()
    window.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration()
    return answer[0]


def fetch(address, target, checksum=None):
    target.parent.mkdir(parents=True, exist_ok=True)
    part, total = target.with_name(target.name + ".part"), hashlib.sha256()
    with urllib.request.urlopen(address, timeout=30) as answer, part.open("wb") as file:
        while piece := answer.read(1 << 18):
            file.write(piece)
            total.update(piece)
    if checksum and total.hexdigest() != checksum:
        part.unlink()
        raise OSError(f"{address} is not the file it should be")
    part.replace(target)


def dotnet():
    if (pathlib.Path.home() / ".wine/drive_c/windows/mono/mono-2.0").is_dir():
        return True

    def work():
        file = STORE / "wine-mono.msi"
        fetch(MONO[0], file, MONO[1])
        done = subprocess.run(["wine", "msiexec", "/i", file, "/qn"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        file.unlink()
        return done
    return with_notice("This Windows app needs .NET. Getting it, once for all apps ...", work)


def missing_libraries(path):
    # The system's own loader lists them, like ldd does. It doesn't run the app.
    found = subprocess.run(["/lib64/ld-linux-x86-64.so.2", path], capture_output=True, text=True,
                           env={**os.environ, "LD_TRACE_LOADED_OBJECTS": "1"}).stdout
    return re.findall(r"^\s*(\S+) => not found", found, re.M)


def packages_with(names, lines):
    """Debian's packages that hold these libraries. lines: Debian's list of all files."""
    wanted = {f"usr/lib/x86_64-linux-gnu/{name}": name for name in names}
    found = {}
    for line in lines:
        file, _, owners = line.rstrip("\n").rpartition(" ")
        name = wanted.get(file.strip())
        if name:
            found[name] = owners.split(",")[0].rpartition("/")[2]
    return found


def libraries(names):
    def work():
        contents = STORE / "debian-contents.gz"
        if not contents.exists():
            fetch(CONTENTS, contents)
        with gzip.open(contents, "rt", errors="replace") as lines:
            found = packages_with(names, lines)
        if set(names) - set(found):
            return False
        subprocess.run(["sudo", "apt-get", "update", "-q"], stdout=subprocess.DEVNULL, check=True)
        return subprocess.run(["sudo", "apt-get", "install", "-y", "-q", *sorted(set(found.values()))],
                              stdout=subprocess.DEVNULL).returncode == 0
    return with_notice(f"This Linux app needs {', '.join(names[:3])}. Getting it from Debian ...", work)
