"""Unpacks an archive that holds a program or a game, so that the hub can open what is in it. It prints JSON lines, like all that the store runs.

Everything in an archive comes from outside, and the tools that read it are large. So they run in the sandbox: they see the archive and one
new folder, and have no network. What they leave there is looked through before that folder gets its name. It holds usual files and folders
then, and no links that lead out of it, no pipes, and nothing that counts as a program by itself.
"""
import contextlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

from valcon_apps import sandbox
from valcon_apps.addon import Problem, plain
from valcon_move.files import home_folder
from valcon_windows import apps, look

KINDS = {".zip": b"PK\3\4", ".7z": b"7z\xbc\xaf\x27\x1c", ".rar": b"Rar!\x1a\x07"}   # and how each of them begins
UNAR, SEVEN = ["unar", "-D", "-f", "-q"], ["7z", "x", "-y", "-bd"]
# What unpacks each kind, the best one first. unar reads names in all alphabets and from Windows; what it can't read, 7z often can. For RAR it
# is the one in front of Debian's, which tries again itself and takes only these words.
TOOLS = {".zip": (UNAR, SEVEN), ".7z": (SEVEN,), ".rar": (["/usr/local/bin/unar", "-D"],)}
SAID = re.compile(rb'\s*"XAD(FileName|FileSize|CompressedSize|IsEncrypted)": (.*?),?\s*')
USERS = Path(__file__).parents[1] / "valcon_linux/passwd"   # a list with nobody in particular. Without one unar and lsar fail
NEW = ".valcon-unpacking"   # the new folder's name until it is complete. The store unpacks one archive at a time, so another one is left over from a power cut
MARK = "user.valcon.archive"   # written on a complete folder: which archive it came from
SPARE = 500 * 10**6   # what stays free on the disk
FULL = 50 * 10**6     # with less than this it is full
PATIENCE = 120   # seconds for reading what an archive holds. With 60,000 files that takes ten
DAMAGED = "It can't be unpacked", "The file is damaged, or a part of it is missing. Download it again."


class Cant(Problem):
    """Why the hub can't open what is in this archive: a title, and what to do about it."""

    def __init__(self, title, text):
        super().__init__(text)
        self.title = title


def say(**what):
    print(json.dumps(what), flush=True)


def is_one(path):
    """True if this is an archive by its name and by how it begins. Some documents and packages are a .zip inside too, but nobody wants those unpacked."""
    begins = KINDS.get(os.path.splitext(path)[1].lower())
    try:
        return bool(begins) and look.read(path, 8)[0].startswith(begins)
    except (OSError, ValueError):
        return False


def size_of(count):
    return f"{count / 1e9:.1f} GB" if count >= 1e9 else f"{max(1, round(count / 1e6))} MB"


@contextlib.contextmanager
def opened(path, flags=os.O_DIRECTORY, within=None):
    """The number of this file or folder, open. Where others can write, one of them could put a link in its place, so none is followed."""
    number = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC | flags, dir_fd=within)
    try:
        yield number
    finally:
        os.close(number)


def parts(folder, name):
    """The files of this archive in this open folder, the first one first, as (name, name in the sandbox). A large .rar comes in several: as
    x.part1.rar, x.part2.rar and so on, or as x.rar, x.r00, x.r01 and so on."""
    stem, kind = os.path.splitext(name)
    kind = kind.lower()
    if kind != ".rar":
        return [(name, f"/in/a{kind}")]
    if several := re.fullmatch(r"(.*)\.part\d+", stem, re.I | re.S):
        stem, pattern = several[1], r"\.part(\d+)\.rar"
    else:
        pattern = r"\.(?:rar|r(\d+))"
    found = [(int(match[1] or -1), other, match[0].lower()) for other in os.listdir(folder)
             if (match := re.fullmatch(pattern, other[len(stem):], re.I)) and other.startswith(stem)]
    return [(other, f"/in/a{end}") for _number, other, end in sorted(found)]


