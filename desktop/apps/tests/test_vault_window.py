#!/usr/bin/env python3
"""Tests of the vault's window: python3 test_vault_window.py [folder for screenshots].

Needs a display, bubblewrap and python3-pyside6. It uses a home folder of its own.
"""
import os
import pathlib
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))
sys.path.append(str(LIB.parents[4] / "desktops/kde/includes/usr/lib/valcon"))     # what all of Valcon's windows are made of
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from PySide6.QtCore import QBuffer, QEvent, QMimeData, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QColor, QContextMenuEvent, QDragEnterEvent, QDragMoveEvent, QDropEvent, QImage, QKeyEvent, QPalette
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QLineEdit, QPlainTextEdit, QPushButton

from valcon_apps import ui
from valcon_vault import picture, store, window

store.OPS, store.MEMORY = 1, 8 << 20
app = QApplication([])
GOOD, OTHER = "correct horse battery staple", "kopi susu panas pagi"


def png(w, h, color="#102030", kind="PNG"):
    image, b = QImage(w, h, QImage.Format.Format_RGB32), QBuffer()
    image.fill(QColor(color))
    b.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(b, kind)
    return b.data().data()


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
        self.w.idle_timer.stop()   # it would lock this window during another test, and close the dialogs there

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

    def paste(self, kind, content):
        data = QMimeData()
        data.setData(kind, content)
        if self.w.editor.canInsertFromMimeData(data):
            self.w.editor.insertFromMimeData(data)
        self.wait()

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
        self.paste("image/png", png(900, 500, "#224466"))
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

    def test_pasted_pictures_are_kept_as_they_came(self):
        """This app holds the key, so it must not decode them."""
        self.entry("One", "1")
        jpeg = png(50, 50, kind="JPG") + b"extra"
        with mock.patch.object(QMimeData, "imageData", side_effect=AssertionError), mock.patch.object(window, "QImage", side_effect=AssertionError):
            self.paste("image/jpeg", jpeg)
            self.assertEqual(self.said, [])
            for kind, content in (("image/png", b"\0\0\1\0 not a PNG"), ("image/png", b""), ("image/bmp", b"BM")):
                self.paste(kind, content)
        self.assertEqual(self.said, ["The picture could not be added"] * 2)
        f, = self.w.entries[self.w.entry]["files"]
        self.assertTrue(f["name"].endswith(".jpg"))
        self.assertEqual(self.w.vault.read(self.w.entry, f["id"], picture.LARGEST), jpeg)

    def change_password(self, old, new):
        def fill():
            d = next(d for d in self.w.findChildren(QDialog) if d.isVisible())
            for field, text in zip(d.findChildren(QLineEdit), (old, new, new)):
                field.setText(text)
            d.accept()
        QTimer.singleShot(200, fill)
        self.w.change_password()
        self.wait(.2)

    def test_a_vault_goes_to_the_trash(self):
        w, folder = self.w, self.w.vault.folder
        w.add()
        w.lock()
        with store.Vault._take(folder):
            w.delete_vault()        # another window has it open
        self.assertTrue(folder.is_dir())
        self.assertIn("The vault could not be deleted", self.said)
        with mock.patch.object(ui, "ask", return_value=False):
            w.delete_vault()
        self.assertTrue(folder.is_dir())
        self.shot("delete")
        w.delete_vault()
        self.assertFalse(folder.exists())
        self.assertEqual(w.pages.currentIndex(), 0)
        there = pathlib.Path(home.name) / ".local/share/Trash/files" / folder.name
        self.assertTrue(there.is_dir(), list(pathlib.Path(home.name).rglob("*"))[:20])
        store.Vault.open(there, GOOD).close()       # it can be put back

    def test_change_password(self):
        w = self.w
        self.entry("One", "1")
        w.attach([__file__])
        self.wait()
        self.change_password(GOOD, "password1234")
        self.change_password("wrong", OTHER)
        self.assertEqual(self.said, ["The password was not changed"] * 2)
        self.change_password(GOOD, OTHER)
        self.assertEqual((w.state.text(), w.vault.unfinished), ("Password changed", False))
        self.assertEqual(w.vault.check(), [])

        # Stopped by the screen lock, and finished at the next start
        with mock.patch.object(store.Vault, "renew", side_effect=store.Stopped):
            self.change_password(OTHER, GOOD)
        self.assertTrue(w.vault.unfinished)
        w.on_signal(True)
        self.unlock()
        self.wait(.2)
        self.assertFalse(w.vault.unfinished)
        self.assertEqual(self.said, ["The password was not changed"] * 2)

    def test_a_damaged_vault_says_so(self):
        self.entry("One", "1")
        self.w.lock()
        (self.w.folder / "index").write_bytes(b"junk")
        self.unlock()
        self.assertEqual(self.said, ["This vault's files are not as they were left"])
        self.w.lock()
        (self.w.folder / "index.old").write_bytes(b"junk")
        (self.w.folder / "index").write_bytes(b"junk")
        self.unlock()
        self.assertIn("damaged", self.w.unlock_note.text())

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

    def test_a_full_disk_is_said_once(self):
        w = self.w
        self.entry("One", "1")
        w.editor.setPlainText("precious")
        with mock.patch.object(store, "write_whole", side_effect=OSError(28, "No space left on device")):
            for _ in range(5):   # nobody is there, and it tries again and again
                w.seen -= window.IDLE + 1
                w.check_idle()
                w.save_timer.timeout.emit()
            self.assertEqual(self.said.count("Your text could not be saved"), 1)
            w.lock()             # someone asks for it
            self.assertEqual(self.said.count("Your text could not be saved"), 2)
            w.remove()
            self.assertIn("The entry could not be deleted", self.said)
            self.assertEqual((w.editor.toPlainText(), w.dirty), ("precious", True))
        self.assertTrue(w.save())

    def test_a_folder_that_may_not_be_opened(self):
        with mock.patch.object(os, "stat", side_effect=PermissionError(13, "Permission denied")):
            self.assertFalse(store.is_vault("/root/secret"))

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

    def test_a_low_window_scrolls(self):
        """Windows that share the screen get low. Fields keep their height, and the one to type in stays in sight."""
        w = self.w
        w.on_signal(True)
        w.show_start()
        w.show_form()
        # On a slow computer, the window's first size can still arrive after this one and replace it.
        end = time.time() + 20
        while w.height() != 366 and time.time() < end:
            w.resize(660, 366)
            self.wait(.1)
        self.assertEqual(w.height(), 366)
        for field in (w.name, w.first, w.second):
            self.assertGreaterEqual(field.height(), field.minimumSizeHint().height())
        view = w.pages.currentWidget().viewport()
        self.assertTrue(view.rect().contains(w.name.mapTo(view, w.name.rect().bottomRight())))
        self.shot("vault-low")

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

    def test_a_new_title_stays_when_coming_back(self):
        w = self.w
        self.entry("One", "1")
        self.entry("Two", "2")
        two = w.entry
        w.title.setText("Two, but better")
        w.title.textEdited.emit(w.title.text())
        w.list.setCurrentRow(1)
        self.assertEqual(w.list.item(0).text(), "Two, but better")
        w.list.setCurrentRow(0)
        self.assertEqual((w.entry, w.title.text()), (two, "Two, but better"))
        w.editor.setPlainText("2 changed")
        w.save()
        self.assertEqual(w.vault.entries()[0]["title"], "Two, but better")

    def test_the_open_entry_stays_while_its_text_changes(self):
        """The text that is typed no longer has the word that was searched. Its page may not close under the hands."""
        w = self.w
        self.entry("One", "apple")
        self.entry("Two", "pear")
        w.search.setText("apple")
        w.list.setCurrentRow(0)
        one = w.entry
        w.editor.setPlainText("app")
        w.save_timer.timeout.emit()
        self.assertEqual((w.entry, w.right.currentIndex(), w.list.count()), (one, 1, 1))
        w.search.setText("apples")
        self.assertEqual((w.entry, w.list.count()), (None, 0))

    def drop(self, data):
        view = self.w.editor.viewport()
        at, copy, left, no = view.rect().center(), Qt.DropAction.CopyAction, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
        app.sendEvent(view, QDragEnterEvent(at, copy, data, left, no))
        app.sendEvent(view, QDragMoveEvent(at, copy, data, left, no))
        app.sendEvent(view, QDropEvent(QPointF(at), copy, data, left, no))
        self.wait()

    def test_files_dropped_on_the_text_are_added(self):
        self.entry("One", "1")
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(__file__)])
        self.drop(data)
        self.assertEqual(self.w.editor.toPlainText(), "1")
        self.assertEqual([f["name"] for f in self.w.entries[self.w.entry]["files"]], ["test_vault_window.py"])
        link = QMimeData()
        link.setUrls([QUrl("https://valcon.test/")])
        self.w.editor.insertFromMimeData(link)
        self.assertIn("https://valcon.test/", self.w.editor.toPlainText())

    def test_nothing_is_dropped_silently_during_other_work(self):
        w = self.w
        self.entry("One", "1")
        go = threading.Event()
        w.busy(lambda _stopped: go.wait(20), "")
        w.paste_picture(png(5, 5))
        go.set()
        self.wait()
        self.assertEqual(self.said, ["Valcon Vault is still busy"])

    def test_the_check_stops_for_the_lock(self):
        w = self.w
        self.entry("One", "1")
        ended = []

        def check(stopped=None):
            ended.append(bool(stopped) and stopped.__self__.wait(20))
            return []
        with mock.patch.object(w.vault, "check", check):
            w.check()
            w.on_signal(True)
            self.wait()
        self.assertEqual((ended, w.vault), ([True], None))

    def test_the_result_is_seen_without_an_open_entry(self):
        w = self.w
        self.assertIsNone(w.entry)
        w.check()
        self.wait()
        self.assertEqual(self.said, ["Everything in this vault is intact"])

    def test_the_screen_locks_while_a_result_is_shown(self):
        w = self.w
        self.assertIsNone(w.entry)
        with mock.patch.object(ui, "tell", lambda *_a: w.on_signal(True)), mock.patch.object(sys, "excepthook") as crashed:
            self.change_password(GOOD, OTHER)
        crashed.assert_not_called()
        self.assertIsNone(w.vault)
        self.unlock(OTHER)
        self.wait(.2)
        self.assertFalse(w.vault.unfinished)

    def test_the_screen_locks_while_a_vault_opens(self):
        w = self.w
        w.lock()
        w.password.setText(GOOD)
        w.unlock()
        w.on_signal(True)
        self.wait()
        self.assertIsNone(w.vault)
        self.assertEqual(w.pages.currentIndex(), 1)
        self.unlock()
        self.assertIsNotNone(w.vault)
        w.check()
        self.wait()
        self.assertIsNotNone(w.vault)

    def test_closing_and_locking_during_work(self):
        w = self.w
        self.entry("One", "1")
        w.busy(lambda stopped: stopped.__self__.wait(20), "")
        w.close()
        w.on_signal(True)
        self.wait()
        self.assertFalse(w.isVisible())

    def test_closed_dialogs_keep_no_secrets(self):
        self.entry("One", "1")
        self.change_password("wrong", OTHER)
        QTimer.singleShot(200, lambda: self.w.on_signal(True))
        self.w.show_log()
        self.wait(.1)
        self.assertEqual([d for d in self.w.findChildren(QDialog) if d.layout()], [])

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

        def copy():
            text = next(d for d in self.w.findChildren(QDialog) if d.isVisible()).findChild(QPlainTextEdit)
            text.selectAll()
            found.append(text.createMimeDataFromSelection().hasFormat("x-kde-passwordManagerHint"))
            self.w.on_signal(True)
        found = []
        QTimer.singleShot(200, copy)
        self.w.show_log()
        self.assertEqual(found, [True])

    def test_a_copied_title_stays_out_of_it_too(self):
        self.entry("Secret title", "1")
        title, clipboard = self.w.title, app.clipboard()
        for key, left in ((Qt.Key.Key_C, "Secret title"), (Qt.Key.Key_X, "")):
            clipboard.clear()
            title.selectAll()
            app.sendEvent(title, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.ControlModifier))
            data = clipboard.mimeData()
            self.assertEqual((data.text(), bytes(data.data("x-kde-passwordManagerHint"))), ("Secret title", b"secret"))
            self.assertEqual(title.text(), left)
        self.assertTrue(self.w.dirty)
        title.setText("Secret title")
        for name in ("edit-copy", "edit-cut"):
            clipboard.clear()
            title.selectAll()
            QTimer.singleShot(200, lambda name=name: (app.activePopupWidget().findChild(QAction, name).trigger(), app.activePopupWidget().close()))
            app.sendEvent(title, QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, title.rect().center(), title.mapToGlobal(title.rect().center())))
            self.wait(.4)
            self.assertTrue(clipboard.mimeData().hasFormat("x-kde-passwordManagerHint"), name)
        clipboard.clear()   # Python and Qt would both take it apart at the end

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


