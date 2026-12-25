#!/usr/bin/env python3
"""Tests of the window of Valcon Customize: QT_QPA_PLATFORM=offscreen python3 test_customize.py

Needs the files of the finished desktop, as in the file system of a build. It uses a home folder
of its own and changes nothing.
"""
import errno
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
LIB = pathlib.Path(__file__).resolve().parents[1] / "desktops/kde/includes/usr/lib/valcon"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon"))

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QMessageBox

app = QApplication([])     # the pages measure with its font
import customize
import customize_pages
import surface
from page import DESKTOP, TERMINAL
from surface import Scroll


class TestWindow(unittest.TestCase):
    def setUp(self):
        self.did, self.wrong = [], []
        for where, name, instead in ((sys, "excepthook", lambda *error: self.wrong.append(error)),      # Qt goes on after an error
                                     (customize.Window, "run", lambda _window, *job: self.did.append(job)),
                                     (customize.Window, "ask", lambda _window: None)):
            patch = mock.patch.object(where, name, instead)
            patch.start()
            self.addCleanup(patch.stop)
        self.window = customize.Window(customize_pages.PAGES)
        self.window.state |= {"theme": "dark", "wallpaper": "theme", "accent": "theme", "dock": "bottom", "dock-hiding": "dodgewindows", "bar-hiding": "none",
                              "tiling": "on", "gaps": 12, "workspaces": 4, "performance": "off", "sound": "on", "splash": "on"}
        self.window.show()

    def tearDown(self):
        app.processEvents()
        self.window.close()
        self.window.deleteLater()
        self.assertEqual(self.wrong, [])

    def open(self, name):
        self.window.open(name)
        app.processEvents()
        return self.window.pages[name]

    def press(self, key):
        app.sendEvent(self.window.focusWidget(), QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))

    def test_every_page_fits_in_every_window(self):
        """Pictures get lower in a narrow page. With a scroll bar that takes room, Qt then went on without end."""
        for name in self.window.kinds:
            self.open(name)
            for wide in (1896, 942, 665, 620):
                for high in range(330, 1060, 30):
                    self.window.resize(wide, high)
                    app.processEvents()
                    app.processEvents()     # the page learns its new edges first
                    for area in self.window.findChildren(Scroll):
                        if area.isVisible():
                            self.assertLessEqual(area.widget().width(), area.viewport().width(), f"{name} at {wide} x {high}")

    def test_opens_when_nothing_can_be_read(self):
        self.window.state = dict.fromkeys(self.window.state)
        for name in self.window.kinds:
            self.assertTrue(self.open(name).isVisible())

    def test_arrow_keys_look_around_and_enter_chooses(self):
        pictures = self.open("themes").choice.tiles
        self.assertTrue(pictures[0].isChecked())
        self.assertEqual([p.focusPolicy() == Qt.FocusPolicy.StrongFocus for p in pictures], [True] + [False] * 5)
        pictures[0].setFocus(Qt.FocusReason.TabFocusReason)
        self.press(Qt.Key.Key_Right)
        self.press(Qt.Key.Key_Right)
        self.assertIs(self.window.focusWidget(), pictures[2])
        self.assertEqual(self.did, [])
        self.press(Qt.Key.Key_Return)
        self.assertEqual(self.did, [(DESKTOP, "theme", pictures[2].value)])

    def test_a_change_shows_before_it_is_made(self):
        page = self.open("terminal")
        page.change("font-size", "20")
        self.assertTrue(page.preview.line.text().endswith(", 20 pt"))
        page.change("font-size", "default")
        self.assertFalse(page.backs["font-size"].isVisible())
        self.assertEqual(self.did, [(TERMINAL, "font-size", "20"), (TERMINAL, "font-size", "default")])

    def test_keys_that_are_used_already(self):
        page = self.open("terminal")
        with mock.patch.object(QMessageBox, "information") as said:
            page.change("key-copy", page.tool.KEYS["new-tab"][2])
        self.assertIn(page.tool.KEYS["new-tab"][1], said.call_args[0][2])
        self.assertEqual(self.did, [])


class TestFullDisk(unittest.TestCase):
    def test_reasons_are_words(self):
        for number in range(1, 134):
            said = surface.reason(OSError(number, os.strerror(number), "/home/x"))
            self.assertNotIn("Errno", said)
        self.assertEqual(surface.reason(OSError(errno.ENAMETOOLONG, "File name too long", "/home/x")), "That name is too long")
        self.assertEqual(surface.reason(ValueError("Type a name.")), "Type a name.")

    def test_a_full_disk_is_said_once_and_other_faults_are_not(self):
        written, shown = [], []
        with mock.patch.object(sys, "excepthook", lambda *error: written.append(error)), \
                mock.patch.object(QMessageBox, "exec", lambda box: shown.append(box.text())):
            surface.tell_when_the_disk_is_full()
            for number in (errno.ENOSPC, errno.ENOSPC, errno.EACCES):
                sys.excepthook(OSError, OSError(number, os.strerror(number)), None)
            app.processEvents()
            self.assertEqual((len(written), len(shown)), (3, 1))
            sys.excepthook(OSError, OSError(errno.EDQUOT, "Quota"), None)      # the first message was closed
            app.processEvents()
            self.assertEqual(len(shown), 2)


if __name__ == "__main__":
    unittest.main()
