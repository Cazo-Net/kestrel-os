#!/usr/bin/env python3
"""Tests of the search in Valcon Settings, which builds the pages that were never opened: python3 test_search.py.

Needs PySide6; needs no screen. No page asks the system anything here, so nothing on it changes.
"""
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ.update(HOME=home.name, QT_QPA_PLATFORM="offscreen")
os.environ.pop("XDG_CONFIG_HOME", None)
PROGRAM = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
KDE = pathlib.Path(__file__).resolve().parents[2] / "desktops/kde/includes/usr/lib/valcon"
sys.path[:0] = [str(PROGRAM), str(KDE if KDE.exists() else "/usr/lib/valcon")]
sys.dont_write_bytecode = True

try:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
except ImportError as e:
    raise unittest.SkipTest(f"PySide6 is not installed: {e}")

import main  # noqa: E402
import widgets  # noqa: E402

app = QApplication([])


def spin(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(.002)


class Search(unittest.TestCase):
    def setUp(self):
        for patch in (mock.patch.object(widgets, "in_background", lambda work, finished: QTimer.singleShot(0, lambda: finished(None, None))),
                      mock.patch.object(main.system, "modules", return_value={})):
            patch.start()
            self.addCleanup(patch.stop)
        self.window = main.Window()
        self.addCleanup(self.window.deleteLater)
        self.window.open("overview")
        self.window.show()

    def titles(self):
        return [row.title_text for row in self.window.results.rows()]

    def build_all(self):
        """Wait for the last page. Returns what the window said until then."""
        said, end = set(), time.time() + 30
        while len(self.window.pages) < len(self.window.kinds) or self.window.builder.isActive():
            said.add(self.window.results.message.text())
            self.assertLess(time.time(), end, "the pages were not built")
            app.processEvents()
        return said

    def test_only_the_open_page_is_built(self):
        spin(1)
        self.assertEqual(list(self.window.pages), ["overview"])

    def test_it_finds_a_setting_of_a_page_that_was_never_opened(self):
        self.window.search.setText("night light")
        self.assertNotIn("display", self.window.pages)
        self.build_all()
        self.assertIn("Night light", self.titles())
        self.assertIs(self.window.stack.currentWidget(), self.window.areas[self.window.results])

    def test_enter_at_once_opens_the_right_setting(self):
        self.window.search.setText("night light")
        self.assertNotIn("display", self.window.pages)
        self.window.search.returnPressed.emit()
        self.assertIs(self.window.stack.currentWidget(), self.window.areas[self.window.page("display")])
        self.assertEqual(self.window.search.text(), "")

    def test_it_says_that_nothing_matches_only_after_the_last_page(self):
        self.window.search.setText("qqqq")
        self.assertLess(len(self.window.pages), len(self.window.kinds))
        self.assertEqual(self.build_all(), {""})
        self.assertEqual(self.window.results.message.text(), "No setting matches “qqqq”.")

    def test_the_words_of_a_windows_person(self):
        for words, title in {"add or remove programs": "Add or remove apps", "uninstall a program": "Add or remove apps", "default browser": "Web browser",
                             "computer name": "Name", "rename this pc": "Name", "device manager": "Every part of this computer", "disk cleanup": "Storage", "recycle bin": "Trash",
                             "disk management": "Partitions and formatting", "windows update": "Updates", "change date format": "Time and language",
                             "clipboard history": "Clipboard after a restart", "narrator": "Screen reader", "on-screen keyboard": "Keyboard on the screen",
                             "screen saver": "Lock the screen after", "taskbar": "Place of the dock", "task manager": "Every running program",
                             "airplane mode": "Flight mode", "change password": "Users", "sign in options": "Users", "switch user": "Users", "system restore": "Updates", "power options": "Power and battery",
                             "event viewer": "Timeline", "startup apps": "Apps", "night light": "Night light", "projector": "Screen", "volume mixer": "Sound"}.items():
            with self.subTest(words):
                self.window.search.setText(words)
                self.build_all()
                self.assertIn(title, self.titles())

    def test_the_start_menu_opens_it_with_what_was_typed(self):
        for words, page in {"control panel": "overview", "contr": "overview", "wif": "network", "bluetooth": "bluetooth", "screen": "display"}.items():
            self.window.open(words)
            self.assertIs(self.window.stack.currentWidget(), self.window.areas[self.window.page(page)], words)
        self.window.open("disk cleanup")
        self.assertEqual(self.window.search.text(), "disk cleanup")

    def test_it_builds_no_more_pages_once_the_search_is_empty(self):
        self.window.search.setText("night")
        self.window.search.clear()
        spin(.5)
        self.assertLess(len(self.window.pages), 3)
        self.assertFalse(self.window.builder.isActive())


if __name__ == "__main__":
    unittest.main(verbosity=2)
