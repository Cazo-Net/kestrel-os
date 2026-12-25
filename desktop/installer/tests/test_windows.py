"""The checks that protect Windows and notice Debian, on small NTFS files. Needs ntfs-3g; run as python3 test_windows.py"""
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

    def test_erasing_the_disk_needs_no_check(self):
        self.assertIsNone(problem(w.HIBERNATED, "erase"))


class Battery(unittest.TestCase):
    def test_only_the_computers_own_battery_counts(self):
        battery = {"type": "Battery", "status": "Discharging"}
        for expected, supplies in (
                (False, {}),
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
        settings = {"debian": "configfile $prefix/grub.cfg\n", "valcon": "# Written by Valcon's installer\n"}

        def run(command, **more):
            name = command[-1]
            return subprocess.CompletedProcess(command, name not in settings, settings.get(name, ""))

        def found(*names, choice="alongside"):
            listed = [{"name": n, "parttype": w.EFI_PARTITION[0]} for n in names] + [{"name": "debian", "parttype": None}]
            with mock.patch.object(w, "output", lambda *c: json.dumps({"blockdevices": listed})), mock.patch.object(w.subprocess, "run", run):
                return w.debian_problem(choice)

        self.assertEqual(found("debian"), w.DEBIAN)
        self.assertEqual(found("debian", "debian", choice="replace"), w.DEBIAN)
        for names in ((), ("valcon",), ("windows",), ("debian", "valcon"), ("debian", "windows")):
            self.assertIsNone(found(*names))
        for choice in ("erase", "manual"):
            self.assertIsNone(found("debian", choice=choice))


unittest.main()
