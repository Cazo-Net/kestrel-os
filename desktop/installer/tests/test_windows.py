"""The checks that protect Windows and notice Debian, on small NTFS files. Needs ntfs-3g and dosfstools; run as python3 test_windows.py"""
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "includes/usr/share/valcon"))
import windows_disks as w


def problem(state, choice="alongside", **more):
    return w.problem([{"path": "/dev/sda3", "disk": "/dev/sda", "type": "ntfs", "table": "gpt", "size": 2**36, "state": state, **more}], choice)


def lsblk(name, parttype, disk="/dev/sda", fstype="vfat", mountpoint=None):
    return {"name": name, "pkname": disk, "fstype": fstype, "parttype": parttype, "mountpoint": mountpoint}


class States(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.disk = f"{self.folder.name}/ntfs"
        with open(self.disk, "wb") as f:
            f.truncate(256 * 2**20)
        subprocess.run(["mkntfs", "-Q", "-F", "-q", self.disk], check=True, capture_output=True)

    def test_healthy(self):
        self.assertEqual(w.state(self.disk), 0)

    def test_hibernated(self):
        saved = pathlib.Path(self.folder.name, "hiberfil.sys")
        saved.write_bytes(b"HIBR" + bytes(8188))
        subprocess.run(["ntfscp", "-q", "-f", self.disk, saved, "hiberfil.sys"], check=True)
        self.assertEqual(w.state(self.disk), w.HIBERNATED)

    def test_waits_for_a_disk_check(self):
        # Making it smaller sets the same mark that Windows sets when it wants to check the disk.
        subprocess.run(["ntfsresize", "--force", "--force", "--no-progress-bar", "--size", "128M", self.disk], check=True, capture_output=True)
        self.assertEqual(w.state(self.disk), w.CHECK_DUE)


class Problems(unittest.TestCase):
    def test_healthy_goes_on(self):
        self.assertIsNone(problem(0))

    def test_never_beside_a_half_open_windows(self):
        for state in (w.HIBERNATED, w.UNCLEAN):
            for choice in ("alongside", "replace", "manual"):
                self.assertEqual(problem(state, choice), w.SHUT_DOWN)

    def test_errors(self):
        self.assertIn("/dev/sda3", problem(w.INCONSISTENT, "manual"))

    def test_a_check_that_is_due_stops_only_the_shrinking(self):
        self.assertIn("chkdsk", problem(w.CHECK_DUE))
        self.assertIsNone(problem(w.CHECK_DUE, "replace"))

    def test_partitions_left_from_an_installation_that_was_cut_off(self):
        def found(*types, choice="replace"):
            table = {"partitiontable": {"partitions": [{"node": f"/dev/sda{n}", "type": t} for n, t in enumerate(types, 1)]}}
            with mock.patch.object(w, "output", lambda *c: json.dumps(table)):
                return problem(0, choice, table="dos")

        self.assertIn("Disk Management", found("7", "7", "83", "83"))
        for types in (("7", "7", "83"), ("7", "7", "7", "f", "83")):
            self.assertIsNone(found(*types))
        self.assertIsNone(found("7", "7", "83", "83", choice="erase"))

    def test_erasing_the_disk_needs_no_check(self):
        self.assertIsNone(problem(w.HIBERNATED, "erase"))


class Battery(unittest.TestCase):
    def test_only_the_computers_own_battery_counts(self):
        battery = {"type": "Battery", "status": "Discharging"}
        for expected, supplies in (
                (False, {}),
                (True, {"BAT0": battery, "mouse": {**battery, "scope": "Device", "online": "1"}}),
                (True, {"BAT0": battery, "AC": {"type": "Mains", "online": "0"}}),
                (False, {"BAT0": battery, "AC": {"type": "Mains", "online": "1"}}),
                (False, {"BAT0": {**battery, "status": "Full"}}),
                (False, {"mouse": {**battery, "scope": "Device"}})):
            with tempfile.TemporaryDirectory() as folder:
                for name, files in supplies.items():
                    pathlib.Path(folder, name).mkdir()
                    for file, text in files.items():
                        pathlib.Path(folder, name, file).write_text(text + "\n")
                self.assertEqual(w.on_battery(pathlib.Path(folder)), expected, supplies)


class Debian(unittest.TestCase):
    def test_stops_only_when_every_efi_partition_has_one(self):
        settings = {"debian": "configfile $prefix/grub.cfg\n", "valcon": "# Written by Valcon's installer\n", "cut off": ""}

        def run(command, **more):
            name = command[-1]
            return subprocess.CompletedProcess(command, name not in settings, settings.get(name, ""))

        def found(*names, choice="alongside"):
            listed = [lsblk(n, w.EFI_PARTITION[0]) for n in names] + [lsblk("debian", None)]
            with mock.patch.object(w, "output", lambda *c: json.dumps({"blockdevices": listed})), mock.patch.object(w.subprocess, "run", run):
                return w.debian_problem(choice)

        self.assertEqual(found("debian"), w.DEBIAN)
        self.assertEqual(found("debian", "debian", choice="replace"), w.DEBIAN)
        for names in ((), ("valcon",), ("windows",), ("debian", "valcon"), ("debian", "windows"), ("cut off",)):
            self.assertIsNone(found(*names))
        for choice in ("erase", "manual"):
            self.assertIsNone(found("debian", choice=choice))


class Efi(unittest.TestCase):
    def test_the_stick_of_the_live_system_does_not_count(self):
        """With it, a computer where only Debian has an EFI partition looked as if there was a second one without Debian."""
        efi = w.EFI_PARTITION[0]
        own = lsblk("/dev/nvme0n1p1", efi.upper(), "/dev/nvme0n1")
        written_as_it_is = [lsblk("/dev/sdb", None, None, "iso9660"), lsblk("/dev/sdb2", efi, "/dev/sdb")]
        unpacked = [lsblk("/dev/sdb1", "0xc", "/dev/sdb", mountpoint="/run/live/medium"), lsblk("/dev/sdb2", "0xef", "/dev/sdb")]
        for stick in written_as_it_is, unpacked:
            with mock.patch.object(w, "output", lambda *c: json.dumps({"blockdevices": [own, *stick]})):
                self.assertEqual([p["name"] for p in w.efi_partitions()], ["/dev/nvme0n1p1"])

    def test_started_the_other_way_than_windows(self):
        def way(uefi, table, *efi):
            with mock.patch.object(w, "efi_partitions", lambda: [{"pkname": disk} for disk in efi]):
                return w.other_way([{"disk": "/dev/sda", "table": table}], uefi)

        self.assertEqual(way(False, "gpt", "/dev/sda"), "uefi")
        self.assertEqual(way(True, "dos"), "bios")
        self.assertIsNone(way(True, "gpt", "/dev/sda"))
        self.assertIsNone(way(False, "dos"))
        self.assertIsNone(way(False, "gpt"))    # a disk for files only
        self.assertIsNone(way(True, "dos", "/dev/sdb"))

    PARTS = [{"name": n, "mountpoint": m} for n, m in (("new", None), ("cut off", None), ("in use", "/media/efi"))]

    def test_errors_an_earlier_valcon_left(self):
        done = []

        def run(command, **more):
            done.append(command)
            return subprocess.CompletedProcess(command, command[-1] == "new", "  Contains a free cluster (33231). Assuming EOF.\n")

        with mock.patch.object(w, "efi_partitions", lambda: self.PARTS), mock.patch.object(w.subprocess, "run", run):
            self.assertIsNone(w.crossed_problem("erase"))
            self.assertEqual(done, [])
            self.assertEqual(w.crossed_problem("alongside"), w.CROSSED_EFI)
        self.assertEqual([c for c in done if c[0] == "fsck.fat"], [["fsck.fat", "-n", "cut off"]])

    def test_a_cut_alone_is_no_error(self):
        disk = tempfile.NamedTemporaryFile()
        self.addCleanup(disk.close)
        disk.truncate(100 * 2**20)
        subprocess.run(["mkfs.vfat", "-F", "32", disk.name], check=True, capture_output=True)
        with open(disk.name, "r+b") as f:
            f.seek(65)
            f.write(b"\1")     # the mark that it was in use when the power went
        self.assertFalse(w.is_crossed(disk.name))

    def test_a_full_one(self):
        def found(*free, choice="alongside"):
            answers = iter(free)
            with mock.patch.object(w, "efi_partitions", lambda: self.PARTS[:len(free)]), \
                    mock.patch.object(w, "in_efi", lambda *c: subprocess.CompletedProcess(c, 0, next(answers))):
                return w.full_problem(choice)

        self.assertEqual(found("2000000\n"), w.FULL_EFI)
        self.assertIsNone(found("2000000\n", choice="erase"))
        for free in ((), ("60000000\n",), ("",), ("2000000\n", "60000000\n")):    # an earlier Valcon there gives no number
            self.assertIsNone(found(*free))


unittest.main()
