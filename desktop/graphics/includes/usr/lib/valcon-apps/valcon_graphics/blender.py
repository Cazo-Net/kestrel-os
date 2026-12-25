"""Blender from its makers, for one user. It needs no administrator rights.

Debian's own Blender is older and can't render on the graphics card.
"""
import fcntl
import http.client
import os
import pathlib
import re
import shutil
import subprocess
import tarfile
import tempfile

from valcon_apps.addon import Problem, download, say
from valcon_apps.launch import fastest, start_unit

SERIES = "5.2"  # the long-term version, which gets fixes until July 2028
SITE = f"https://download.blender.org/release/Blender{SERIES}/"
CHOOSE = "/usr/share/valcon-graphics/choose_card.py"
DATA = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share")
HOME = DATA / "valcon-graphics"
ENTRY = DATA / "applications/blender.desktop"
ICON = DATA / "icons/hicolor/scalable/apps/blender.svg"
CHOSEN = HOME / "card-chosen"
GIGABYTES = 3
STEPS = [("Getting Blender from its makers", "Download", 3), ("Unpacking Blender", "Blender", 1)]


def folder():
    """Where Blender is, or None."""
    return next(HOME.glob("blender-*"), None)


def version():
    return folder().name.split("-")[1] if folder() else ""


def fetch(name):
    import urllib.request   # not above: it would hold up the window
    return urllib.request.urlopen(SITE + name, timeout=60)


def newest():
    """The newest Blender of this series, with the checksum that its makers publish."""
    try:
        with fetch("") as page:
            fixes = re.findall(rf'"blender-{re.escape(SERIES)}\.(\d+)-linux-x64\.tar\.xz"', page.read().decode())
        name = f"blender-{SERIES}.{max(map(int, fixes))}"
        with fetch(name + ".sha256") as sums:
            checksum = re.search(rf"^([0-9a-f]{{64}})  {re.escape(name)}-linux-x64\.tar\.xz$", sums.read().decode(), re.M)[1]
    except (OSError, ValueError, TypeError, http.client.HTTPException) as error:
        raise Problem(f"Can't find Blender on its makers' site: {error}") from None
    return name + "-linux-x64", checksum


def in_use():
    for program in pathlib.Path("/proc").glob("[0-9]*/exe"):
        try:
            if HOME in program.readlink().parents:
                return True
        except OSError:
            pass  # it ended, or it belongs to someone else
    return False


def install():
    """Add Blender, or bring it up to date."""
    if os.geteuid() == 0:
        raise Problem("Blender is added for you, not for the whole computer. Run this without sudo.")
    name, checksum = newest()
    old = folder()
    if old and old.name == name:
        return say(f"Blender {version()} is the newest one.")
    if in_use():
        raise Problem("Close Blender first.")
    HOME.mkdir(parents=True, exist_ok=True)
    lock = os.open(HOME, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        unpack(name, checksum, old)
    except BlockingIOError:
        raise Problem("Blender is being added already.") from None
    finally:
        os.close(lock)


def unpack(name, checksum, old):
    for left in HOME.glob(".new-*"):  # by an install that was cut short, when the power failed for example
        shutil.rmtree(left, ignore_errors=True)
    if shutil.disk_usage(HOME).free < GIGABYTES * 10**9:
        raise Problem(f"At least {GIGABYTES} GB of free disk space is needed.")
    with tempfile.TemporaryDirectory(dir=HOME, prefix=".new-") as new:
        archive = pathlib.Path(new, "archive")
        say(f"\n== {STEPS[0][0]}")
        download(SITE + name + ".tar.xz", checksum, archive)
        say(f"\n== {STEPS[1][0]}")
        with tarfile.open(archive) as tar:
            tar.extractall(new, filter="data")  # refuses files that would land outside this folder
        if old:
            shutil.rmtree(old)
        pathlib.Path(new, name).rename(HOME / name)
    same = HOME / "blender"  # where other programs find Blender after an update too
    same.unlink(missing_ok=True)
    same.symlink_to(name)
    text = (HOME / name / "blender.desktop").read_text()
    for path in (ENTRY, ICON):
        path.parent.mkdir(parents=True, exist_ok=True)
    ENTRY.write_text(re.sub(r"^Exec=.*$", "Exec=valcon-graphics blender %f", text, flags=re.M))
    shutil.copy(HOME / name / "blender.svg", ICON)
    say(f"\nBlender {version()} is in the applications menu.")


def remove():
    if not folder():
        raise Problem("Blender is not installed.")
    if in_use():
        raise Problem("Close Blender first.")
    shutil.rmtree(HOME)
    for path in (ENTRY, ICON):
        path.unlink(missing_ok=True)
    say("Blender was removed. Your files and your Blender settings are still there.")


def amd_runtime():
    """The folder of AMD's rendering runtime, or None."""
    return max(pathlib.Path("/opt/rocm").glob("core-*/lib"), default=None,
               key=lambda path: [int(n) for n in re.findall(r"\d+", path.parent.name)])


def driver():
    """What lets Blender render on a card here. It changes when the driver does."""
    nvidia, amd = pathlib.Path("/sys/module/nvidia/version"), amd_runtime()
    return f"NVIDIA {nvidia.read_text().strip()}" if nvidia.exists() else str(amd or "")


def card(*options):
    """Run choose_card.py in Blender. A driver that crashes there does not take the user's work with it."""
    return subprocess.run([folder() / "blender", "--background", "--python-exit-code", "1", "--python", CHOOSE, "--", *options],
                          capture_output=True, text=True)


def prepare():
    if amd := amd_runtime():
        os.environ["LD_LIBRARY_PATH"] = str(amd)
    try:
        CHOSEN.touch()
        tried = CHOSEN.read_text()
        if driver() and tried not in (driver(), "yes"):
            CHOSEN.write_text(driver())  # first, so that a driver that crashes Blender is tried only once
            if card().returncode == 0:
                CHOSEN.write_text("yes")  # from now on the choice is the user's
    except OSError:
        pass  # on a full disk Blender still starts, so that the user can open and save elsewhere


def start(files):
    if not folder():
        raise Problem("Blender is not installed. Open Graphics to add it.")
    prepare()
    os.environ.setdefault("TMPDIR", "/var/tmp")  # or what Blender saves by itself would be in memory, and gone after a power failure
    start_unit("valcon-full-power", os.getpid())
    command = fastest(str(folder() / "blender"), *files)
    os.execvp(command[0], command)
