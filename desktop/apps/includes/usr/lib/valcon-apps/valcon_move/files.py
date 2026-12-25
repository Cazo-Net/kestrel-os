"""Finds and copies someone's files. Nothing that is there already is ever replaced."""
import hashlib
import os
import shutil
import stat
import subprocess
from pathlib import Path

KINDS = (("Documents", "DOCUMENTS"), ("Pictures", "PICTURES"), ("Desktop", "DESKTOP"), ("Downloads", "DOWNLOAD"), ("Music", "MUSIC"), ("Videos", "VIDEOS"))
SKIP = {"desktop.ini", "thumbs.db", "$recycle.bin", "system volume information"}
LINKS = {"my music", "my pictures", "my videos"}  # Windows puts these links to the other folders into Documents
CHUNK = 1 << 20
SPARE = 1 << 30  # stays free on Valcon's disk
OLDEST, LATEST = -(1 << 31), (1 << 34) - (1 << 31) - 1  # the times that ext4 can keep. Windows writes 1601 where it knows none


def home_folder(kind):
    done = subprocess.run(["/usr/bin/xdg-user-dir", kind], capture_output=True, text=True)
    path = Path(done.stdout.strip() or Path.home())
    return path if path != Path.home() else Path.home() / dict((k, n) for n, k in KINDS)[kind]


def sources(user):
    """{name: [(from, to)]} for this home folder. OneDrive moves some of the folders into its own."""
    user, found = Path(user), {}  # os.path, because Path's own tests raise an error in a closed folder
    drives = sorted(p for p in listed(user) if p.name.lower().startswith("onedrive") and os.path.isdir(p) and not p.is_symlink())
    for name, kind in KINDS:
        places = [p for p in (user / name, *(d / name for d in drives)) if os.path.isdir(p) and not p.is_symlink()]
        if places:
            found[name] = [(str(p), str(home_folder(kind))) for p in places]
    names = {n for n, _k in KINDS}
    rest = [(str(p), str(Path.home() / d.name / short(p.name))) for d in drives for p in listed(d) or [d] if p.name not in names]  # one that is closed counts as unreadable
    if rest:
        found["OneDrive"] = rest
    return found


def listed(folder):
    try:
        return list(Path(folder).iterdir())
    except OSError:
        return []


def gone(folder):
    """Whether the disk was pulled out."""
    try:
        os.listdir(folder)
    except PermissionError:
        return False
    except OSError:
        return True
    return False


def short(name):
    """A name that fits here, with room for a number: Windows allows 255 letters, Linux 255 bytes.

    A cut one ends with a mark made from all of it, so that two names with the same beginning stay two names.
    """
    if len(os.fsencode(name)) <= 240:
        return name
    base, end = os.path.splitext(name)
    if len(os.fsencode(end)) > 40:
        base, end = name, ""
    end = "~" + hashlib.sha256(os.fsencode(name)).hexdigest()[:8] + end
    return os.fsencode(base)[:240 - len(os.fsencode(end))].decode(errors="ignore") + end


def in_the_cloud(path, info):
    """OneDrive keeps a file only on its server, and Linux reads it as empty: nothing but zeros."""
    try:
        flags = int.from_bytes(os.getxattr(path, "system.ntfs_attrib"), "little")
    except OSError:
        return False  # not a Windows disk
    if flags & 0x441000:  # offline, or fetched when it is opened
        return True
    if not flags & 0x400 or info.st_blocks or not info.st_size:  # an ordinary file, or one with data on the disk
        return False
    with open(path, "rb") as f:
        return not f.read(4096).strip(b"\0")


def walk(source, target, missed):
    """Yields (from, to, size, time) for every file. What can't be copied is counted in missed."""
    todo = [(source, target)]
    while todo:
        here, there = todo.pop()
        try:
            info = os.lstat(here)
            if stat.S_ISDIR(info.st_mode):
                base, n = there, 1
                while os.path.lexists(there) and not os.path.isdir(there):  # a file has the folder's name
                    n += 1
                    there = f"{base} ({n})"
                todo += [(os.path.join(here, n), os.path.join(there, short(n))) for n in sorted(os.listdir(here), reverse=True) if n.lower() not in SKIP and not n.startswith("~$")]
            elif stat.S_ISREG(info.st_mode) and in_the_cloud(here, info):
                missed["linked"] += 1
            elif stat.S_ISREG(info.st_mode):
                yield here, there, info.st_size, min(max(info.st_mtime, OLDEST), LATEST)
            elif os.path.basename(here).lower() not in LINKS:
                missed["linked"] += 1
        except OSError:
            missed["unreadable"] += 1


def measure(pairs):
    missed, count, size = {"linked": 0, "unreadable": 0}, 0, 0
    for source, target in pairs:
        for _f, _t, s, _m in walk(source, target, missed):
            count, size = count + 1, size + s
    return {"count": count, "size": size, **missed}


def free():
    return max(0, shutil.disk_usage(Path.home()).free - SPARE)


def same(path, size, when):
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size == size and abs(info.st_mtime - when) < 3


def place(target, size, when):
    """A free name for the copy, or None if it is there already from an earlier try."""
    base, end = os.path.splitext(target)
    n, path = 1, target
    while os.path.lexists(path):
        if same(path, size, when):
            return None
        n += 1
        path = f"{base} ({n}){end}"
    return path


def copy(pairs, moved=lambda size: None):
    """Copy everything. moved is told of each piece. Returns what happened."""
    result = {"copied": 0, "there": 0, "linked": 0, "unreadable": 0, "failed": []}
    for source, target in pairs:
        for f, t, size, when in walk(source, target, result):
            path = place(t, size, when)
            if path is None:
                result["there"] += 1
                moved(size)
                continue
            part = os.path.join(os.path.dirname(path), f".valcon-move-{os.getpid()}")
            done = 0
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(f, "rb") as a, open(part, "xb") as b:
                    while piece := a.read(CHUNK):
                        b.write(piece)
                        done += len(piece)
                        moved(len(piece))
                os.utime(part, (when, when))
                os.rename(part, path)
                result["copied"] += 1
            except OSError as e:
                if e.errno in (28, 122):  # the disk is full
                    raise
                moved(max(0, size - done))
                result["failed"].append(f)
            finally:
                if os.path.lexists(part):
                    os.unlink(part)
    return result