def place(path, name):
    """The folder in which the new one is made: the archive's own if it lies among the user's files, else the one for downloads. A stick is slow and
    can't keep all that a program needs, and programs from outside write into the folders "Windows" and "Apps"."""
    home, own = Path.home().resolve(), path.parent
    first = own.relative_to(home).parts[:1] if own.is_relative_to(home) else None
    if first and first[0] in apps.CLOSED:
        raise Cant("Programs can't see this folder", "It holds a client's files or your secrets. Copy the archive to your downloads first.")
    if first is not None and first not in (("Windows",), ("Apps",)) and apps.may_show(own / name) and os.access(own, os.W_OK):
        return own
    downloads = home_folder("DOWNLOAD").resolve()
    downloads.mkdir(parents=True, exist_ok=True)
    return downloads


def start(argv, files, work=None, **options):
    """Start one of the tools in the sandbox. files: the open files of the archive, by their names in there. work: the open folder that it fills."""
    with opened(USERS, 0) as users:
        there = files | {"/etc/passwd": users}
        return subprocess.Popen(sandbox.wrap(["nice", *argv, next(iter(files))], files=there, work=work), pass_fds=[*there.values(), *([] if work is None else [work])],
                                env={}, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)


def holds(files):
    """How many bytes there are in the archive. The user has to hear if no program is among them, or if they need a password."""
    sizes, program, locked = {b"FileSize": 0, b"CompressedSize": 0}, False, False
    with start(["timeout", str(PATIENCE), "lsar", "-j"], files, stdout=subprocess.PIPE) as tool:
        try:
            for line in iter(lambda: tool.stdout.readline(1 << 16), b""):
                if said := SAID.fullmatch(line):
                    what, value = said.groups()
                    if what in sizes:
                        sizes[what] += int(value) if value.isdigit() else 0
                    elif what == b"FileName":
                        program = program or value.lower().endswith((b'.exe"', b'.msi"', b'.appimage"'))
                    else:
                        locked = locked or value != b"0"
        except BaseException:
            tool.kill()
            raise
    if locked or tool.returncode == 2:
        raise Cant("It is locked with a password", "Unpack it with its password first. Then choose its folder here.")
    if tool.returncode or not program and sizes[b"CompressedSize"] > sum(os.fstat(number).st_size for number in files.values()):   # it ends too early
        raise Cant(*DAMAGED)
    if not program:
        raise Cant("No program in this archive", "Programs for Windows end in .exe or .msi, and those for Linux in .AppImage.")
    return sizes[b"FileSize"]


def free(folder):
    about = os.statvfs(folder)
    return about.f_bavail * about.f_frsize


def weigh(folder):
    """How many bytes are in this open folder by now. Some tools make a file as large as it will be before they fill it, so what the disk holds of it counts."""
    count = 0
    with contextlib.suppress(OSError):   # what goes away or is closed meanwhile is not counted
        for _root, _folders, files, at in os.fwalk(dir_fd=folder):
            for name in files:
                with contextlib.suppress(OSError):
                    about = os.stat(name, dir_fd=at, follow_symlinks=False)
                    count += min(about.st_size, about.st_blocks * 512)
    return count