class TestOneClient(unittest.TestCase):
    """With --folder, as the workspace of a client starts it."""

    def setUp(self):
        self.said = []
        p = mock.patch.object(ui, "tell", lambda *a, **k: self.said.append(a))
        p.start()
        self.addCleanup(p.stop)
        self.client = pathlib.Path(tempfile.mkdtemp(dir=home.name)) / "northwind"
        self.client.mkdir()
        self.other = pathlib.Path(tempfile.mkdtemp(dir=home.name))
        store.Vault.create(self.other / "Contoso", GOOD).close()
        self.w = window.of_client(self.client / "vaults", "Northwind <b>Ltd</b>\n")
        self.addCleanup(self.w.close)
        self.w.show()

    wait = TestWindow.wait
    shot = TestWindow.shot

    def make(self, name="Notes"):
        w = self.w
        w.show_form()
        w.name.setText(name)
        w.first.setText(GOOD)
        w.second.setText(GOOD)
        w.create()
        self.wait()

    def listed(self):
        self.w.show_start()
        return [self.w.vaults.item(i).text() for i in range(self.w.vaults.count())]

    def test_only_this_clients_vaults(self):
        w = self.w
        self.assertEqual((self.listed(), w.windowTitle()), ([], "Northwind <b>Ltd</b> – Valcon Vault"))
        self.assertFalse(any(b.isVisible() for b in w.findChildren(QPushButton) if b.text() == "Open another folder"))
        self.shot("vault-client")
        self.make()
        self.assertEqual((w.pages.currentIndex(), w.windowTitle()), (2, "Notes – Northwind <b>Ltd</b>"))
        self.assertEqual((self.client / "vaults").stat().st_mode & 0o777, 0o700)
        w.lock()
        self.assertEqual(w.windowTitle(), "Northwind <b>Ltd</b> – Valcon Vault")
        w.password.setText(GOOD)
        w.unlock()
        self.wait()
        self.assertEqual(w.pages.currentIndex(), 2)
        w.lock()
        self.assertEqual(self.listed(), ["Notes"])

    def test_links_to_other_vaults_are_not_followed(self):
        self.make()
        self.w.lock()
        (self.client / "vaults/Contoso").symlink_to(self.other / "Contoso")
        self.assertEqual(self.listed(), ["Notes"])
        self.w.ask_password(self.client / "vaults/Notes")
        (self.client / "vaults/Notes").rename(self.client / "vaults/Old")
        (self.client / "vaults/Notes").symlink_to(self.other / "Contoso")
        self.w.password.setText(GOOD)
        self.w.unlock()
        self.wait()
        self.assertIn("is a link", self.w.unlock_note.text())
        self.assertIsNone(self.w.vault)

    def test_the_folder_becomes_a_link(self):
        (self.client / "vaults").symlink_to(self.other)
        self.assertEqual(self.listed(), [])
        self.make()
        self.assertIn("is a link", self.w.form_error.text())
        self.assertEqual([p.name for p in self.other.iterdir()], ["Contoso"])

    def test_it_does_not_start_in_an_unsafe_place(self):
        link = self.client.parent / "link"
        link.symlink_to(self.client)
        for folder in (link / "vaults", self.client / "no/vaults"):
            with mock.patch.object(window.os, "_exit", side_effect=SystemExit) as gone, self.assertRaises(SystemExit):
                window.of_client(folder, "")
            gone.assert_called_once_with(1)
        self.assertEqual([s[1] for s in self.said], ["These vaults cannot be opened"] * 2)


class TestPictures(unittest.TestCase):
    def test_good(self):
        for size in ((3, 5), (900, 500)):
            w, h, pixels = picture.decode(png(*size))
            self.assertEqual(((w, h), pixels[:3]), (size, b"\x10\x20\x30"))
        self.assertEqual(picture.decode(png(6000, 300))[0], picture.SIDE)

    def test_bad(self):
        good = png(50, 50)
        huge = good[:16] + (60000).to_bytes(4, "big") * 2 + good[24:]
        for data in (b"", b"GIF89a", b"<svg xmlns='http://www.w3.org/2000/svg'/>", good[:40], huge, b"\xff\xd8\xff" + b"x" * 99):
            with self.assertRaises(ValueError):
                picture.decode(data)


if __name__ == "__main__":
    unittest.main()
