"""Unreal Engine from Epic Games, for one user. It needs no administrator rights.

Epic gives it only to people who signed in and accepted its license. So the user gets the zip file on Epic's own page,
and this puts it in its place.
"""
import concurrent.futures
import contextlib
import ctypes
import fcntl
import json
import multiprocessing
import os
import pathlib
import re
import resource
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import zipfile
import zlib

from valcon_apps.addon import Problem, say, tell
from valcon_apps.launch import fastest, start_unit

PAGE = "https://www.unrealengine.com/linux"
PROGRAM = "Engine/Binaries/Linux/UnrealEditor"
LOGO = "Engine/Content/Slate/Starship/Common/UELogo.svg"
DATA = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share")
HOME = DATA / "valcon-engines/unreal"
ENTRY = DATA / "applications/unreal-engine.desktop"
ICON = DATA / "icons/hicolor/scalable/apps/unreal-engine.svg"
KIND = DATA / "mime/packages/unreal-engine.xml"
SHIPPED = ".shipped-projects"  # in the engine's folder: the projects that came with it
SETTINGS = pathlib.Path.home() / ".config/Epic"
SPARE = 5 * 10**9  # for the shaders and settings of the first start
STEPS = [("Checking the zip file from Epic Games", "Zip file", 1), ("Unpacking Unreal Engine", "Unreal Engine", 20)]
BROKEN = zipfile.BadZipFile, zlib.error, EOFError, ValueError, KeyError, NotImplementedError, RuntimeError
ENTRY_TEXT = """[Desktop Entry]
Type=Application
Name=Unreal Engine
Comment=Make games and films in 3D
Exec=valcon-engines start unreal %f
Icon={icon}
Categories=Development;Graphics;3DGraphics;
Keywords=Epic;UE5;game;engine;editor;
MimeType=application/uproject;
StartupWMClass=UnrealEditor
"""
KIND_TEXT = """<?xml version="1.0" encoding="UTF-8"?>
<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">
  <mime-type type="application/uproject">
    <comment>Unreal Engine project</comment>
    <sub-class-of type="application/json"/>
    <glob pattern="*.uproject"/>
  </mime-type>
</mime-info>
"""


def folder():
    """Where Unreal Engine is, or None."""
    here = sorted(HOME.glob("unreal-*"))
    if len(here) > 1:  # a newer one was being put in place of an older one, and that was cut short
        here = [path for path in here if path.name != replaced()] or here
    return here[0] if here else None


def replaced():
    """The name of the engine that a newer one is taking the place of, while that goes on."""
    try:
        return (HOME / ".replaces").read_text().strip()
    except OSError:
        return ""


def version():
    return folder().name.split("-")[1] if folder() else ""


def downloads():
    told = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True).stdout.strip()
    return {pathlib.Path(told or pathlib.Path.home()), pathlib.Path.home() / "Downloads"}


def zips():
    """Epic's finished zip files in Downloads, as (version, time, path), and whether one is still being downloaded."""
    names = [path for place in downloads() for path in place.glob("Linux_Unreal_Engine_*")]
    found = [([int(n) for n in number[1].split(".")], path.stat().st_mtime, path) for path in names
             if (number := re.match(r"Linux_Unreal_Engine_(\d+(?:\.\d+)*).*\.zip$", path.name)) and path.stat().st_size]
    return found, any(path.suffix in (".part", ".crdownload") for path in names)


