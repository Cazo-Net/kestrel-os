"""The models on this computer: see them, download one, choose one, remove one.

Only this file uses the network, and only when the user asks for a download. The model itself
runs in a sandbox without it. A model from the list is pinned by its SHA-256. A file that the
user adds is their own choice; it runs in the same sandbox.
"""
import fcntl
import hashlib
import os
import shutil
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path

from . import config

SPARE = 500_000_000  # bytes to leave free on the disk


class Cancelled(Exception):
    pass


def total_memory():
    """The computer's memory in GB, as it is sold: 8 for a machine that reports a little less."""
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30)
    except (OSError, ValueError):
        return 0


@dataclass
class Entry:
    name: str           # the name in the list, or the path of the user's own file
    title: str
    size: int           # bytes
    memory: int         # GB that the computer should have, 0 where nothing is known
    about: str
    path: Path = None   # None while it is not on this computer
    removable: bool = False
    partial: int = 0    # bytes of a download that stopped half way


def folder():
    """Where the user's downloads go. The folders before it belong to the system."""
    return config.MODEL_DIRS[-1]


def entries(chosen=None):
    """Every model in the list, and the user's own file if that is the one in use."""
    found = []
    for name, m in config.models().items():
        e = Entry(name, m["title"], m["size"], m["memory"], m.get("about", ""))
        try:
            e.path = config.model_path(name)
        except config.ConfigError:
            try:
                e.partial = (folder() / (m["file"] + ".part")).stat().st_size
            except OSError:
                pass
        e.removable = bool(e.path and e.path.parent == folder()) or bool(e.partial)
        found.append(e)
    for path in own_files(chosen):
        try:
            size = path.stat().st_size
        except OSError:
            continue
        found.append(Entry(str(path), path.stem, size, 0, f"Your own file, {path}", path))
    return found


def own_files(chosen=None):
    """Model files that the user put in their models folder, and the chosen one wherever it is."""
    listed = {m["file"] for m in config.models().values()}
    paths = sorted(p for p in folder().glob("*.gguf") if p.name not in listed and p.is_file())
    if chosen and "/" in chosen and (path := Path(chosen).expanduser()).is_file() and path not in paths:
        paths.append(path)
    return paths


def check_file(path):
    """A path that the user gave for their own model, or ConfigError."""
    path = Path(path).expanduser().resolve()
    try:
        with open(path, "rb") as f:
            magic = f.read(4)
    except OSError as e:
        raise config.ConfigError(f"{path} cannot be read: {e.strerror}") from e
    if magic != b"GGUF":
        raise config.ConfigError(f"{path.name} is not a model file. Hakyon reads .gguf files.")
    return path


def listed(name):
    known = config.models()
    if name not in known:
        raise config.ConfigError(f"Choose from: {', '.join(known)}")
    return known[name]


def download(name, progress=lambda done, size: None, cancelled=lambda: False):
    """Fetch a model from the list and check it. A stopped download goes on where it was."""
    m = listed(name)
    target = folder() / m["file"]
    folder().mkdir(parents=True, exist_ok=True)
    part = folder() / (m["file"] + ".part")
    with open(part, "ab") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise config.ConfigError("This model is being downloaded already.") from None
        done = f.tell()
        if done > m["size"]:
            done = f.truncate(0)
        free = shutil.disk_usage(folder()).free
        if free < m["size"] - done + SPARE:
            raise config.ConfigError(f"There is not enough room. The download needs {(m['size'] - done) / 1e9:.1f} GB "
                                     f"and {free / 1e9:.1f} GB is free.")
        try:
            if done < m["size"]:
                fetch(m, f, done, progress, cancelled)
            f.flush()
            if digest(part, cancelled) != m["sha256"]:
                part.unlink()
                raise config.ConfigError("The download does not match its checksum, so it was deleted.")
        except (OSError, HTTPException) as e:
            raise config.ConfigError(f"The download stopped: {getattr(e, 'reason', e)}. Start it again to go on.") from e
        part.rename(target)
    return target


def fetch(m, f, done, progress, cancelled):
    import urllib.request   # not above: it would hold up the window
    request = urllib.request.Request(m["url"], headers={"Range": f"bytes={done}-"} if done else {})
    with urllib.request.urlopen(request, timeout=60) as r:
        if done and r.status != 206:  # the server sends the whole file again
            done = f.truncate(0)
        while block := r.read1(1 << 16):     # what has come so far: read() would lose up to a megabyte at each cut
            if cancelled():
                raise Cancelled
            done += len(block)
            if done > m["size"]:
                f.truncate(0)
                raise config.ConfigError("The server sent more than the model's size, so the download was dropped.")
            f.write(block)
            progress(done, m["size"])


def digest(path, cancelled):
    found = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(1 << 22):
            if cancelled():
                raise Cancelled
            found.update(block)
    return found.hexdigest()


def add(path, settings):
    """Keep a model file of the user's own in the list, and choose it. The file stays where it is."""
    path = check_file(path)
    if path.name in {m["file"] for m in config.models().values()}:
        raise config.ConfigError("A model with that file name is in the list already. Get it there.")
    link = folder() / path.name
    if path.parent != folder():
        folder().mkdir(parents=True, exist_ok=True)
        if link.is_symlink():
            link.unlink()
        elif link.exists():
            raise config.ConfigError(f"There is a model called {path.stem} already.")
        link.symlink_to(path)
    config.save("model", str(link))
    settings["model"] = str(link)
    return link


def use(name, settings):
    """Choose a model for this user. name is from the list, or the path of their own file."""
    if "/" in name:
        check_file(name)
    else:
        listed(name)
        config.model_path(name)  # it has to be on this computer
    config.save("model", name)
    settings["model"] = name


def remove(name, settings):
    """Delete a model that the user downloaded. What came with the system stays."""
    if name == settings["model"]:
        raise config.ConfigError("That is the model in use. Choose another one first.")
    if "/" in name:
        path = Path(name)
        if path.parent != folder() or not (path.is_file() or path.is_symlink()):
            raise config.ConfigError("Valcon only removes models in its own folder.")
        path.unlink()  # for an added file this is the link, and the file stays
        return
    m = listed(name)
    removed = False
    for path in (folder() / m["file"], folder() / (m["file"] + ".part")):
        if path.exists():
            path.unlink()
            removed = True
    if not removed:
        raise config.ConfigError("That model is part of the system, or is not on this computer.")
