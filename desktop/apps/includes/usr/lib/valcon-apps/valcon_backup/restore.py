"""Brings files back without losing any that are there now.

Borg writes into a new private folder first. Only when that worked are the files moved to their
place. A file that exists and differs is kept beside the restored one, under another name.
"""
import datetime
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
    return stat.S_ISREG(x.st_mode) and filecmp.cmp(a, b, shallow=False)


def beside(path, why):
    """A free name next to path."""
    day = datetime.date.today().isoformat()
    for n in range(1, 10000):
        stem, dot = (path.name, "") if path.is_dir() and not path.is_symlink() else (path.stem, path.suffix)
        new = path.with_name(f"{stem} ({why} {day}{f', {n}' if n > 1 else ''}){dot}")
        if not os.path.lexists(new):
            return new
    raise FileExistsError(path)


def put(source, target, result):
    if not os.path.lexists(target):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(source, target)
        result["restored"] += 1
    elif source.is_dir() and not source.is_symlink() and target.is_dir():
        if is_vault(source) or is_vault(target):
            # Files of two states of a vault must never be mixed, so it stays whole
            if not same(source, target):
                new = beside(target, "restored")
                shutil.move(source, new)
                result["restored"] += 1
                result["beside"].append(str(new))
            return
        source.chmod(0o700)
        for child in sorted(source.iterdir()):
            put(child, target / child.name, result)
    elif not same(source, target):
        old = beside(target, "before restore")
        target.rename(old)
        shutil.move(source, target)
        result["restored"] += 1
        result["beside"].append(str(old))


def restore(repo, archive, paths, new_folder, note=None):
    """Restore paths, or everything without any, from an archive of repo.archives().

    Returns the folder, how many items came back, what was kept beside them, and Borg's warnings.
    """
    staging = Path(tempfile.mkdtemp(prefix=".valcon-restore-", dir=HOME))
    try:
        result = {"restored": 0, "beside": [], "warnings": repo.extract(archive["name"], paths, staging, note)}
        top = HOME
        if new_folder:
            top = beside(HOME / "Restored files", "from a backup,")
            top.mkdir(mode=0o700)
        old_home = archive["home"].strip("/")
        home = staging / old_home if old_home else staging
        if home.resolve() != staging.resolve() / old_home:   # a crafted backup could point elsewhere
            raise ValueError("This backup names an impossible home folder.")
        if old_home and home.is_dir():
            put(home, top, result)
        for child in sorted(staging.iterdir()):
            put_outside(child, home if old_home else None, Path(top if new_folder else "/"), result)
        return result | {"folder": str(top)}
    finally:
        remove(staging)


def put_outside(source, home, top, result):
    """Restore what was not in the home folder. The folders above home itself are only a way to it."""
    if source == home:
        return
    if home and home.is_relative_to(source):
        for child in sorted(source.iterdir()):
            put_outside(child, home, top / source.name, result)
    else:
        put(source, top / source.name, result)


def remove(folder):
    """Delete the private folder, also the parts that were read-only in the backup."""
    for path, _folders, _files in os.walk(folder):
        os.chmod(path, 0o700)
    shutil.rmtree(folder, ignore_errors=True)