def newest():
    """The newest finished zip file in Downloads. Without one, Epic's page opens."""
    found, coming = zips()
    if found:
        return max(found)[2]
    if coming:
        raise Problem("Unreal Engine is still being downloaded. Come back when your browser has finished.")
    subprocess.run(["xdg-open", PAGE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    raise Problem(f"Get Unreal Engine from Epic Games first: sign in on {PAGE}, download the newest Linux_Unreal_Engine zip file "
                  "into Downloads, and then add Unreal Engine here again.")


def read(archive):
    """The folder in the zip file that holds the engine, and the engine's version."""
    top = next((name.removesuffix(PROGRAM) for name in archive.namelist()
                if name.endswith(PROGRAM) and name.removesuffix(PROGRAM).count("/") < 2), None)
    if top is None or top and not top.endswith("/"):
        raise Problem("This zip file is not Unreal Engine for Linux.")
    with archive.open(top + PROGRAM) as program:
        start = program.read(20)
    if start[:5] != b"\x7fELF\x02" or start[18:20] != b"\x3e\0":
        raise Problem("The Unreal Engine in this zip file is not for this kind of computer.")
    with archive.open(top + "Engine/Build/Build.version") as file:
        told = json.loads(file.read(10000))
    return top, ".".join(str(int(told[part + "Version"])) for part in ("Major", "Minor", "Patch"))


def in_use():
    for program in pathlib.Path("/proc").glob("[0-9]*/exe"):
        try:
            if HOME in program.readlink().parents:
                return True
        except OSError:
            pass  # it ended, or it belongs to someone else
    return False


def check_unused():
    """Before the engine goes: nothing of it runs, and no project of the user is in its folder."""
    if in_use():
        raise Problem("Close Unreal Engine first. After building a project, a part of it runs on for some minutes.")
    if engine := folder():
        shipped = (engine / SHIPPED).read_text().split("\n")
        for project in engine.rglob("*.uproject"):
            if str(project.relative_to(engine)) not in shipped:
                raise Problem(f"Your project {project.stem} is in the engine's own folder. Move it to another place first: {project.parent}")


@contextlib.contextmanager
def alone():
    lock = os.open(HOME, os.O_RDONLY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    except BlockingIOError:
        raise Problem("Unreal Engine is being added or removed already.") from None
    finally:
        os.close(lock)


_stopped = False


def stop(*_):
    """Asked to end. Python ignores an exit that is raised at some moments, while it starts a helper process for example, so it is noted too."""
    global _stopped
    _stopped = True
    sys.exit(1)


def stopped():
    if _stopped:
        sys.exit(1)


def install(given=None):
    """Add Unreal Engine from a zip file of Epic Games, or replace the one that is here. Returns the zip file."""
    if os.geteuid() == 0:
        raise Problem("Unreal Engine is added for you, not for the whole computer. Run this without sudo.")
    path = pathlib.Path(given) if given else newest()
    HOME.mkdir(parents=True, exist_ok=True)
    global _stopped
    _stopped = False
    before = signal.signal(signal.SIGTERM, stop)  # so that what is half unpacked goes at once
    try:
        with alone():
            put(path)
    except concurrent.futures.BrokenExecutor:
        raise Problem("Unpacking was stopped from outside. Close other programs, in case the memory was full, and try again.") from None
    except BROKEN as error:
        raise Problem(f"{path.name} is damaged or not complete. Download it again. ({error})") from None
    except OSError as error:
        raise Problem(f"Unreal Engine could not be unpacked: {error}") from None
    finally:
        signal.signal(signal.SIGTERM, before)
    return path


def clean():
    old = HOME / replaced() if replaced() else None
    if old and old.is_dir() and folder() != old:
        old.rename(HOME / ".new-old")
    (HOME / ".replaces").unlink(missing_ok=True)
    for left in HOME.glob(".new-*"):  # by an install or a removal that was cut short, when the power failed for example
        shutil.rmtree(left, ignore_errors=True)


def put(path):
    clean()
    say(f"\n== {STEPS[0][0]}\n{path}")
    with zipfile.ZipFile(path) as archive:
        top, number = read(archive)
        old = folder()
        if old and version() == number:
            return say(f"Unreal Engine {number} is here already.")
        check_unused()
        size = sum(-(-info.file_size // 4096) * 4096 for info in archive.infolist())
        free = shutil.disk_usage(HOME).free
        if free < size + SPARE:
            raise Problem(f"Unreal Engine {number} needs {(size + SPARE) / 10**9:.0f} GB of free disk space beside the zip file, "
                          f"and {free / 10**9:.0f} GB are free." + (f" Removing Unreal Engine {version()} first makes room." if old else ""))
        with tempfile.TemporaryDirectory(dir=HOME, prefix=".new-") as new:
            say(f"\n== {STEPS[1][0]}")
            unpack(path, archive, pathlib.Path(new, "all"))
            engine = pathlib.Path(new, "all", top)
            (engine / SHIPPED).write_text("\n".join(str(project.relative_to(engine)) for project in engine.rglob("*.uproject")))
            os.sync()  # or a power cut could leave empty files in an engine that looks complete
            stopped()
            # The new one is in place before the old one goes, so that a stop between the two never leaves none.
            if old:
                (HOME / ".replaces").write_text(old.name)
            engine.rename(HOME / f"unreal-{number}")
            if old:
                old.rename(pathlib.Path(new, "old"))
                (HOME / ".replaces").unlink()
    show()
    say(f"\nUnreal Engine {number} is in the applications menu. It no longer needs the zip file, "
        f"which takes {path.stat().st_size / 10**9:.0f} GB: {path}")


def show():
    """The entry in the applications menu, and the kind of file that it opens."""
    for path in (ENTRY, ICON, KIND):
        path.parent.mkdir(parents=True, exist_ok=True)
    logo = folder() / LOGO
    if logo.is_file():
        shutil.copyfile(logo, ICON)
    ENTRY.write_text(ENTRY_TEXT.format(icon="unreal-engine" if logo.is_file() else "applications-development"))
    KIND.write_text(KIND_TEXT)
    know_files()


def know_files():
    subprocess.run(["update-mime-database", KIND.parents[1]], stderr=subprocess.DEVNULL)


def is_link(info):
    return stat.S_ISLNK(info.external_attr >> 16)


def unpack(path, archive, target):
    """Unpack with all processor cores. zipfile alone loses links and permissions, and unzip takes three times as long."""
    for info in archive.infolist():
        inside = pathlib.PurePosixPath(info.filename)
        if inside.is_absolute() or ".." in inside.parts:
            raise Problem(f"This zip file would write outside its folder, so it is not from Epic Games: {info.filename}")
        (target / inside if info.is_dir() else (target / inside).parent).mkdir(parents=True, exist_ok=True)
    files = [info for info in archive.infolist() if not info.is_dir() and not is_link(info)]
    batches, size = [[]], 0
    for info in files:
        if size > 16 << 20 or len(batches[-1]) == 100:
            batches.append([])
            size = 0
        batches[-1].append(info)
        size += info.file_size
    done, total = 0, sum(info.file_size for info in files) or 1
    with concurrent.futures.ProcessPoolExecutor(min(8, os.cpu_count()), multiprocessing.get_context("fork"),
                                                begin, (path, archive, target, batches)) as pool:
        try:
            for written in concurrent.futures.as_completed([pool.submit(write, n) for n in range(len(batches))]):
                done += written.result()
                stopped()
                tell(done / total, f"Unpacking, {done // 10**9} of {total // 10**9} GB")
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    stopped()
    # Links come last, so that no file is written through one.
    links = [info for info in archive.infolist() if is_link(info)]
    for info in links:
        (target / info.filename).symlink_to(archive.read(info).decode())
    for info in links:
        if not (target / info.filename).resolve().is_relative_to(target.resolve()):
            raise Problem(f"This zip file has a link to a place outside its folder, so it is not from Epic Games: {info.filename}")


def begin(path, *rest):
    global _archive, _target, _batches
    ctypes.CDLL(None).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG: end with the program that started this
    signal.signal(signal.SIGTERM, signal.SIG_DFL)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the program that started this tidies up
    _archive, _target, _batches = rest
    _archive.fp = open(path, "rb")  # each process reads at its own place


def write(number):
    """Unpack the files of one batch. zipfile compares each with its checksum."""
    for info in _batches[number]:
        with _archive.open(info) as source, open(_target / info.filename, "xb") as file:
            mode = info.external_attr >> 16 & 0o777
            while piece := source.read(1 << 20):
                if not mode and not file.tell():  # a zip file made without permissions
                    mode = 0o755 if piece.startswith((b"\x7fELF", b"#!")) else 0o644
                file.write(piece)
            os.fchmod(file.fileno(), mode | 0o600)
    return sum(info.file_size for info in _batches[number])


def remove():
    if not HOME.exists():
        raise Problem("Unreal Engine is not installed.")
    with alone():
        clean()
        check_unused()
        for path in (ENTRY, ICON, KIND):
            path.unlink(missing_ok=True)
        if KIND.parent.exists():
            know_files()
        if folder():
            folder().rename(HOME / ".new-gone")  # half removed, it must not look installed
        shutil.rmtree(HOME)
    say("Unreal Engine was removed. Your projects are still there."
        + (f" So are its settings and what it prepared to be faster, which can be large: {SETTINGS}" if SETTINGS.exists() else ""))


def start(files):
    if not folder():
        raise Problem("Unreal Engine is not installed. Open Game Engines to add it.")
    _, most = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (most, most))  # with the usual 1024 it crashes in larger projects
    os.environ.setdefault("SDL_VIDEODRIVER", "x11")  # Epic says that the editor is unusable on Wayland itself: no clicks arrive
    start_unit("valcon-full-power", os.getpid())
    command = fastest(str(folder() / PROGRAM), *(name if name.startswith("-") else os.path.abspath(name) for name in files))
    os.execvp(command[0], command)
