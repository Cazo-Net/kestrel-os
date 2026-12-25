"""Disks, free space and what can be cleared."""
import contextlib
import fcntl
import json
import os
import pathlib
import shutil

from system import Failed, as_admin, as_root, has, open_app, run
from pages.updates import day
from widgets import Page, Row, button, in_background

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QProgressBar

HOME = pathlib.Path.home()
SKIP = ("/boot", "/run/live", "/usr/lib/live", "/snap")
CHECKER = "/usr/lib/valcon-settings/disk-check"
CHECKED = pathlib.Path("/var/lib/valcon-disk-check/state.json")
CHECKING = pathlib.Path("/run/valcon-disk-check/progress")


def words_for(size):
    for unit in ("B", "kB", "MB", "GB"):
        if size < 1000:
            return f"{size:.0f} {unit}"
        size /= 1000
    return f"{size:.1f} TB"


def places():
    """Everything mounted that can hold files, with its size and free space."""
    found = []
    tree = json.loads(run("lsblk", "--json", "--bytes", "-o", "NAME,PATH,LABEL,MOUNTPOINTS,FSTYPE,RM,HOTPLUG,MODEL"))["blockdevices"]

    def walk(devices, model, removable, disk="", locked=""):
        for device in devices:
            name, gone = device.get("model") or model, removable or device["rm"] or device["hotplug"]
            # An installed Valcon has its disk in several places, and lsblk lists them in any order. "/" comes first here.
            where = sorted(m for m in device.get("mountpoints") or [] if m and not m.startswith(SKIP) and m != "[SWAP]")
            use = None
            with contextlib.suppress(OSError):   # another person's stick, or a disk that was pulled out. The others still show
                use = shutil.disk_usage(where[0]) if where else None
            if use:
                found.append({"path": device["path"], "where": where[0], "name": device["label"] or ("System" if where[0] == "/" else name or where[0]),
                              "total": use.total, "free": use.free, "removable": bool(gone),
                              "disk": disk or device["path"], "locked": locked})
            walk(device.get("children") or [], name, gone, disk or device["path"], device["path"] if device.get("fstype") == "crypto_LUKS" else "")
    walk(tree, "", False)
    if not any(place["where"] == "/" for place in found):   # the live system keeps its changes in memory
        use = shutil.disk_usage("/")
        found.insert(0, {"path": "", "where": "/", "name": "System, in memory", "total": use.total, "free": use.free, "removable": False, "disk": "", "locked": ""})
    return found


def eject(place):
    """Close a stick or a disk the way Valcon Files does: write everything, lock it if it is encrypted, and switch it off."""
    try:
        run("udisksctl", "unmount", "-b", place["path"], timeout=600)      # a slow stick may have much to write
    except Failed as error:
        raise Failed(f"A file on “{place['name']}” is still open. Close it and try again." if "busy" in str(error) else str(error)) from None
    if place["locked"]:
        run("udisksctl", "lock", "-b", place["locked"])
    if any(other["disk"] == place["disk"] for other in places()):
        return f"“{place['name']}” is closed. Another part of the same disk is still open."
    udisks, block = "org.freedesktop.UDisks2", "/org/freedesktop/UDisks2/block_devices/" + place["disk"].removeprefix("/dev/")
    with contextlib.suppress(Failed, ValueError, KeyError):        # not every stick can be switched off, and it is safe already
        drive = json.loads(run("busctl", "--json=short", "get-property", udisks, block, f"{udisks}.Block", "Drive"))["data"]
        fixed = json.loads(run("busctl", "--json=short", "get-property", udisks, drive, f"{udisks}.Drive", "MediaRemovable"))["data"] is False
        run("busctl", "call", udisks, drive, f"{udisks}.Drive", "PowerOff" if fixed else "Eject", "a{sv}", "0")
    return f"You can take out “{place['name']}” now."


def disk_check():
    """What the monthly check found, or None where the disk has no checksums. Only administrators may read the names of damaged files."""
    if not has(CHECKER) or run("findmnt", "-nro", "FSTYPE", "/", check=False) != "btrfs":
        return None
    found = {"running": None}
    try:
        found |= json.loads(CHECKED.read_text())
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        found["unknown"] = True
    if CHECKING.parent.is_dir():       # systemd makes it before the check starts, and removes it after
        found["running"] = "0"
        with contextlib.suppress(OSError):
            found["running"] = CHECKING.read_text().strip() or "0"
    found["home"] = home_has_checksums()
    return found


def home_has_checksums():
    """Can the check see a silent change in the user's own files? Not in an installed Valcon: finish-install marks the home
    folders with "chattr +C", which keeps games and virtual disks fast and leaves their files without checksums. Not on another disk either."""
    if run("findmnt", "-nro", "UUID", "-T", HOME, check=False) != run("findmnt", "-nro", "UUID", "-M", "/", check=False):
        return False
    try:
        folder = os.open(HOME, os.O_RDONLY)
    except OSError:
        return False
    try:
        return not int.from_bytes(fcntl.ioctl(folder, 0x80086601, bytes(8))[:4], "little") & 0x800000  # FS_IOC_GETFLAGS, FS_NOCOW_FL
    except OSError:
        return False
    finally:
        os.close(folder)


