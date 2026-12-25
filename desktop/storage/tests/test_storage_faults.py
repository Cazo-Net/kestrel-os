#!/usr/bin/env python3
"""The storage when the stick is gone or something is in the way. It touches no disk.

    python3 storage/tests/test_storage_faults.py          with ckbcomp, as in the desktop image
"""
import contextlib
import importlib.machinery
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
TOOL = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/bin/valcon-storage"


def load():
    loader = importlib.machinery.SourceFileLoader("valcon_storage", str(TOOL))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_storage", loader))
    loader.exec_module(module)
    return module


class Faults(unittest.TestCase):
    def setUp(self):
        self.tool = load()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.tool.PROBLEM = self.folder / "problem"

    def test_root_takes_no_code_from_whoever_started_it(self):
        """sudo with its usual settings passes neither PYTHONPATH nor the user's home on. -I does not depend on those settings."""
        self.assertEqual(TOOL.read_text().split("\n", 1)[0], "#!/usr/bin/python3 -I")

    def test_a_stick_that_was_pulled_out(self):
        self.tool.run = lambda *a, **k: subprocess.CompletedProcess(a, 0, "/dev/sdz9\n", "")
        self.assertIn("was removed", self.tool.status()["reason"])

    def test_a_disk_that_the_kernel_lists_under_another_name(self):
        """Ventoy starts Valcon from /dev/mapper/ventoy. It is there, so nobody has to put it back."""
        self.tool.run = lambda *a, **k: subprocess.CompletedProcess(a, 0, "/dev/null\n", "")     # exists, and is no disk
        self.assertNotIn("removed", self.tool.status()["reason"])

    def test_a_stick_that_goes_while_it_is_looked_at(self):
        self.tool.find_stick = lambda: self.folder / "sdz"
        now = self.tool.status()
        self.assertEqual(now["state"], "unavailable")
        self.assertIn("can't be read", now["reason"])

    def create(self, copied):
        """Set up a storage where the copy of the home folders ends with this code. Returns the commands, and whether it was wiped."""
        commands, wiped = [], []

        def run(*command, check=True, **_):
            commands.append(command)
            code = copied if command[0] == "rsync" and "/home/" in command else 0
            if check and code:
                raise self.tool.Problem("rsync failed")
            return subprocess.CompletedProcess(command, code, "", "")
        self.tool.run, self.tool.wipe = run, wiped.append
        self.tool.status = lambda: {"state": "none"}
        self.tool.find_stick = self.tool.save_password = lambda *_: None
        self.tool.check_passphrase = lambda text, *_: [text]
        self.tool.attached = lambda *a, **k: contextlib.nullcontext("loop")
        self.tool.ANSWERS = self.folder / "none"
        with mock.patch.object(pathlib.Path, "mkdir"), contextlib.suppress(self.tool.Problem):
            self.tool.create("x", "us", "")
        return commands, bool(wiped)

    def test_a_file_that_vanishes_during_the_copy_is_no_failure(self):
        self.assertFalse(self.create(24)[1])
        self.assertTrue(self.create(11)[1])     # a full stick is

    def test_what_is_mounted_in_the_home_folder_is_left_out(self):
        """Not even root may look into a folder that a user mounted, such as one of sshfs, and rsync fails on it."""
        mounts = self.folder / "mountinfo"
        mounts.write_bytes(b"30 1 0:26 / / rw - overlay overlay rw\n"
                           b"31 30 0:27 / /home/valcon/a\\040[b] rw - fuse.sshfs x:/ rw\n"
                           b"32 30 0:28 / /home/valcon/caf\xe9 rw - fuse.sshfs x:/ rw\n"
                           b"33 30 0:29 / /homes rw - tmpfs tmpfs rw\n")
        self.assertEqual(self.tool.mounted_in_home(mounts), ["/valcon/a \\[b\\]", "/valcon/caf\udce9"])
        self.tool.mounted_in_home = lambda: ["/valcon/share"]
        copy = next(c for c in self.create(0)[0] if "/home/" in c)
        self.assertEqual(copy[copy.index("/valcon/share") - 1], "--exclude")

    def test_deleting_a_damaged_storage_ends_the_warning(self):
        self.tool.PROBLEM.write_text("damaged\n")
        self.tool.status, self.tool.find_stick = lambda: {"state": "locked"}, lambda: None
        self.tool.attached, self.tool.wipe = lambda *a, **k: contextlib.nullcontext("loop"), lambda loop: None
        self.tool.delete()
        self.assertFalse(self.tool.PROBLEM.exists())    # else the next storage is called damaged too

    def test_keys_that_a_us_keyboard_does_not_have(self):
        for layout, character in (("br", "/"), ("jp", "_")):
            with self.assertRaisesRegex(self.tool.Problem, "can't be typed"):
                self.tool.as_on_us_keyboard(f"abc{character}", layout)
        self.assertEqual(self.tool.as_on_us_keyboard("Zebra yak", "de"), "Yebra zak")


if __name__ == "__main__":
    unittest.main()
