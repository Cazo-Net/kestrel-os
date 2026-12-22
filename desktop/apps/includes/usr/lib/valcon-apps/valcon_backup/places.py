"""Where a backup can be: a disk, found by its UUID and mounted only while it is needed, or an SSH server."""
import contextlib
import json
import os
import re
import secrets
import subprocess

from .settings import HOME, RUN

FOLDER = "Valcon Backup"
WRITABLE = {"ext2", "ext3", "ext4", "btrfs", "xfs", "f2fs", "exfat", "vfat", "ntfs", "ntfs3"}
SMALLEST = 500_000_000
ELSEWHERE = ("/media/", "/run/media/", "/mnt")   # where disks are mounted that do not belong to the system
KEY = HOME / ".ssh/valcon_backup"


class PlaceError(Exception):
    """Something the user has to know, in words for the user."""


class Missing(PlaceError):
    """The disk is not connected."""


def run(*argv):
    return subprocess.run(argv, capture_output=True, text=True, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"})


def volumes():
    """Every file system that lsblk knows, with what the disk around it says about it.

    outside: the disk can be taken away. system: the running system uses another part of the same disk.
    """
    found = run("lsblk", "--json", "--bytes", "-o", "PATH,UUID,LABEL,FSTYPE,SIZE,FSAVAIL,MOUNTPOINTS,HOTPLUG,TRAN,MODEL,RO,PARTTYPENAME")
    try:
        tree = json.loads(found.stdout)["blockdevices"]
    except (ValueError, KeyError):
        return []

    def walk(nodes, above):
        for n in nodes:
            n["mounts"] = [m for m in n.get("mountpoints") or [] if m]
            n["tran"] = n.get("tran") or above.get("tran")
            n["outside"] = bool(n.get("hotplug") or n["tran"] == "usb" or above.get("outside"))
            n["model"] = (n.get("model") or above.get("model") or "").strip()
            yield n
            yield from walk(n.get("children") or [], n)
    known = []
    for disk in tree:
        parts = list(walk([disk], {}))
        system = any(not m.startswith(ELSEWHERE) for n in parts for m in n["mounts"])
        known += [n | {"system": system} for n in parts if n.get("uuid") and n.get("fstype")]
    return known


def usable(v):
    """Whether to offer this one. A disk that the system itself runs from is never offered."""
    return (v["fstype"] in WRITABLE and not v.get("ro") and int(v.get("size") or 0) >= SMALLEST and not v["system"]
            and (v["outside"] or bool(v["mounts"])) and v.get("parttypename") != "EFI System")


def disks():
    return [v for v in volumes() if usable(v)]


def disk_target(v):
    return {"kind": "disk", "uuid": v["uuid"], "name": v.get("label") or v["model"] or "USB disk"}


def find(uuid):
    for v in volumes():
        if v["uuid"] == uuid and usable(v):
            return v
    return None


def server_target(address, port, folder):
    """Check what the user typed. It ends up on ssh's command line, so only plain names pass."""
    m = re.fullmatch(r"([A-Za-z0-9_][A-Za-z0-9._-]*)@([A-Za-z0-9][A-Za-z0-9.-]*|\[[0-9A-Fa-f:.]+\])", address.strip())
    if not m:
        raise PlaceError("Write the server as name@address, for example anna@backup.example.org.")
    folder = folder.strip().rstrip("/")
    if not re.fullmatch(r"/?[\w.-]+(/[\w.-]+)*", folder, re.ASCII) or ".." in folder.split("/"):
        raise PlaceError("The folder can have letters, digits, dots, dashes and slashes, without spaces.")
    return {"kind": "server", "user": m[1], "host": m[2], "port": int(port), "folder": folder}


def name(target):
    return f"the disk “{target['name']}”" if target["kind"] == "disk" else f"the server {target['host']}"


def address(target):
    folder = target["folder"]
    return f"ssh://{target['user']}@{target['host']}:{target['port']}{folder if folder.startswith('/') else '/./' + folder}"


def ssh(target):
    """The ssh command for Borg. It asks nothing, and refuses a server whose key is unknown or changed."""
    key = f"-i '{KEY}' -o IdentitiesOnly=yes " if KEY.exists() and "'" not in str(KEY) else ""
    return f"ssh {key}-o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=20 -o ServerAliveInterval=30 -o ServerAliveCountMax=6"


def connect_command(target):
    """The command, run in a terminal, that shows the server's key, asks for its password once and allows our key."""
    if not KEY.exists():
        KEY.parent.mkdir(mode=0o700, exist_ok=True)
        made = run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "valcon-backup", "-f", str(KEY))
        if made.returncode:
            raise PlaceError("The key for the server could not be made: " + made.stderr.strip())
    host = target["host"].strip("[]")
    return ["ssh-copy-id", "-i", f"{KEY}.pub", "-p", str(target["port"]), f"{target['user']}@{host}"]


def link(uuid, mount):
    """A plain, lasting path to the disk. Borg gives a meaning to some characters that a disk's name can have."""
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    path, new = RUN / f"disk-{uuid}", RUN / f".disk-{secrets.token_hex(4)}"
    new.symlink_to(mount)
    new.replace(path)
    return path


@contextlib.contextmanager
def ready(target):
    """Gives the repository's address for Borg. A disk that was not mounted is mounted, and unmounted afterwards.

    Afterwards, its unplug is true when that worked, so that the disk can be unplugged.
    """
    if target["kind"] == "server":
        yield Address(address(target), ssh(target))
        return
    v = find(target["uuid"])
    if not v:
        raise Missing(f"Connect {name(target)}.")
    ours = not v["mounts"]
    if ours:
        done = run("udisksctl", "mount", "--no-user-interaction", "-b", v["path"])
        v = find(target["uuid"]) or v
        if not v["mounts"]:
            raise PlaceError(f"The disk “{target['name']}” could not be opened: {done.stderr.strip() or 'no reason given'}")
        ours = done.returncode == 0   # otherwise the desktop mounted it at the same moment
    value = Address(link(v["uuid"], v["mounts"][0]) / FOLDER)
    held = os.open(v["mounts"][0], os.O_RDONLY | os.O_DIRECTORY)   # so that nobody unmounts it between two steps
    try:
        yield value
    finally:
        os.close(held)
        if ours:
            value.unplug = run("udisksctl", "unmount", "--no-user-interaction", "-b", v["path"]).returncode == 0


class Address(str):
    def __new__(cls, text, rsh=""):
        self = super().__new__(cls, text)
        self.rsh, self.unplug = rsh, False
        return self
