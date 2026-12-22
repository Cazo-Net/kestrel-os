"""Disks, free space and what can be cleared."""
import json
import pathlib
import shutil

from system import as_admin, has, open_app, run
from widgets import Page, Row, button

from PySide6.QtWidgets import QProgressBar

HOME = pathlib.Path.home()
SKIP = ("/boot", "/run/live", "/usr/lib/live", "/snap")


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

    def walk(devices, model, removable):
        for device in devices:
            name, gone = device.get("model") or model, removable or device["rm"] or device["hotplug"]
            # An installed Valcon has its disk in several places, and lsblk lists them in any order. "/" comes first here.
            where = sorted(m for m in device.get("mountpoints") or [] if m and not m.startswith(SKIP) and m != "[SWAP]")
            if where:
                use = shutil.disk_usage(where[0])
                found.append({"path": device["path"], "where": where[0], "name": device["label"] or ("System" if where[0] == "/" else name or where[0]),
                              "total": use.total, "free": use.free, "removable": bool(gone)})
            walk(device.get("children") or [], name, gone)
    walk(tree, "", False)
    if not any(place["where"] == "/" for place in found):   # the live system keeps its changes in memory
        use = shutil.disk_usage("/")
        found.insert(0, {"path": "", "where": "/", "name": "System, in memory", "total": use.total, "free": use.free, "removable": False})
    return found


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
    words = "disk drive space usb stick partition trash clean format"
    more = (("kcm_disks", "Disk health"), ("kcm_trash", "How long the trash keeps files"), ("kcm_solid_actions", "When a disk is connected"),
            ("kcm_baloofile", "File search index"), ("kcm_bolt", "Thunderbolt devices"))

    def build(self):
        self.disks = self.card("Disks")
        card = self.card("Free up space")
        self.trash = card.row("Trash", "", button("Empty", self.empty), words="delete recycle bin")
        self.pictures = card.row("Small previews of pictures", "Made again when they are needed.",
                                 button("Clear", lambda: self.do(clear_thumbnails)), words="thumbnails cache", advanced=True)
        self.packages = card.row("Downloaded update files", "", button("Clear", lambda: self.do(lambda: as_admin("updates", "clean"))),
                                 words="apt cache packages", advanced=True)
        card = self.card()
        self.tool = card.row("Partitions and formatting", "Erase, resize or format a disk. Mistakes there can't be undone.",
                             button("Open", lambda: self.do(lambda: open_app("partitionmanager"))), words="format erase gparted", advanced=True)

    def load(self):
        trash = HOME / ".local/share/Trash/files"
        return {"places": places(), "trash": folder_size(trash), "pictures": folder_size(HOME / ".cache/thumbnails"),
                "packages": folder_size(pathlib.Path("/var/cache/apt/archives")), "tool": has("partitionmanager")}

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
                row.line.addWidget(button("Eject", lambda p=place: self.do(lambda: run("udisksctl", "unmount", "-b", p["path"]))))
            rows.append(row)
        self.disks.replace_rows(rows)
        for row, size in ((self.trash, state["trash"]), (self.packages, state["packages"])):
            row.set_note(words_for(size) if size else "Empty")
            row.control.setEnabled(size > 0)
        self.pictures.set_note(f"{words_for(state['pictures'])}, made again when needed.")
        self.tool.set_available(state["tool"])

    def empty(self):
        if self.sure("Empty the trash?", "The files in it are deleted for good.", "Empty"):
            self.do(empty_trash)
