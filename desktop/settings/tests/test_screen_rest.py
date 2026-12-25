#!/usr/bin/env python3
"""The switch that lets a laptop's screen rest, on made-up computers. Needs Valcon's files where the image has them, and a display."""
import importlib.machinery
import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
sys.path[:0] = ["/usr/lib/valcon-settings", "/usr/lib/valcon"]
sys.dont_write_bytecode = True

from PySide6.QtWidgets import QApplication

app = QApplication([])
from pages import display

before = dict(os.environ)
loader = importlib.machinery.SourceFileLoader("screen_rest", display.REST_TOOL)
tool = importlib.util.module_from_spec(importlib.util.spec_from_loader("screen_rest", loader))
loader.exec_module(tool)
os.environ.update(before)   # the tool empties it for itself


class ScreenRest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.menu = self.root / "grub.d/valcon-screen-rest.cfg"
        for name in "cmdline", "grub.cfg":
            (self.root / name).write_text("ro quiet\n")
        (self.root / "drm").mkdir()
        for patch in (mock.patch.multiple(display, REST_OFF=self.menu, DRM=self.root / "drm", CMDLINE=self.root / "cmdline", GRUB=self.root / "grub.cfg"),
                      mock.patch.object(tool, "MENU", self.menu)):
            patch.start()
            self.addCleanup(patch.stop)

    def screen(self, name, driver):
        """As the kernel has it: the screen belongs to a card, and that to a device with a driver."""
        device = self.root / f"devices/{driver}"
        (device / "drm/card1" / name).mkdir(parents=True)
        (self.root / "drivers" / driver).mkdir(parents=True)
        (device / "driver").symlink_to(self.root / "drivers" / driver)
        (device / "drm/card1/device").symlink_to(device)
        (device / "drm/card1" / name / "device").symlink_to(device / "drm/card1")
        (self.root / "drm" / name).symlink_to(device / "drm/card1" / name)

    def turn(self, on, code=0):
        with mock.patch.object(tool.subprocess, "run", return_value=subprocess.CompletedProcess([], code, "", "no room\n")) as run:
            tool.turn(on)
        run.assert_called_once()

    def test_only_for_built_in_screens(self):
        self.assertIsNone(display.resting())
        self.screen("card1-HDMI-A-1", "amdgpu")
        self.screen("card1-eDP-1", "nvidia-drm")
        self.assertIsNone(display.resting())
        self.screen("card1-eDP-2", "i915")
        self.assertEqual(display.resting(), (True, True))
        (self.root / "grub.cfg").unlink()   # the live system
        self.assertIsNone(display.resting())

    def test_off_and_on(self):
        self.screen("card1-eDP-1", "amdgpu")
        self.turn(False)
        self.assertEqual(display.resting(), (False, True))
        options = subprocess.run(["sh", "-c", f'GRUB_CMDLINE_LINUX=resume=1; . "{self.menu}"; echo "$GRUB_CMDLINE_LINUX"'], capture_output=True, text=True).stdout
        self.assertTrue(options.startswith("resume=1 amdgpu.dcdebugmask=0x410 i915.enable_psr=0 "), options)
        (self.root / "cmdline").write_text(options)
        self.assertEqual(display.resting(), (False, False))
        self.turn(True)
        self.assertEqual(display.resting(), (True, False))

    def test_a_failed_change_is_taken_back(self):
        with self.assertRaisesRegex(SystemExit, "no room"):
            self.turn(False, code=1)
        self.assertFalse(self.menu.exists())
        self.turn(False)
        with self.assertRaises(SystemExit):
            self.turn(True, code=1)
        self.assertTrue(self.menu.exists())

    def test_the_page_says_when_it_needs_a_restart(self):
        page = display.Display(mock.Mock(modules={}))
        self.addCleanup(page.deleteLater)
        state = {"lights": [], "night": {"mode": "off", "warmth": 4500, "from": "1800", "to": "0600"}}
        with mock.patch.object(page, "ask_screens"):
            for rest, words in ((None, None), ((True, True), "flickers."), ((False, True), "after a restart.")):
                page.show_state({**state, "rest": rest})
                self.assertEqual(page.rest.available, bool(rest))
                if words:
                    self.assertTrue(page.rest.note.text().endswith(words), page.rest.note.text())
        if folder := os.environ.get("PICTURES"):
            page.resize(900, 700)
            for card in page.cards:
                card.body.setEnabled(True)
            page.grab().save(f"{folder}/screen-rest.png")


if __name__ == "__main__":
    unittest.main(verbosity=2)
