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

    def test_a_file_name_is_not_read_as_html(self):
        shown = []
        page = self.open("wallpapers")
        with mock.patch.object(QMessageBox, "exec", lambda box: shown.append(box.textFormat())):
            page.sure("Remove this picture?", "“<h1>big</h1>” goes to the trash", "Remove")
        self.assertEqual(shown, [Qt.TextFormat.PlainText])

    def test_the_picture_on_the_desktop_was_deleted(self):
        self.window.state["wallpaper"] = home.name + "/.local/share/wallpapers/gone.jpg"
        for name in self.window.kinds:
            self.open(name).grab()
        self.assertEqual(self.window.pages["wallpapers"].headline.text(), "Another picture")

    def test_a_key_that_is_needed_to_type_is_refused(self):
        page = self.open("terminal")
        with mock.patch.object(QMessageBox, "information") as said:
            page.change("key-copy", "A")
        self.assertIn("to type in the terminal", said.call_args[0][2])
        self.assertEqual(self.did, [])

    def test_terminal_colors_that_came_or_broke_meanwhile(self):
        folder = pathlib.Path(home.name, ".local/share/konsole")
        folder.mkdir(parents=True, exist_ok=True)
        broken = folder / "Broken.colorscheme"
        broken.write_text("hello")
        self.addCleanup(broken.unlink)
        page = self.open("terminal")
        self.assertIn("Broken", page.shades)
        new = folder / "New.colorscheme"
        new.write_text("[Color1]\nColor=1,2,3\n")
        self.addCleanup(new.unlink)
        values, changed, keys = page.now
        self.window.state["terminal"] = values | {"colors": "New"}, changed, keys
        page.show_state(self.window.state)
        self.assertEqual(page.preview.headline.text(), "New")


class TestChanges(unittest.TestCase):
    """The commands behind the window, with a program of the test in their place."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log, self.tool = pathlib.Path(folder.name, "log"), pathlib.Path(folder.name, "tool")
        self.tool.write_text(f"#!/bin/sh\nsleep .3\necho $* >> {self.log}\n[ $1 != fail ]\n")
        self.tool.chmod(0o755)
        patch = mock.patch.object(customize.Window, "ask", lambda _window: None)
        patch.start()
        self.addCleanup(patch.stop)
        self.window = customize.Window(customize_pages.PAGES)
        self.addCleanup(self.window.deleteLater)

    def test_closing_the_window_keeps_what_was_clicked(self):
        for job in (("theme", "forest"), ("gaps", "4"), ("fail", "1"), ("gaps", "6")):
            self.window.change(str(self.tool), *job)
        with mock.patch.object(QMessageBox, "warning") as said:
            self.window.close()
            self.window.finish()
        self.assertEqual(self.log.read_text().split("\n"), ["theme forest", "fail 1", "gaps 6", ""])
        self.assertEqual(said.call_count, 1)

    def test_a_command_that_does_not_start_does_not_block_the_next(self):
        with mock.patch.object(QMessageBox, "warning") as said:
            self.window.change("/nowhere/tool", "theme", "dark")
            self.window.change(str(self.tool), "gaps", "4")
            self.window.finish()
        self.assertEqual(self.log.read_text(), "gaps 4\n")
        self.assertIn("Try again", said.call_args[0][2])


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