def no_damage(when, repaired, home):
    """The words for a check that found nothing, which say what it could not see."""
    again = " Something was damaged and could be repaired. If that happens again, the disk or the memory is failing." if repaired else ""
    if home:
        return f"No damage on {day(when)}.{again} Checked by itself once a month."
    return (f"No damage on {day(when)} in Valcon and its programs.{again} Your own files are different: the check finds one that can no longer "
            "be read, but not one whose content changed by itself. Only a backup protects them. Checked by itself once a month.")


def folder_size(folder):
    size = 0
    for path in folder.rglob("*"):
        try:
            size += path.lstat().st_size
        except OSError:
            pass   # gone meanwhile, or not ours to read
    return size


def empty_trash():
    run("ktrash6", "--empty", timeout=600)


def clear_thumbnails():
    folder = HOME / ".cache/thumbnails"
    if folder.is_dir() and not folder.is_symlink():
        shutil.rmtree(folder)


class Storage(Page):
    name, title, icon, again = "storage", "Storage", "drive-harddisk-symbolic", 0
    also = ("disk", "disks")
    note = "Free space, disks and USB sticks."
    words = "disk drive space usb stick partition trash clean cleanup format"
    more = (("kcm_disks", "Disk health"), ("kcm_trash", "How long the trash keeps files"), ("kcm_solid_actions", "When a disk is connected"),
            ("kcm_baloofile", "File search index"), ("kcm_bolt", "Thunderbolt devices"))

    running = False

    def build(self):
        self.disks = self.card("Disks")
        self.health = self.card("Disk check")
        self.check = self.health.row("Look for damaged data", "", button("Check now", self.turn_check), words="scrub btrfs checksum error broken health verify", icon="heartbeat")
        self.damage = self.card()
        self.look = QTimer(self, interval=2000)     # while a check runs
        self.look.timeout.connect(lambda: in_background(disk_check, lambda found, error: error or self.show_check(found)))
        card = self.card("Free up space")
        self.trash = card.row("Trash", "", button("Empty", self.empty), words="delete recycle bin")
        self.pictures = card.row("Small previews of pictures", "Made again when they are needed.",
                                 button("Clear", lambda: self.do(clear_thumbnails)), words="thumbnails cache", advanced=True)
        self.packages = card.row("Downloaded update files", "", button("Clear", lambda: self.do(lambda: as_admin("updates", "clean"))),
                                 words="apt cache packages", advanced=True)
        card = self.card()
        self.tool = card.row("Partitions and formatting", "Erase, resize or format a disk. Mistakes there can't be undone.",
                             button("Open", lambda: self.do(lambda: open_app("partitionmanager"))), words="format erase gparted management", advanced=True)

    def load(self):
        trash = HOME / ".local/share/Trash/files"
        return {"places": places(), "trash": folder_size(trash), "pictures": folder_size(HOME / ".cache/thumbnails"),
                "packages": folder_size(pathlib.Path("/var/cache/apt/archives")), "tool": has("partitionmanager"), "check": disk_check()}

    def show_state(self, state):
        rows = []
        for place in state["places"]:
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(round(1000 * (1 - place["free"] / max(place["total"], 1))))
            bar.setTextVisible(False)
            row = Row(place["name"], f"{words_for(place['free'])} free of {words_for(place['total'])}, {place['where']}",
                      icon="drive-removable-media" if place["removable"] else "drive-harddisk")
            row.lines.addWidget(bar)
            row.line.addWidget(button("Show files", lambda p=place: self.do(lambda: open_app("valcon-files", p["where"]))))
            if place["removable"]:
                row.line.addWidget(button("Eject", lambda p=place: self.do(lambda: eject(p), self.say, wait="Writing what is left …")))
            rows.append(row)
        self.disks.replace_rows(rows)
        for row, size in ((self.trash, state["trash"]), (self.packages, state["packages"])):
            row.set_note(words_for(size) if size else "Empty")
            row.control.setEnabled(size > 0)
        self.pictures.set_note(f"{words_for(state['pictures'])}, made again when needed.")
        self.tool.set_available(state["tool"])

        self.show_check(state["check"])

    def hideEvent(self, event):
        super().hideEvent(event)
        self.look.stop()

    def show_check(self, found):
        self.health.set_available(found is not None)
        if found is None:
            self.damage.set_available(False)
            return
        self.running = found["running"] is not None
        self.check.control.setText("Stop" if self.running else "Check now")
        bad, when = found.get("bad", 0), found.get("finished")
        if self.running:
            note = f"Reading the whole disk, {found['running']} % done. You can go on working."
        elif found.get("unknown"):
            note = "Once a month. Only an administrator sees the result."
        elif not when:
            note = "Not checked yet. Valcon does it by itself once a month, while the computer is plugged in."
        elif bad:
            note = (f"{'One damaged place' if bad == 1 else f'{bad} damaged places'} on {day(when)}, which Valcon can't repair. Make a backup now, "
                    "and bring damaged files back from an older one. If it happens again, the disk or the memory is failing.")
        else:
            note = no_damage(when, found.get("repaired"), found.get("home"))
        self.check.set_note(note)
        files = found.get("files", []) if bad and not self.running else []
        self.damage.set_available(files)
        self.damage.replace_rows([Row("Damaged file", path, icon="file-text") for path in files])
        if self.running and self.isVisible():
            self.look.start()
        else:
            self.look.stop()

    def turn_check(self):
        change = "stop" if self.running else "start"
        self.do(lambda: as_root(CHECKER, change))

    def empty(self):
        if self.sure("Empty the trash?", "The files in it are deleted for good.", "Empty"):
            self.do(empty_trash)
