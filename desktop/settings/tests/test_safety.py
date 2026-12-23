#!/usr/bin/env python3
"""What the safety check says about a computer. Needs PySide6, and no screen."""
import datetime
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path.insert(0, str(PROGRAM))
sys.path.insert(1, "/usr/lib/valcon")   # the shared look
sys.dont_write_bytecode = True
from pages import safety as s  # noqa: E402


def given(**answers):
    """Answer some of the page's questions."""
    return mock.patch.multiple(s, **{name: value if callable(value) else mock.Mock(return_value=value) for name, value in answers.items()})


class Safety(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)

    def test_disk(self):
        def lsblk(kinds):
            return lambda *command, **_: "/dev/mapper/luks-1" if command[0] == "findmnt" else kinds
        with given(live=False):
            for kinds, level in (("crypt\npart\ndisk", s.GOOD), ("part\ndisk", s.INFO), ("", s.INFO)):
                with given(run=lsblk(kinds)):
                    self.assertEqual(s.disk()[0], level)
            key = self.folder / "key"
            key.touch()
            with given(run=lsblk("crypt\npart")), mock.patch.object(s, "SHIPPED_KEY", str(key)):
                self.assertTrue(s.disk()[1].startswith("Not encrypted."))     # a ready-made machine: "crypt" with a key that everybody has

    def test_secure_boot(self):
        variable = self.folder / "SecureBoot"
        with mock.patch.object(s, "EFI", self.folder), mock.patch.object(s, "SECURE", variable):
            for value, machine, level in ((b"\6\0\0\0\1", "none", s.GOOD), (b"\6\0\0\0\0", "none", s.CARE), (b"\6\0\0\0\0", "vmware", s.INFO)):
                variable.write_bytes(value)
                with given(run=machine):
                    self.assertEqual(s.secure_boot()[0], level)
        with mock.patch.object(s, "EFI", self.folder / "none"), given(run="none"):
            self.assertIn("BIOS", s.secure_boot()[1])

    def test_updates(self):
        now, restart = datetime.datetime.now(), self.folder / "restart"
        with given(live=False), mock.patch.object(s, "RESTART", restart):
            with given(checked=now, waiting=[("a", "1", False)], by_itself=True):
                self.assertEqual(s.updates()[0], s.GOOD)
            with given(checked=now, waiting=[("a", "1", True), ("b", "1", True)], by_itself=True):
                self.assertIn("2 updates close a security hole and wait", s.updates()[1])
            with given(checked=now - datetime.timedelta(days=20), waiting=[], by_itself=True):
                self.assertIn("for a while", s.updates()[1])
            with given(checked=now, waiting=[], by_itself=False):
                self.assertEqual(s.updates()[0], s.CARE)
            restart.touch()
            with given(checked=now, waiting=[], by_itself=True):
                self.assertIn("restart", s.updates()[1])

    def test_login(self):
        with given(live=False, lock_after=5, read_bool=True), mock.patch.object(s, "LOGIN", (self.folder,)):
            self.assertEqual(s.lock()[0], s.GOOD)
            (self.folder / "a.conf").write_text("[Autologin]\nSession=plasma\n")
            self.assertEqual(s.lock()[0], s.GOOD)
            (self.folder / "b.conf").write_text("[Autologin]\nUser=ana\n")
            self.assertIn("without asking", s.lock()[1])
        for minutes, wake, level in ((0, True, s.CARE), (5, False, s.CARE), (30, True, s.INFO)):
            with given(live=False, lock_after=minutes, read_bool=wake, without_password=False):
                self.assertEqual(s.lock()[0], level)

    def test_processor(self):
        options, files = self.folder / "cmdline", self.folder / "faults"
        files.mkdir()

        def said(machine="none", start="quiet", **states):
            options.write_text(start)
            for old in files.iterdir():
                old.unlink()
            for name, state in states.items():
                (files / name).write_text(state + "\n")
            with given(run=machine):
                return s.weaknesses(files, options)
        self.assertEqual(said()[0], s.INFO)
        self.assertIn("2 known weaknesses", said(spectre_v1="Mitigation: x", mds="Mitigation: y; SMT vulnerable", tsa="Not affected")[1])
        level, words, page = said(mds="Vulnerable: Clear CPU buffers attempted, no microcode", spectre_v2="Vulnerable")
        self.assertEqual((level, page), (s.CARE, "updates"))
        self.assertIn("MDS, Spectre V2", words)
        self.assertEqual(said("vmware", mds="Vulnerable")[0], s.INFO)
        self.assertIn("old microcode", said(old_microcode="Vulnerable", mds="Mitigation: x")[1])
        self.assertIn("mitigations=off", said(start="quiet mitigations=off", mds="Vulnerable")[1])

    def test_a_broken_check_is_never_good(self):
        def broken():
            raise OSError("no answer")
        with mock.patch.object(s, "CHECKS", (("Firewall", broken), ("Security mode", lambda: None))):
            self.assertEqual(s.look(), [("Firewall", s.INFO, "This could not be checked. no answer", None)])

    def test_firewall(self):
        with given(firewall=False):
            self.assertEqual(s.wall()[::2], (s.CARE, "security"))
        with given(firewall=True, ports=["4444/tcp"]):
            self.assertIn("4444/tcp", s.wall()[1])
        with given(firewall=True, ports=[]):
            self.assertEqual(s.wall()[0], s.GOOD)

    def test_the_code_is_shown_once_and_readable(self):
        from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
        app = QApplication.instance() or QApplication([])
        shown = []
        with mock.patch.object(QMessageBox, "exec", lambda box: shown.append((box.text(), box.informativeText()))):
            s.Safety.show_code(QWidget(), "123456789012")
        self.assertIn("1234 5678 9012", shown[0][0])
        self.assertIn("the name is 1", shown[0][1])
        del app


if __name__ == "__main__":
    unittest.main()
