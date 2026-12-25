#!/usr/bin/env python3
"""The window of Valcon Inspector, without a screen: python3 test_inspector_window.py"""
import os
import pathlib
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "includes/usr/lib/valcon-inspector"))
import window
from PySide6.QtWidgets import QApplication

app = QApplication([])


class Closing(unittest.TestCase):
    def test_closing_while_a_huge_file_is_copied(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "disk.img")
            with open(path, "wb") as f:
                f.truncate(200 << 30)       # takes no space, but minutes to read
            w = window.Window(path)
            w.show()
            end = time.monotonic() + 1.5
            while time.monotonic() < end:
                app.processEvents()
                time.sleep(.02)
            self.assertTrue(w.busy_now())
            begin = time.monotonic()
            w.close()
            self.assertLess(time.monotonic() - begin, 5)
            self.assertFalse(w.busy_now())


if __name__ == "__main__":
    unittest.main()
