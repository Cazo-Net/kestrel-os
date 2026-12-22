"""Brings files back without losing any that are there now.

Borg writes into a new private folder first. Only when that worked are the files moved to their
place. A file that exists and differs is kept beside the restored one, under another name.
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
    return (folder / "vault.json").is_file() and not folder.is_symlink()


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
    """A free name next to path."""
    day = datetime.date.today().isoformat()
    for n in range(1, 10000):
        stem, dot = (path.name, "") if path.is_dir() and not path.is_symlink() else (path.stem, path.suffix)
        new = path.with_name(f"{stem} ({why} {day}{f', {n}' if n > 1 else ''}){dot}")
        if not os.path.lexists(new):
            return new
    raise FileExistsError(path)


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
        if folder:
            shutil.copytree(source, target, symlinks=True)
        else:
            shutil.copy2(source, target, follow_symlinks=False)
    if folder:
        target.chmod(stat.S_IMODE(mode))


def put(source, target, result, follow):
    """Bring source to its place at target. What cannot be brought is noted, and the rest goes on.

    follow: a link at target that leads to a folder counts as that folder.
    """
    try:
        if not os.path.lexists(target):
            target.parent.mkdir(parents=True, exist_ok=True)
            move(source, target)
            result["restored"] += 1
        elif source.is_dir() and not source.is_symlink() and target.is_dir() and (follow or not target.is_symlink()):
            if is_vault(source) or is_vault(target):
                # Files of two states of a vault must never be mixed, so it stays whole
                if not same(source, target):
                    new = beside(target, "restored")
                    move(source, new)
                    result["restored"] += 1
                    result["beside"].append(str(new))
                return
            source.chmod(0o700)
            for child in sorted(source.iterdir()):
                put(child, target / child.name, result, follow)
        elif not same(source, target):
            old = beside(target, "before restore")
            target.rename(old)
            try:
                move(source, target)
            except OSError:
                old.rename(target)
                raise
            result["restored"] += 1
            result["beside"].append(str(old))
    except OSError as e:
        result["failed"].append(f"{target}: {e.strerror or e}")


def put_outside(source, home, top, result, follow):
    """Restore what was not in the home folder. The folders above home itself are only a way to it."""
    if source == home:
        return
    if home and home.is_relative_to(source):
        for child in sorted(source.iterdir()):
            put_outside(child, home, top / source.name, result, follow)
    else:
        put(source, top / source.name, result, follow)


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
        held = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        yield False
        return
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        free = True
    except OSError:
        free = False
    try:
        yield free
    finally:
        os.close(held)


def bring_back(repo, archive, paths, new_folder, staging, note):
    warnings = [text for _, text in repo.extract(archive["name"], paths, staging, note)]
    result = {"restored": 0, "beside": [], "failed": [], "warnings": warnings}
    files, old_home = staging / "files", archive["home"].strip("/")
    home = files / old_home if old_home else None
    if home and home.resolve() != home:   # a crafted backup could point elsewhere
        raise ValueError("This backup names an impossible home folder.")
    top = HOME
    if new_folder:
        top = beside(HOME / "Restored files", "from a backup,")
        top.mkdir(mode=0o700)
    # In a new folder, links from the backup are never followed. What was outside the home folder comes first, while that
    # folder is still empty, because its way there must not lead through such a link.
    for child in sorted(files.iterdir()):
        put_outside(child, home, top if new_folder else Path("/"), result, follow=not new_folder)
    if home and home.is_dir():
        put(home, top, result, follow=not new_folder)
    return result | {"folder": str(top)}


def remove(folder):
    """Delete the private folder, also the parts that were read-only in the backup."""
    for path, folders, _files in os.walk(folder):
        for f in folders:
            if not os.path.islink(os.path.join(path, f)):   # never change what a link points to
                os.chmod(os.path.join(path, f), 0o700)
    shutil.rmtree(folder, ignore_errors=True)
