"""Brings files back without losing any that are there now.

Borg writes into a new private folder first. Only when that worked are the files moved to their
place. A file that exists and differs is kept beside the restored one, under another name.

Programs in a sandbox can write to some folders here: a client's workspace, apps from the store, and
Firefox in Security mode. One that was taken over could put a link in there, also while files are
brought back, to lead them out of its sandbox. So no link is followed that the user could have made.
"""
import contextlib
import datetime
import errno
import fcntl
import filecmp
import os
import shutil
import stat
import tempfile
from pathlib import Path

from .settings import HOME


def is_vault(folder):
    """Whether this is a vault. Other programs also name a file vault.json."""
    return (folder / "vault.json").is_file() and (folder / "data").is_dir() and not folder.is_symlink()


def same(a, b):
    """Whether two files, links or folders have the same content."""
    x, y = a.lstat(), b.lstat()
    if stat.S_IFMT(x.st_mode) != stat.S_IFMT(y.st_mode):
        return False
    if stat.S_ISLNK(x.st_mode):
        return os.readlink(a) == os.readlink(b)
    if stat.S_ISDIR(x.st_mode):
        names = {p.name for p in a.iterdir()} - {".lock"}
        return names == {p.name for p in b.iterdir()} - {".lock"} and all(same(a / n, b / n) for n in names)
    return not stat.S_ISREG(x.st_mode) or filecmp.cmp(a, b, shallow=False)   # a pipe has no content


def beside(path, why):
    """A free name next to path. In a hidden folder it ends with .bak, because a second .desktop file, for example, would start a program too."""
    day = datetime.date.today().isoformat()
    hidden = any(part.startswith(".") for part in Path(name(path)).parts)
    for n in range(1, 10000):
        stem, dot = (path.name, "") if path.is_dir() and not path.is_symlink() else (path.name, ".bak") if hidden else (path.stem, path.suffix)
        new = path.with_name(f"{stem} ({why} {day}{f', {n}' if n > 1 else ''}){dot}")
        if not os.path.lexists(new):
            return new
    raise FileExistsError(path)


def link_of_the_user(path):
    """Whether this is a link that a program of the user can have made. The others belong to the system."""
    return path.is_symlink() and os.access(path.parent, os.W_OK)


@contextlib.contextmanager
def held(folder):
    """Gives a path that leads to this folder also when its name leads somewhere else by now."""
    writable = os.access(folder.parent, os.W_OK)
    f = os.open(folder, os.O_PATH | os.O_DIRECTORY | (os.O_NOFOLLOW if writable else 0))
    try:
        yield Path(f"/proc/self/fd/{f}")
    finally:
        os.close(f)


def name(path):
    """The usual name of something in a folder that is held."""
    return str(Path(os.path.realpath(path.parent)) / path.name)


def move(source, target):
    """Move a file or folder to a name that is free, also to another disk, and also if it is read-only."""
    mode = source.lstat().st_mode
    folder = stat.S_ISDIR(mode)
    if folder:
        source.chmod(0o700)   # moving a folder writes to it
    try:
        os.rename(source, target)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        copy(source, target)
    if folder:
        with held(target) as moved:
            moved.chmod(stat.S_IMODE(mode))


def copy(source, target):
    """Copy a file or folder to a name that is free. After an error it goes on with the rest."""
    mode = source.lstat().st_mode
    if stat.S_ISDIR(mode):
        target.mkdir()
        errors = []
        with held(target) as folder:
            for child in sorted(source.iterdir()):
                try:
                    copy(child, folder / child.name)
                except OSError as e:
                    errors.append(f"{child.name}: {e.strerror or e}")
            shutil.copystat(source, folder)
        if errors:
            raise OSError(", ".join(errors))
    elif stat.S_ISREG(mode):
        with open(source, "rb") as old, open(target, "xb") as new:   # x: only a new file, never through a link
            shutil.copyfileobj(old, new)
            new.flush()
            shutil.copystat(source, f"/proc/self/fd/{new.fileno()}")
    else:
        shutil.copy2(source, target, follow_symlinks=False)


