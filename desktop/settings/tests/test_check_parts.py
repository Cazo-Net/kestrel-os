#!/usr/bin/env python3
"""The check of this computer's parts on the page About Valcon. Needs Valcon's files where the image has them, and a display."""
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
sys.path[:0] = ["/usr/lib/valcon-settings", "/usr/lib/valcon"]
sys.path.append(str(pathlib.Path(__file__).resolve().parents[2] / "installer/includes/usr/share/valcon"))
sys.dont_write_bytecode = True

from PySide6.QtWidgets import QApplication

app = QApplication([])
from pages import about   # first: it knows where the check is
import hardware

ROWS = [("Wi-Fi", "fails", "No working driver for Broadcom BCM4360. Use a cable, a phone or another Wi-Fi adapter."),
        ("Graphics", "partly", "NVIDIA GeForce. The picture works. For fast games and 3D, add NVIDIA's own driver in the Graphics app."),
        ("Sound", "unsure", "The driver works. Only you can hear whether the speakers do: test them on the Sound page."),
        ("Disk nvme0n1", "works", "Fast, 500 GB. This check doesn't read its health."), ("Memory", "works", "16 GB.")]


class CheckParts(unittest.TestCase):
    def test_every_state_has_words(self):
        self.assertEqual(set(about.FOUND), {hardware.WORKS, hardware.PARTLY, hardware.FAILS, hardware.UNSURE})

    def test_as_an_ordinary_user(self):
        said, rows = about.works()
        self.assertTrue(said)
        self.assertIn("Processor", [name for name, _state, _text in rows])
        self.assertFalse([text for _name, _state, text in rows if "stopped with an error" in text])

    def test_the_page_shows_the_result(self):
        page = about.About(mock.Mock(modules={}))
        self.addCleanup(page.deleteLater)
        page.set_advanced(False)
        page.loaded(page.load(), None)
        self.assertTrue(page.checked.isHidden())
        with mock.patch.object(hardware, "check", return_value=ROWS):
            page.check.control.click()
            self.assertFalse(page.check.control.isEnabled())
            end = time.monotonic() + 20
            while (page.jobs or page.loading) and time.monotonic() < end:
                app.processEvents()
                time.sleep(.01)
        self.assertTrue(page.check.control.isEnabled())
        self.assertFalse(page.checked.isHidden())
        self.assertIn("1 thing doesn't work", page.check.note.text())
        self.assertEqual([(row.title_text, row.control.text()) for row in page.checked.rows],
                         [("Wi-Fi", "Doesn't work"), ("Graphics", "Works partly"), ("Sound", "Can't tell"), ("Disk nvme0n1", "Works"), ("Memory", "Works")])
        if folder := os.environ.get("PICTURES"):
            page.resize(900, page.sizeHint().height())
            app.processEvents()
            page.grab().save(f"{folder}/check-parts.png")


if __name__ == "__main__":
    unittest.main(verbosity=2)
