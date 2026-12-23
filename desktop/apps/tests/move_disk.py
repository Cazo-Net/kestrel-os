#!/usr/bin/env python3
"""Move from Windows on a disk of its own, in a file, in the running system: python3 move_disk.py

../../tests/apps_test.py runs it in a virtual machine. It uses sudo, and adds bookmarks to the user's Firefox.
"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

HOME = os.environ["HOME"]
os.environ["QT_QPA_PLATFORM"] = "offscreen"
import test_move  # makes a home folder of its own

os.environ["HOME"] = HOME
sys.path.insert(0, "/usr/lib/valcon-apps")
from valcon_move import disk, files, firefox, worker

# What OneDrive writes for a file that is only on its server: the flags, and the mark that it needs OneDrive to open.
CLOUD = """import os, sys
flags = 0x401620.to_bytes(4, "little")
os.setxattr(sys.argv[1], "system.ntfs_attrib", flags)
os.setxattr(sys.argv[1], "system.ntfs_reparse_data", bytes.fromhex("1a6000900400000000000000"))
os.setxattr(sys.argv[1], "system.ntfs_attrib", flags)"""


def sudo(*argv):
    return subprocess.run(["sudo", *argv], check=True, capture_output=True, text=True).stdout.strip()


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


with tempfile.TemporaryDirectory(dir=HOME) as folder:
    image, root = pathlib.Path(folder) / "windows.img", pathlib.Path(folder) / "windows"
    with image.open("wb") as f:
        f.truncate(2500 << 20)
    root.mkdir()
    sudo("mkntfs", "-q", "-F", "-f", "-L", "Test Windows", str(image))
    sudo("mount", "-t", "ntfs-3g", "-o", f"loop,uid={os.getuid()}", str(image), str(root))
    try:
        cloud = test_move.a_windows(root) / "Pictures/only in the cloud.jpg"
        with cloud.open("wb") as f:
            f.truncate(3_000_000)
        sudo("python3", "-c", CLOUD, str(cloud))
    finally:
        sudo("umount", str(root))
    before = sha256(image)
    loop = sudo("losetup", "-f", "--show", str(image))
    try:
        time.sleep(3)
        found = next(d for d in disk.candidates() if d["path"] == loop)
        anna = disk.people(disk.mount(loop))[0]
        got = files.copy([pair for pairs in files.sources(anna).values() for pair in pairs])
        marks = worker.read_bookmarks(anna)
        # ntfs-3g makes the two links in a way of its own. With Linux 7 the disk is opened by ntfs-3g too, which knows them:
        # 5 files copied, 2 only in OneDrive. Linux 6.12's ntfs3 reads them as small files: 7 copied, 1 only in OneDrive.
        print(json.dumps([anna.name, got["copied"], got["linked"], got["failed"], firefox.put(marks), firefox.put(marks)]))
        disk.close(loop)
    finally:
        sudo("losetup", "-d", loop)
    print("unchanged" if sha256(image) == before else "the disk changed")
