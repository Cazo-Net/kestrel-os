#!/usr/bin/env python3
"""Graphics with a card that is pulled out, a full disk and an install that was cut short. It changes nothing on this computer.

    python3 graphics/tests/test_graphics_faults.py
"""
import contextlib
import http.client
import io
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1] / "includes/usr/lib/valcon-apps"), str(HERE.parents[2] / "apps/includes/usr/lib/valcon-apps")]
from valcon_apps.addon import Problem  # noqa: E402
from valcon_graphics import blender, cards  # noqa: E402

TOOL = HERE.parents[1] / "includes/usr/bin/valcon-graphics"
FULL = OSError(28, "No space left on device")


class Faults(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.home = self.folder / "valcon-graphics"
        self.enterContext(mock.patch.multiple(blender, HOME=self.home, CHOSEN=self.home / "card-chosen",
                                              ENTRY=self.folder / "blender.desktop", ICON=self.folder / "blender.svg"))
        self.enterContext(mock.patch("os.geteuid", return_value=1000))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def test_a_card_that_is_pulled_out(self):
        """The folder of an external card can vanish while it is read. The other card still counts."""
        for name, parts in (("0000:00:02.0", ("class", "vendor", "device")), ("0000:05:00.0", ("class",)), ("0000:06:00.0", ())):
            (self.folder / name).mkdir()
            for part in parts:
                (self.folder / name / part).write_text({"class": "0x030000", "vendor": "0x8086", "device": "0x3e92"}[part])
        with mock.patch.object(cards.pathlib, "Path", lambda path: self.folder), \
                mock.patch.object(cards.subprocess, "run", return_value=mock.Mock(stdout="")):
            self.assertEqual([card.vendor for card in cards.cards()], [cards.INTEL])

    def test_a_list_that_is_cut_off(self):
        page = mock.MagicMock()
        page.__enter__.return_value.read.side_effect = http.client.IncompleteRead(b"")
        with mock.patch.object(blender, "fetch", return_value=page), self.assertRaisesRegex(Problem, "Can't find Blender"):
            blender.newest()

    def install(self):
        def download(url, checksum, target):
            with tarfile.open(target, "w") as tar:
                tar.add(made, "blender-5.2.9-linux-x64")
        made = self.folder / "made"
        made.mkdir()
        for name in ("blender", "blender.desktop", "blender.svg"):
            (made / name).write_text("Exec=blender\n")
        with mock.patch.multiple(blender, newest=lambda: ("blender-5.2.9-linux-x64", ""), in_use=lambda: False, download=download), \
                mock.patch.object(blender.shutil, "disk_usage", return_value=mock.Mock(free=10**12)):
            blender.install()

    def test_what_an_interrupted_install_left_goes(self):
        """It is up to 1.6 GB, in a hidden folder."""
        (self.home / ".new-abc/blender-5.2.8-linux-x64").mkdir(parents=True)
        self.install()
        self.assertEqual(sorted(path.name for path in self.home.iterdir()), ["blender", "blender-5.2.9-linux-x64"])

    def test_two_installs_at_once(self):
        """The second one leaves the files of the first alone."""
        (self.home / ".new-abc").mkdir(parents=True)
        with subprocess.Popen(["flock", self.home, "sh", "-c", "echo; read end"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as other:
            other.stdout.readline()
            with self.assertRaisesRegex(Problem, "already"):
                self.install()
            other.stdin.close()
        self.assertTrue((self.home / ".new-abc").exists())

    def test_blender_starts_on_a_full_disk(self):
        (self.home / "blender-5.2.9-linux-x64").mkdir(parents=True)
        with mock.patch.multiple(blender, driver=lambda: "NVIDIA 580", amd_runtime=lambda: None, start_unit=mock.DEFAULT), \
                mock.patch.object(pathlib.Path, "write_text", side_effect=FULL), mock.patch("os.execvp") as start:
            blender.start([])
        start.assert_called_once()

    def test_a_full_disk_in_words(self):
        code = TOOL.read_text().replace('"/usr/lib/valcon-apps"', repr(sys.path[1]))
        with mock.patch.object(sys, "argv", ["valcon-graphics", "install", "blender"]), \
                mock.patch.object(blender, "install", side_effect=FULL), self.assertRaises(SystemExit) as end:
            exec(compile(code, TOOL, "exec"), {"__name__": "__main__", "__file__": str(TOOL)})
        self.assertIn("No space left on device", str(end.exception))
        self.assertNotIn("Errno", str(end.exception))


if __name__ == "__main__":
    unittest.main()
