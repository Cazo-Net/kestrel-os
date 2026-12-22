#!/usr/bin/env python3
"""Tests of the vault's window: python3 test_vault_window.py [folder for screenshots].

Needs a display, bubblewrap and python3-pyside6. It uses a home folder of its own.
"""
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from PySide6.QtCore import QMimeData, QTimer
from PySide6.QtGui import QColor, QImage, QPalette
from PySide6.QtWidgets import QApplication, QLabel

from valcon_apps import ui
from valcon_vault import picture, store, window

store.OPS, store.MEMORY = 1, 8 << 20
app = QApplication([])
GOOD = "correct horse battery staple"


class TestWindow(unittest.TestCase):
    count = 0

    def setUp(self):
        TestWindow.count += 1
        self.said = []
        for name, answer in (("tell", None), ("ask", True)):
            p = mock.patch.object(ui, name, lambda *a, answer=answer, **k: self.said.append(a[1]) or answer)
            p.start()
            self.addCleanup(p.stop)
        self.w = w = window.Window()
        self.addCleanup(self.close)
        w.show()
        w.show_form()
        w.name.setText(f"Northwind {self.count}")
        w.first.setText(GOOD)
        w.second.setText(GOOD)
        w.create()
        self.wait()
        self.assertEqual(w.pages.currentIndex(), 2)

    def close(self):
        self.wait()
        self.w.dirty = False
        self.w.close()

    def wait(self, seconds=.05):
        end = time.time() + seconds
        while time.time() < end or self.w.job:
            app.processEvents()
            time.sleep(.005)

    def shot(self, name):
        self.wait(.3)
        if SHOTS:
            SHOTS.mkdir(exist_ok=True)
            self.w.grab().save(str(SHOTS / f"{name}.png"))

    def entry(self, title, text=""):
        self.w.add()
        self.w.title.setText(title)
        self.w.editor.setPlainText(text)
        self.w.changed()
        self.assertTrue(self.w.save())

    def unlock(self, password=GOOD):
        self.w.password.setText(password)
        self.w.unlock()
        self.wait()

    def test_write_attach_lock_and_unlock(self):
        w = self.w
        self.entry("Kick-off call", "Testing window: 4 to 15 January.")
        self.entry("Exposed backup on files.northwind.test")
        self.entry("Admin login without rate limit",
                   "Found while checking the approved hosts.\n\nSteps\n1. Open the login page of the staging site.\n"
                   "2. Send 200 wrong passwords in a minute. None is refused.\n\nThe client confirmed the test account on the phone.")
        image = QImage(900, 500, QImage.Format.Format_RGB32)
        image.fill(QColor("#224466"))
        data = QMimeData()
        data.setImageData(image)
        w.editor.insertFromMimeData(data)
        self.wait()
        path = pathlib.Path(home.name) / "requests.pcap"
        path.write_bytes(os.urandom(3_456_789))
        w.attach([str(path)])
        self.wait()
        self.assertEqual([f["name"][:10] for f in w.entries[w.entry]["files"]], ["Screenshot", "requests.p"])
        self.shot("vault-entry")
        w.search.setText("PASSWORDS login")
        self.assertEqual(w.list.count(), 1)
        w.search.clear()
        shown = w.entry
        w.on_signal(True)
        self.assertIsNone(w.vault)
        self.assertEqual((w.editor.toPlainText(), w.title.text(), w.list.count(), w.texts, w.entries), ("", "", 0, {}, {}))
        self.assertFalse(w.editor.document().isUndoAvailable())
        self.shot("vault-locked")
        self.unlock("wrong")
        self.assertEqual(w.pages.currentIndex(), 1)
        self.unlock()
        self.assertEqual(w.list.count(), 3)
        w.list.setCurrentRow(0)
        self.assertEqual(w.entry, shown)
        self.assertIn("200 wrong", w.editor.toPlainText())
        w.list.setCurrentRow(2)
        self.assertIn("Testing window", w.editor.toPlainText())
        w.show_start()
        self.shot("vault-start")
        self.assertEqual(self.said, [])

    def test_changes_are_saved_when_leaving(self):
        w = self.w
        self.entry("One", "1")
        self.entry("Two", "2")
        two = w.entry
        w.editor.setPlainText("2 changed")
        w.list.setCurrentRow(1)
        self.assertEqual(w.vault.text(two), "2 changed")
        w.editor.setPlainText("1 changed")
        w.lock()
        self.unlock()
        self.assertEqual(sorted(w.texts.values()), ["1 changed", "2 changed"])

    def test_a_full_disk_keeps_the_text_on_screen(self):
        w = self.w
        self.entry("One", "1")
        self.entry("Two", "2")
        w.editor.setPlainText("precious")
        with mock.patch.object(store, "write_whole", side_effect=OSError(28, "No space left on device")):
            w.lock()
            w.list.setCurrentRow(1)
            self.assertEqual(w.editor.toPlainText(), "precious")
            self.assertIsNotNone(w.vault)
        self.assertTrue(self.said)
        self.assertTrue(w.save())
        self.assertIn("precious", w.texts.values())

    def test_locking_during_a_copy(self):
        w = self.w
        self.entry("One", "1")
        path = pathlib.Path(home.name) / "big"
        with open(path, "wb") as f:
            f.truncate(300 << 20)
        w.attach([str(path)])
        self.assertIsNotNone(w.job)
        w.on_signal(True)
        self.wait()
        self.assertIsNone(w.vault)
        self.unlock()
        self.assertEqual(w.vault.entries()[0]["files"], [])
        self.assertEqual(w.vault.check(), [])

    def test_idle(self):
        self.w.check_idle()
        self.assertIsNotNone(self.w.vault)
        self.w.seen -= window.IDLE + 1
        self.w.check_idle()
        self.assertIsNone(self.w.vault)

    def test_locking_closes_open_windows(self):
        self.entry("One", "1")
        QTimer.singleShot(200, lambda: self.w.on_signal(True))
        self.w.show_log()
        self.assertIsNone(self.w.vault)

    def test_delete(self):
        self.entry("One", "1")
        self.w.attach([__file__])
        self.wait()
        self.w.detach(self.w.entries[self.w.entry]["files"][0])
        self.w.remove()
        self.assertEqual((self.w.list.count(), self.w.right.currentIndex()), (0, 0))

    def test_copied_text_stays_out_of_the_clipboard_history(self):
        self.entry("One", "secret text")
        self.w.editor.selectAll()
        data = self.w.editor.createMimeDataFromSelection()
        self.assertEqual((data.text(), bytes(data.data("x-kde-passwordManagerHint"))), ("secret text", b"secret"))
        self.assertFalse(data.hasHtml())

    def test_names_are_never_html(self):
        self.entry("<b>x</b>", "<img src=file:///etc/passwd>")
        self.w.vault.attach_bytes(self.w.entry, "<h1>\u202egnp.exe", b"")
        self.w.fill()
        self.w.show_files()
        texts = [x.text() for x in self.w.files_area.findChildren(QLabel)]
        self.assertIn("<h1> gnp.exe", texts)
        for x in (*self.w.files_area.findChildren(QLabel), self.w.unlock_name, self.w.unlock_note):
            self.assertEqual(x.textFormat(), x.textFormat().PlainText)

    def test_theme_change(self):
        self.entry("One", "1")
        self.w.vault.attach_bytes(self.w.entry, "a.txt", b"")
        self.w.fill()
        p = QPalette(app.palette())
        p.setColor(QPalette.ColorRole.Window, QColor("#ffffff"))
        with mock.patch.object(self.w, "show_files") as again:
            self.addCleanup(app.setPalette, app.palette())
            app.setPalette(p)
            self.wait()
            again.assert_called()


class TestPictures(unittest.TestCase):
    def png(self, w, h):
        from PySide6.QtCore import QBuffer
        image, b = QImage(w, h, QImage.Format.Format_RGB32), QBuffer()
        image.fill(QColor("#102030"))
        b.open(QBuffer.OpenModeFlag.WriteOnly)
        image.save(b, "PNG")
        return b.data().data()

    def test_good(self):
        for size in ((3, 5), (900, 500)):
            w, h, pixels = picture.decode(self.png(*size))
            self.assertEqual(((w, h), pixels[:3]), (size, b"\x10\x20\x30"))
        self.assertEqual(picture.decode(self.png(6000, 300))[0], picture.SIDE)

    def test_bad(self):
        good = self.png(50, 50)
        huge = good[:16] + (60000).to_bytes(4, "big") * 2 + good[24:]
        for data in (b"", b"GIF89a", b"<svg xmlns='http://www.w3.org/2000/svg'/>", good[:40], huge, b"\xff\xd8\xff" + b"x" * 99):
            with self.assertRaises(ValueError):
                picture.decode(data)


if __name__ == "__main__":
    unittest.main()
