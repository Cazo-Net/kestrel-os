"""Finds a disk with Windows, or a copy of one, and opens it read-only."""
import json
import os
import re
import subprocess
import time
from pathlib import Path

ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"}
NOBODY = {"public", "default", "default user", "all users", "defaultuser0", "wdagutilityaccount", "defaultapppool"}
READABLE = ("ntfs", "ntfs3", "exfat", "vfat", "ext4", "btrfs", "BitLocker")


class DiskError(Exception):
    """Something the user has to know, in words for the user."""


def run(*argv, **more):
    return subprocess.run(argv, capture_output=True, text=True, env=ENV, **more)


def parts():
    """The file systems that lsblk knows, each with its disk's model. Only with NAME does it say what is on what."""
    try:
        tree = json.loads(run("lsblk", "--json", "--bytes", "-o", "NAME,PATH,LABEL,FSTYPE,SIZE,MOUNTPOINTS,MODEL,PARTTYPENAME,TYPE").stdout)["blockdevices"]
    except (ValueError, KeyError):
        return []

    def walk(nodes, model):
        for n in nodes:
            n["model"] = (n.get("model") or model or "").strip()
            n["mounts"] = [m for m in n.get("mountpoints") or [] if m]
            yield n
            yield from walk(n.get("children") or [], n["model"])
    return list(walk(tree, ""))


def people(root):
    """The home folders of a Windows on this disk."""
    try:
        found = [p for p in (Path(root) / "Users").iterdir() if os.path.isdir(p) and not p.is_symlink() and p.name.lower() not in NOBODY and not p.name.startswith(".")]
    except OSError:
        return []
    # os.path, because Path's own tests raise an error in a folder that this user may not open
    return sorted((p for p in found if os.path.exists(p / "NTUSER.DAT") or any(os.path.isdir(p / f) for f in ("Documents", "Desktop", "Pictures"))), key=lambda p: p.name.lower())


def candidates():
    """What may hold Windows: every disk with its file system that is not one of Valcon's own, the likely ones first."""
    found = []
    for n in parts():
        kind = n.get("fstype") or ""
        if kind not in READABLE or "recovery" in (n.get("parttypename") or "").lower() or int(n.get("size") or 0) < 2 << 30:
            continue
        inside = [c for c in n.get("children") or []]
        if n["mounts"]:
            if any(m in ("/", "/boot", "/home", "/usr", "/var") or m.startswith(("/run/live", "/boot")) for m in n["mounts"]) or not people(n["mounts"][0]):
                continue
        elif kind not in ("ntfs", "ntfs3", "BitLocker") or kind == "BitLocker" and inside:  # an unlocked one is in the list itself
            continue
        found.append({"path": n["path"], "name": n.get("label") or "Windows disk", "model": n["model"], "size": int(n["size"]), "locked": kind == "BitLocker",
                      "mount": n["mounts"][0] if n["mounts"] else ""})
    return sorted(found, key=lambda d: (not d["mount"], -d["size"]))


def unlock(path, key):
    """Open a disk that BitLocker locks, with its password or its recovery key. Returns the path of what is inside."""
    from gi.repository import Gio, GLib  # udisksctl takes a key only on a terminal, or in a file for other kinds of locks

    def ask(where, what, call, kinds, *values):
        return bus.call_sync("org.freedesktop.UDisks2", where, f"org.freedesktop.{what}", call, GLib.Variant(kinds, values), None, Gio.DBusCallFlags.NONE, 10 * 60 * 1000, None).unpack()

    key = key.strip()
    if len(digits := re.sub(r"[\s-]", "", key)) == 48 and digits.isdecimal():
        key = "-".join(digits[i:i + 6] for i in range(0, 48, 6))
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        found = ask("/org/freedesktop/UDisks2/Manager", "UDisks2.Manager", "ResolveDevice", "(a{sv}a{sv})", {"path": GLib.Variant("s", path)}, {})[0]
        inside = ask(found[0], "UDisks2.Encrypted", "Unlock", "(sa{sv})", key, {"read-only": GLib.Variant("b", True)})[0]
        return bytes(ask(inside, "DBus.Properties", "Get", "(ss)", "org.freedesktop.UDisks2.Block", "Device")[0]).rstrip(b"\0").decode()
    except IndexError:
        raise DiskError("The disk is gone. Connect it again.") from None
    except GLib.Error as e:
        if "NotAuthorized" in e.message:
            raise DiskError("Opening the disk needs your password.") from None
        raise DiskError("This key doesn't open the disk. Use the BitLocker password, or the recovery key with its 48 digits.") from None


def mount(path):
    """Mount it so that nothing on it can change, and return the folder."""
    for _ in range(20):  # a disk that was just unlocked is not known at once
        done = run("udisksctl", "mount", "-b", path, "-o", "ro")
        if "Error looking up object" not in done.stderr:
            break
        time.sleep(.3)
    for n in parts():
        if n["mounts"] and Path(n["path"]).resolve() == Path(path).resolve():  # /dev/dm-0 is /dev/mapper/… there
            return n["mounts"][0]
    if "NotAuthorized" in done.stderr:
        raise DiskError("Opening the disk needs your password.")
    if "wrong fs type" in done.stderr:
        raise DiskError("The files on this disk can't be read. Start Windows and let it check the disk, or connect another one.")
    raise DiskError("The disk could not be opened. " + (done.stderr.strip().rpartition(": ")[2] or "No reason was given."))


def close(path, locked=""):
    """Take back what unlock and mount did. locked: the BitLocker partition around path."""
    run("udisksctl", "unmount", "-b", path)
    if locked:
        run("udisksctl", "lock", "-b", locked)
