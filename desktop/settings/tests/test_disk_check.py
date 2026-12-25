#!/usr/bin/env python3
"""The monthly check of the disk. As root it also damages a file on a small Btrfs disk of its own and looks whether the check finds it."""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("disk_check", str(PROGRAM / "disk-check"))
d = importlib.util.module_from_spec(importlib.util.spec_from_loader("disk_check", loader))
loader.exec_module(d)

KERNEL = """BTRFS error (device dm-0): scrub: unable to fixup (regular) error at logical 65011712 on dev /dev/dm-0 physical 106954752
BTRFS warning (device dm-0): scrub: checksum error at logical 65011712 on dev /dev/dm-0, physical 106954752 root 256 inode 259 offset 1048576 length 4096 links 1 (path: usr/bin/a (b).txt)
BTRFS warning (device dm-0): scrub: checksum error at logical 65011712 on dev /dev/dm-0, physical 106954752 root 300 inode 259 offset 1048576 length 4096 links 1 (path: usr/bin/a (b).txt)
BTRFS warning (device dm-0): scrub: checksum error at logical 75011712 on dev /dev/dm-0, physical 206954752 root 257 inode 9 offset 0 length 4096 links 1 (path: ana/x)
"""
MOUNTS = r"""22 1 0:20 /@ / rw,noatime shared:1 - btrfs /dev/mapper/luks rw,compress=zstd:1,subvolid=256,subvol=/@
23 22 0:20 /@home /home rw - btrfs /dev/mapper/luks rw,subvolid=257,subvol=/@home
24 22 0:20 /@home /mnt/other\040home rw - btrfs /dev/mapper/luks rw,subvolid=257,subvol=/@home
25 22 0:5 / /proc rw - proc proc rw
"""


def run(*command):
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()


class Reading(unittest.TestCase):
    def test_names_files_as_the_user_knows_them(self):
        mounts = d.subvolumes(MOUNTS)
        self.assertEqual(mounts, {"256": "/", "257": "/home"})
        self.assertEqual(d.damaged_files(KERNEL, mounts), ["/usr/bin/a (b).txt", "/home/ana/x"])

    def test_battery(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)

            def supply(name, **values):
                (folder / name).mkdir(exist_ok=True)
                for key, value in values.items():
                    (folder / name / key).write_text(value + "\n")
            self.assertFalse(d.on_battery(folder))      # a desktop computer
            supply("mouse", type="Battery", scope="Device")
            self.assertFalse(d.on_battery(folder))
            supply("BAT0", type="Battery")
            supply("AC", type="Mains", online="0")
            self.assertTrue(d.on_battery(folder))
            supply("ucsi", type="USB", online="1")
            self.assertFalse(d.on_battery(folder))

    def test_only_when_a_month_has_passed(self):
        for finished, battery, expected in ((0, False, 1), (0, True, 0), (d.time.time() - 86400, False, 0), (d.time.time() - 31 * 86400, False, 1),
                                           (d.time.time() + 365 * 86400, False, 1)):   # the clock was wrong then
            with mock.patch.object(d, "check") as check, mock.patch.object(d, "remind"), mock.patch.object(d, "possible", return_value=True), \
                    mock.patch.object(d, "load", return_value={"finished": finished}), mock.patch.object(d, "on_battery", return_value=battery), \
                    mock.patch.object(d.os, "geteuid", return_value=0), mock.patch.dict(d.os.environ), mock.patch.object(sys, "argv", ["x", "auto"]):
                d.main()
            self.assertEqual(check.call_count, expected)


@unittest.skipIf(os.geteuid(), "needs root")
class RealDisk(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.image, self.place = self.folder / "disk", self.folder / "place"
        self.place.mkdir()
        run("truncate", "-s", "300M", self.image)
        run("mkfs.btrfs", "-q", "-m", "dup", self.image)
        self.attach()
        self.addCleanup(lambda: self.detach())
        for name, value in (("PLACE", str(self.place)), ("STATE", self.folder / "state/state.json"), ("TOLD", self.folder / "told")):
            patch = mock.patch.object(d, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def attach(self):
        self.loop = run("losetup", "-f", "--show", self.image)
        run("mount", "-o", "compress=no", self.loop, self.place)

    def detach(self):
        run("umount", self.place)
        run("losetup", "-d", self.loop)

    def damage(self, piece):
        """In the last place where it is on the disk. The tables are there twice, and older ones before them."""
        self.detach()
        with open(self.image, "r+b") as disk:
            data = disk.read()
            at = data.rfind(piece)
            self.assertGreater(at, 0)
            disk.seek(at)
            disk.write(b"\xff" * 64)
        self.attach()

    def result(self):
        with mock.patch.object(d, "remind"):
            d.check(calm=True)
        self.assertEqual(d.STATE.stat().st_mode & 0o777, 0o640)
        return json.loads(d.STATE.read_text())

    def test_finds_a_damaged_file(self):
        content = os.urandom(2 << 20)
        (self.place / "plan of today").write_bytes(content)
        os.sync()
        found = self.result()
        self.assertEqual((found["bad"], found["repaired"], found["files"]), (0, 0, []))
        self.damage(content[1 << 20:(1 << 20) + 512])
        found = self.result()
        self.assertEqual((found["bad"], found["repaired"]), (1, 0))
        self.assertEqual(found["files"], [str(self.place / "plan of today")])

    def test_repairs_the_tables(self):
        (self.place / "a-name-that-is-only-in-the-tables").touch()
        os.sync()
        self.damage(b"a-name-that-is-only-in-the-tables")
        found = self.result()
        self.assertEqual(found["bad"], 0)
        self.assertGreater(found["repaired"], 0)


if __name__ == "__main__":
    unittest.main()