def fill(argv, files, work, size):
    """Let a tool unpack all of the archive into this open folder, and say how far it is. True if it could."""
    tool, pause, told = start(argv, files, work, stdout=subprocess.DEVNULL), .25, 0
    try:
        while True:
            with contextlib.suppress(subprocess.TimeoutExpired):
                tool.wait(pause)
            if free(work) < FULL:
                raise Cant("The disk is full", f"This needs {size_of(size + SPARE)}. Make room and try again.")
            if tool.returncode is not None:
                return not tool.returncode
            before = time.monotonic()
            now = min(99, 100 * weigh(work) // max(1, size))
            pause = max(.5, 10 * (time.monotonic() - before))   # with very many files the counting takes a while
            if now > told:
                told = now
                say(percent=now)
    finally:
        tool.kill()
        tool.wait()


def tidy(folder):
    """See to it that this open folder holds usual files and folders only, whatever a tool has left there: links and pipes go, no file counts as a
    program or runs as somebody else, and nothing is closed to the user."""
    os.chmod(folder, 0o755)
    for _root, folders, files, at in os.fwalk(dir_fd=folder):
        for name in (*folders, *files):
            it = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=at)
            try:
                mode = os.fstat(it).st_mode
                if stat.S_ISDIR(mode) or stat.S_ISREG(mode):
                    os.chmod(f"/proc/self/fd/{it}", 0o755 if stat.S_ISDIR(mode) else 0o644)
                else:
                    os.unlink(name, dir_fd=at)
            finally:
                os.close(it)


def remove(within):
    """Take away what is not complete. A tool that was just ended can still make a file for a moment, so this is tried for some seconds."""
    for _ in range(50):
        with contextlib.suppress(OSError), opened(NEW, within=within) as folder:
            tidy(folder)   # or a folder that is closed would stay
        shutil.rmtree(NEW, ignore_errors=True, dir_fd=within)
        try:
            os.unlink(NEW, dir_fd=within)   # what is no folder
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(.1)


def free_name(within, name, mark):
    """What the folder is to be called in this open one, and whether it is there already, from an earlier time that this archive was picked."""
    for number in range(1, 1000):
        new = f"{name} {number}" if number > 1 else name
        try:
            if os.getxattr(f"/proc/self/fd/{within}/{new}", MARK, follow_symlinks=False) == mark:
                return new, True
        except FileNotFoundError:
            return new, False
        except OSError:   # it is another one
            continue
    raise Problem("There are too many folders with this name.")


def unpack(given):
    """Unpack this archive into a new folder. Returns the folder's path, and whether it is new."""
    path = Path(os.path.realpath(given))
    name = look.clean(re.sub(r"\.part\d+$", "", path.stem, flags=re.I), 80).strip(". ") or "Program"
    target = place(path, name)
    with contextlib.ExitStack() as held:
        source, within = held.enter_context(opened(path.parent)), held.enter_context(opened(target))
        files = {inside: held.enter_context(opened(other, 0, source)) for other, inside in parts(source, path.name)}
        about = [os.fstat(number) for number in files.values()]
        if not files or not all(stat.S_ISREG(one.st_mode) for one in about):
            raise Cant(*DAMAGED)
        mark = f"{about[0].st_size} {about[0].st_mtime_ns}".encode()
        new, here = free_name(within, name, mark)
        if here:
            return str(target / new), False
        size, room = holds(files), free(within)
        if room < size + SPARE:
            raise Cant("There is not enough room on the disk", f"It needs {size_of(size + SPARE)}, and {size_of(room)} are free.")
        try:
            for tool in TOOLS[path.suffix.lower()]:
                remove(within)
                os.mkdir(NEW, 0o700, dir_fd=within)
                with opened(NEW, within=within) as work:
                    if fill(tool, files, work, size):
                        tidy(work)
                        with contextlib.suppress(OSError):   # a disk that keeps no such notes: the next time it is unpacked once more
                            os.setxattr(work, MARK, mark)
                        os.sync()   # or a folder that looks complete could have empty files after a power cut
                        os.rename(NEW, new, src_dir_fd=within, dst_dir_fd=within)
                        return str(target / new), True
        except BaseException:   # also when the user stops it
            remove(within)
            raise
        remove(within)
        raise Cant(*DAMAGED)


def main(argv):
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))   # what is not complete goes first
    try:
        folder, new = unpack(argv[0])
    except (Problem, OSError, ValueError) as error:
        say(title=getattr(error, "title", "It can't be unpacked"), error=plain(error))
        return 1
    say(done=True, folder=folder, new=new)
    return 0