def put(source, target, result):
    """Bring source to its place at target. What cannot be brought is noted, and the rest goes on."""
    try:
        if not os.path.lexists(target):
            target.parent.mkdir(parents=True, exist_ok=True)
            move(source, target)
            result["restored"] += 1
        elif source.is_dir() and not source.is_symlink() and target.is_dir():
            if is_vault(source) or is_vault(target) or link_of_the_user(target):
                # Files of two states of a vault must never be mixed, so it stays whole
                if not same(source, target):
                    new = beside(target, "restored")
                    move(source, new)
                    result["restored"] += 1
                    result["beside"].append(name(new))
                return
            fill(source, target, result)
        elif not same(source, target):
            old = beside(target, "before restore")
            target.rename(old)
            try:
                move(source, target)
            except OSError:
                old.rename(target)
                raise
            result["restored"] += 1
            result["beside"].append(name(old))
    except OSError as e:
        result["failed"].append(f"{name(target)}: {e.strerror or e}")


def fill(source, target, result):
    """Bring what is in source to its place in the folder target."""
    mode = source.stat().st_mode
    source.chmod(0o700)
    with held(target) as folder:
        for child in sorted(source.iterdir()):
            put(child, folder / child.name, result)
        now = folder.stat()
        if now.st_uid == os.getuid() and now.st_mode & ~mode:   # it was private, such as .ssh, but not on this computer
            folder.chmod(stat.S_IMODE(now.st_mode & mode))


def lead_home(files, old_home):
    """Let links with the full path of the old home folder lead to the same place in this one."""
    for path, folders, others in os.walk(files):
        above = Path(path)
        for link in (above / n for n in (*folders, *others)):
            if link.is_symlink() and (to := link.readlink()).is_relative_to(old_home):
                time, before = link.lstat().st_mtime_ns, above.stat()
                above.chmod(0o700)
                link.unlink()
                link.symlink_to(HOME / to.relative_to(old_home))
                os.utime(link, ns=(time, time), follow_symlinks=False)
                above.chmod(stat.S_IMODE(before.st_mode))
                os.utime(above, ns=(before.st_atime_ns, before.st_mtime_ns))


def put_outside(source, home, top, result):
    """Restore what was not in the home folder. The folders above home itself are only a way to it."""
    if source == home:
        return
    if home and home.is_relative_to(source):
        for child in sorted(source.iterdir()):
            put_outside(child, home, top / source.name, result)
    else:
        put(source, top / source.name, result)


def restore(repo, archive, paths, new_folder, note=None):
    """Restore paths, or everything without any, from an archive of repo.archives().

    Returns the folder, how many items came back, what was kept beside them, what failed, and Borg's warnings.
    """
    for old in HOME.glob(".valcon-restore-*"):
        with hold(old) as free:
            if free:   # a restore was cut off there, such as by a power cut
                remove(old)
    staging = Path(tempfile.mkdtemp(prefix=".valcon-restore-", dir=HOME)).resolve()
    with hold(staging):
        try:
            return bring_back(repo, archive, paths, new_folder, staging, note)
        finally:
            remove(staging)


@contextlib.contextmanager
def hold(folder):
    """Mark a private folder as in use. Gives False if it is in use already, or no such folder."""
    try:
        f = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        yield False
        return
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        free = True
    except OSError:
        free = False
    try:
        yield free
    finally:
        os.close(f)


def bring_back(repo, archive, paths, new_folder, staging, note):
    warnings = [text for _, text in repo.extract(archive["name"], paths, staging, note)]
    result = {"restored": 0, "beside": [], "failed": [], "warnings": warnings}
    os.sync()   # a file is on the disk before it takes the place of another one, also after a power cut
    files, old_home = staging / "files", archive["home"].strip("/")
    home = files / old_home if old_home else None
    if home and home.resolve() != home:   # a crafted backup could point elsewhere
        raise ValueError("This backup names an impossible home folder.")
    top = HOME
    if new_folder:
        top = beside(HOME / "Restored files", "from a backup,")
        top.mkdir(mode=0o700)
    elif old_home and Path("/", old_home) != HOME:
        lead_home(files, Path("/", old_home))
    # What was outside the home folder comes first, while a new folder is still empty, because its way there must not lead
    # through a link from the backup.
    for child in sorted(files.iterdir()):
        put_outside(child, home, top if new_folder else Path("/"), result)
    if home and home.is_dir():
        fill(home, top, result)
    os.sync()   # what is reported as restored stays, also after a power cut
    return result | {"folder": str(top)}


def remove(folder):
    """Delete the private folder, also the parts that were read-only in the backup."""
    for path, folders, _files in os.walk(folder):
        for f in folders:
            if not os.path.islink(os.path.join(path, f)):   # never change what a link points to
                os.chmod(os.path.join(path, f), 0o700)
    shutil.rmtree(folder, ignore_errors=True)
