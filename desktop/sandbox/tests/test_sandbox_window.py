#!/usr/bin/env python3
"""What the sandbox's window opens, without a virtual machine. It needs the packages of the desktop image.

    QT_QPA_PLATFORM=offscreen python3 sandbox/tests/test_sandbox_window.py
"""
import os
import pathlib
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True
sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent.parent / "includes/usr/lib/valcon-sandbox"), "/usr/lib/valcon-apps"]
import machine
import window
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication, QLabel

app = QApplication([])


class Opening(unittest.TestCase):
    def setUp(self):
        self.window = window.Window()
        self.addCleanup(self.window.deleteLater)

    def test_the_note_says_that_a_page_has_internet(self):
        self.window.field.setText("HTTPS://Example.com/Page")
        with mock.patch.object(window.QTimer, "singleShot"):
            self.window.open_address()
        words = " ".join(label.text() for label in self.window.bar.findChildren(QLabel))
        self.assertTrue(machine.Machine(self.window.what).link)
        self.assertIn("Reaches the internet", words)
        self.assertEqual(self.window.what, "https://Example.com/Page")

    def test_a_dropped_address_that_is_none_opens_nothing(self):
        data = QMimeData()
        data.setUrls([QUrl("http://localhost/")])
        event = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, data, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        with mock.patch.object(self.window, "open") as opened:
            self.window.dropEvent(event)
        opened.assert_not_called()      # it was the folder that the window was started in
        self.assertIn("web address", self.window.hint.text())


class Names(unittest.TestCase):
    def test_a_file_name_that_is_not_utf_8(self):
        with tempfile.TemporaryDirectory() as folder:
            name = os.fsencode(folder) + b"/caf\xe9 'x'\n.txt"
            open(name, "wb").close()
            m = machine.Machine(os.fsdecode(name))
            m.folder = folder
            os.mkdir(m.path("etc"))
            with mock.patch.object(m, "_run"), mock.patch.object(machine, "keyboard", return_value={}):
                m._share()
            said = subprocess.run(["sh", "-c", f". {shlex.quote(m.path('etc/valcon-sandbox'))}; printf %s \"$OPEN\""], capture_output=True).stdout
        self.assertEqual(said, b"/home/sandbox/Files/caf\xe9 'x'\n.txt")


if __name__ == "__main__":
    unittest.main()
