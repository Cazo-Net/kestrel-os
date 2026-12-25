#!/usr/bin/env python3
"""Tests of Move from Windows, on made-up folders and disks: python3 test_move.py

Needs PySide6. Nothing outside a folder of its own is read or changed. The bookmarks are read
in the sandbox only when the app is installed, because the sandbox shows /usr alone. Firefox itself runs only there too.
"""
import json
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
HERE = LIB.is_dir()
LIB = LIB if HERE else pathlib.Path("/usr/lib/valcon-apps")
sys.path.insert(0, str(LIB))
home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
os.environ.pop("XDG_CONFIG_HOME", None)

from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton

from valcon_move import bookmarks, disk, files, firefox, window, worker

app = QApplication([])
BASE = pathlib.Path(home.name)
if HERE or subprocess.run(["bwrap", "--unshare-all", "--ro-bind", "/", "/", "true"], capture_output=True).returncode:
    worker.sandbox.wrap = lambda argv, show=(): [sys.executable, *argv[1:]]


def write(path, text="x", when=1_600_000_000):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    os.utime(path, (when, when))
    return path


def a_windows(root):
    """A disk with Windows and two people on it."""
    anna = root / "Users/Anna"
    write(anna / "NTUSER.DAT")
    write(anna / "Documents/letter.txt", "dear")
    write(anna / "Documents/desktop.ini")
    write(anna / "Documents/~$letter.docx")
    write(anna / "Documents/Work/plan.txt", "plan")
    (anna / "Documents/My Music").symlink_to(anna / "Music")
    (anna / "Documents/cloud only.docx").symlink_to("unsupported reparse tag 0x9000601a")
    write(anna / "Pictures/a.jpg", b"\xff" * 3000)
    write(anna / "OneDrive/Documents/tax.pdf", "tax")
    write(anna / "OneDrive/Holiday/plan.txt", "sun")
    (anna / "Videos").mkdir()
    write(anna / "AppData/Local/Google/Chrome/User Data/Default/Bookmarks", json.dumps({"roots": {
        "bookmark_bar": {"type": "folder", "name": "Bookmarks bar", "children": [
            {"type": "url", "name": "<b>Valcon</b>", "url": "https://example.com/"}, {"type": "url", "name": "bad", "url": "javascript:alert(1)"},
            {"type": "folder", "name": "Work", "children": [{"type": "url", "name": "Mail", "url": "http://mail.example/"}]}, {"type": "folder", "name": "Empty", "children": []}]},
        "other": {"type": "folder", "name": "Other", "children": "nonsense"}, "synced": 7}}))
    write(anna / "AppData/Local/Microsoft/Edge/User Data/Default/Bookmarks", b"\x00not json")
    fox = anna / "AppData/Roaming/Mozilla/Firefox/Profiles/x.default/places.sqlite"
    fox.parent.mkdir(parents=True)
    db = sqlite3.connect(fox)
    db.executescript("""CREATE TABLE moz_places (id INTEGER, url TEXT); CREATE TABLE moz_bookmarks (id INTEGER, type INTEGER, fk INTEGER, parent INTEGER, position INTEGER, title TEXT, guid TEXT);
        INSERT INTO moz_places VALUES (1, 'https://a.example/'), (2, 'place:sort=8');
        INSERT INTO moz_bookmarks VALUES (1, 2, NULL, 0, 0, '', 'root________'), (3, 2, NULL, 1, 0, 'toolbar', 'toolbar_____'), (4, 1, 1, 3, 0, 'A', 'aaaaaaaaaaaa'),
            (5, 1, 2, 3, 1, 'Most visited', 'bbbbbbbbbbbb'), (6, 2, NULL, 6, 0, 'loop', 'cccccccccccc')""")
    db.commit()
    db.close()
    write(root / "Users/Ben/Desktop/note.txt")
    write(root / "Users/Public/Documents/shared.txt")
    write(root / "Users/desktop.ini")
    return anna


class TestFirefox(unittest.TestCase):
    def test_nothing_else_names_the_script(self):
        """Firefox reads one start-up script. Move's own takes the place of the one that Valcon's settings name."""
        settings = (LIB.parents[4] / "common/includes" if HERE else pathlib.Path("/")) / "etc/firefox-esr/valcon.js"
        self.assertIn(f'pref("general.config.filename", "{firefox.CONFIG.name}");', settings.read_text())

    @unittest.skipIf(HERE or subprocess.run(["bwrap", "--dev-bind", "/", "/", "--unshare-net", "true"], capture_output=True).returncode, "needs an installed Valcon")
    def test_the_real_firefox(self):
        group = [{"title": "From Edge", "children": [{"title": "Example", "url": "https://example.com/"}, {"title": "Broken", "url": "no address"}]}]
        self.assertEqual(firefox.put(group), 1)
        self.assertEqual(firefox.put(group), 0)  # it is there already


class TestFiles(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(dir=BASE))
        self.anna = a_windows(self.root)
        self.home = self.root / "home"
        for target, name, to in ((files, "home_folder", lambda kind: self.home / {k: n for n, k in files.KINDS}[kind]), (pathlib.Path, "home", lambda: self.home)):
            p = mock.patch.object(target, name, to)
            p.start()
            self.addCleanup(p.stop)

    def bring(self, *names):
        return files.copy([pair for n, pairs in files.sources(self.anna).items() if n in names for pair in pairs])

    def tree(self):
        return sorted(str(p.relative_to(self.home)) for p in self.home.rglob("*") if not p.is_dir())

    def test_people(self):
        self.assertEqual([p.name for p in disk.people(self.root)], ["Anna", "Ben"])
        self.assertEqual(disk.people(self.home), [])

    def test_sizes(self):
        found = {n: files.measure(p) for n, p in files.sources(self.anna).items()}
        self.assertEqual(found["Documents"], {"count": 3, "size": 11, "linked": 1, "unreadable": 0})
        self.assertEqual(found["Pictures"]["size"], 3000)
        self.assertEqual(found["OneDrive"]["count"], 1)

    def test_copy(self):
        state = lambda: {p: (i.st_size, i.st_mtime_ns, i.st_mode) for p in (self.root / "Users").rglob("*") if (i := p.lstat())}
        before = state()
        got = self.bring("Documents", "Pictures", "OneDrive")
        self.assertEqual((got["copied"], got["linked"], got["failed"]), (5, 1, []))
        self.assertEqual(self.tree(), ["Documents/Work/plan.txt", "Documents/letter.txt", "Documents/tax.pdf", "OneDrive/Holiday/plan.txt", "Pictures/a.jpg"])
        self.assertEqual((self.home / "Documents/letter.txt").stat().st_mtime, 1_600_000_000)
        self.assertEqual(before, state())
        self.assertEqual((self.bring("Documents")["copied"], self.bring("Documents")["there"]), (0, 3))

    def test_only_in_onedrive(self):
        (self.anna / "Pictures/away.jpg").write_bytes(b"\0" * 5000)
        flags = {"away.jpg": 0x401620, "a.jpg": 0x420}

        def getxattr(path, name):
            return flags.get(os.path.basename(path), 0x20).to_bytes(4, "little")

        with mock.patch.object(files.os, "getxattr", getxattr):
            got = files.measure(files.sources(self.anna)["Pictures"])
        self.assertEqual((got["count"], got["linked"]), (1, 1))

    def test_nothing_is_replaced(self):
        mine = write(self.home / "Documents/letter.txt", "mine", 1_700_000_000)
        write(self.home / "elsewhere.txt", "safe")
        (self.home / "Documents/tax.pdf").symlink_to(self.home / "elsewhere.txt")
        self.assertEqual(self.bring("Documents")["copied"], 3)
        self.assertEqual(mine.read_text(), "mine")
        self.assertEqual((self.home / "Documents/letter (2).txt").read_text(), "dear")
        self.assertEqual((self.home / "elsewhere.txt").read_text(), "safe")
        self.assertEqual((self.home / "Documents/tax (2).pdf").read_text(), "tax")
        self.assertEqual(self.bring("Documents")["copied"], 0)

    def test_errors(self):
        real = open

        def broken(path, *how, **more):
            if str(path).endswith("letter.txt"):
                raise OSError(5, "Input/output error")
            return real(path, *how, **more)
        with mock.patch("builtins.open", broken):
            got = self.bring("Documents")
        self.assertEqual((got["copied"], [pathlib.Path(f).name for f in got["failed"]]), (2, ["letter.txt"]))
        with mock.patch("os.utime", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
            self.bring("Pictures")
        self.assertFalse([p for p in self.home.rglob(".valcon-move*")])

    def test_a_folder_where_a_file_has_its_name(self):
        write(self.home / "Documents/Work", "mine")
        got = self.bring("Documents")
        self.assertEqual((got["copied"], got["failed"]), (3, []))
        self.assertEqual((self.home / "Documents/Work").read_text(), "mine")
        self.assertEqual((self.home / "Documents/Work (2)/plan.txt").read_text(), "plan")
        self.assertEqual(self.bring("Documents")["there"], 3)

    def test_names_that_are_too_long_here(self):
        """Windows counts 255 letters, Linux 255 bytes."""
        long = {"я" * 200 + n + ".txt": write(self.root / f"long{n}", f"text{n}") for n in "ab"}
        long["ю" * 200] = self.root / "folder"
        write(self.root / "folder/x.txt")
        real = {f: getattr(os, f) for f in ("listdir", "lstat")} | {"open": open}

        def at(path):
            for name, there in long.items():
                if str(path).startswith(str(self.anna)):
                    path = str(path).replace(str(self.anna / "Videos" / name), str(there))
            return path
        with mock.patch.object(files.os, "listdir", lambda p: list(long) if p == str(self.anna / "Videos") else real["listdir"](at(p))), \
                mock.patch.object(files.os, "lstat", lambda p: real["lstat"](at(p))), mock.patch("builtins.open", lambda p, *a: real["open"](at(p), *a)):
            self.assertEqual((self.bring("Videos")["copied"], self.bring("Videos")["there"]), (3, 3))
        found = {p.read_text(): p.name for p in (self.home / "Videos").glob("я*")}
        self.assertEqual(sorted(found), ["texta", "textb"])
        self.assertTrue(all(n.endswith(".txt") for n in found.values()), found)

    def test_a_long_name_directly_in_onedrive(self):
        drive = self.anna / "OneDrive"
        with mock.patch.object(files, "listed", lambda p, real=files.listed: [drive / ("я" * 200 + ".txt")] if p == drive else real(p)):
            [(_from, to)] = files.sources(self.anna)["OneDrive"]
        self.assertLessEqual(len(os.fsencode(os.path.basename(to))), 240)
        self.assertTrue(to.endswith(".txt"))

    def test_dates_that_the_disk_cannot_keep(self):
        """Windows writes 1601 where it knows no date. ext4 begins in 1901, and the next try has to know the file again."""
        real = os.utime
        for when in (-11644473600, 99999999999):
            write(self.anna / "Pictures/a.jpg", "x", when)
            with mock.patch.object(files.os, "utime", lambda p, t: real(p, tuple(min(max(x, -(1 << 31)), 15032385535) for x in t))):
                self.assertEqual((self.bring("Pictures")["copied"], self.bring("Pictures")["there"]), (1, 1))

    def test_browsers_in_a_closed_folder(self):
        real = os.stat

        def stat(path, *args, **kw):
            if "AppData/" in str(path) or "OneDrive/" in str(path):
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **kw)
        with mock.patch.object(os, "stat", stat), mock.patch.object(files, "listed", lambda p, real=files.listed: [] if p.name == "OneDrive" else real(p)):
            self.home.mkdir()
            seen = worker.look({"user": str(self.anna)})
        self.assertEqual((seen["kinds"]["Documents"]["count"], seen["bookmarks"]), (2, {}))
        self.assertIn("OneDrive", seen["kinds"])

    def test_bookmarks(self):
        found = {b["title"]: b["children"] for b in worker.read_bookmarks(self.anna)}
        self.assertEqual(list(found), ["Chrome on Windows", "Firefox on Windows"])
        self.assertEqual(found["Chrome on Windows"], [{"title": "Bookmarks bar", "children": [
            {"title": "<b>Valcon</b>", "url": "https://example.com/"}, {"title": "Work", "children": [{"title": "Mail", "url": "http://mail.example/"}]}]}])
        self.assertEqual(found["Firefox on Windows"], [{"title": "Bookmarks bar", "children": [{"title": "A", "url": "https://a.example/"}]}])
        self.assertEqual(bookmarks.count(found["Chrome on Windows"]), 2)
        deep = {"type": "url", "name": "x", "url": "https://x.example/"}
        for _ in range(900):
            deep = {"type": "folder", "name": "d", "children": [deep]}
        write(self.anna / "AppData/Local/Google/Chrome/User Data/Default/Bookmarks", json.dumps({"roots": {"bookmark_bar": deep}}))
        self.assertEqual([b["title"] for b in worker.read_bookmarks(self.anna)], ["Firefox on Windows"])


class TestDisk(unittest.TestCase):
    def test_candidates(self):
        root = pathlib.Path(tempfile.mkdtemp(dir=BASE))
        a_windows(root)
        big = 400 << 30
        tree = {"blockdevices": [
            {"path": "/dev/nvme0n1", "size": big, "model": "Fast Disk", "children": [
                {"path": "/dev/nvme0n1p1", "fstype": "vfat", "size": 100 << 20, "parttypename": "EFI System"},
                {"path": "/dev/nvme0n1p3", "fstype": "ntfs", "size": big, "label": "Windows", "mountpoints": [None]},
                {"path": "/dev/nvme0n1p4", "fstype": "ntfs", "size": 3 << 30, "parttypename": "Windows recovery environment"},
                {"path": "/dev/nvme0n1p5", "fstype": "ext4", "size": big, "mountpoints": ["/"]},
                {"path": "/dev/nvme0n1p6", "fstype": "BitLocker", "size": big}]},
            {"path": "/dev/sda1", "fstype": "exfat", "size": 64 << 30, "label": "COPY", "mountpoints": [str(root)]},
            {"path": "/dev/sdb1", "fstype": "exfat", "size": 64 << 30, "mountpoints": [home.name]}]}
        with mock.patch.object(disk, "run", return_value=mock.Mock(stdout=json.dumps(tree))):
            found = disk.candidates()
        self.assertEqual([(d["path"], d["locked"]) for d in found], [("/dev/sda1", False), ("/dev/nvme0n1p3", False), ("/dev/nvme0n1p6", True)])
        self.assertEqual(found[1]["model"], "Fast Disk")
        with mock.patch.object(disk, "run", return_value=mock.Mock(stdout="nonsense")):
            self.assertEqual(disk.candidates(), [])

    def test_unlock(self):
        asked = []

        class Error(Exception):
            message = "Failed: wrong key"

        def call_sync(_name, _where, _what, call, values, *_more):
            asked.append(values)
            if "bad" in values:
                raise Error
            return mock.Mock(unpack=lambda: {"ResolveDevice": (["/block/sda3"],), "Unlock": ("/block/dm",), "Get": (list(b"/dev/dm-1\0"),)}[call])

        gi = mock.Mock()
        gi.GLib.Error, gi.GLib.Variant = Error, lambda _kind, value: value
        gi.Gio.bus_get_sync.return_value.call_sync = call_sync
        with mock.patch.dict(sys.modules, {"gi": mock.Mock(repository=gi), "gi.repository": gi}):
            self.assertEqual(disk.unlock("/dev/sda3", " pass word "), "/dev/dm-1")
            self.assertEqual(asked[1], ("pass word", {"read-only": True}))
            disk.unlock("/dev/sda3", "123456" * 8)
            self.assertEqual(asked[4][0], "-".join(["123456"] * 8))
            with self.assertRaisesRegex(disk.DiskError, "48 digits"):
                disk.unlock("/dev/sda3", "bad")


class TestWindow(unittest.TestCase):
    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(dir=BASE))
        a_windows(self.root)
        self.added = self.root / "added.json"
        fake = self.root / "worker.py"
        fake.write_text(f"""import json, pathlib, sys, time
sys.path.insert(0, {str(LIB)!r})
from valcon_move import files, firefox, worker
files.home_folder = lambda kind: pathlib.Path({str(self.root)!r}) / "home" / kind
worker.sandbox.wrap = lambda argv, show=(): [sys.executable, *argv[1:]]
firefox.put = lambda groups: pathlib.Path({str(self.added)!r}).write_text(json.dumps(groups)) and 2
if pathlib.Path({str(self.root / "slow")!r}).exists(): time.sleep(30)
sys.exit(worker.main(sys.argv[1][2:]))
""")
        self.fox = False
        for target, name, to in ((window, "WORKER", [sys.executable, str(fake)]), (disk, "candidates", lambda: self.disks), (firefox, "running", lambda: self.fox)):
            p = mock.patch.object(target, name, to)
            p.start()
            self.addCleanup(p.stop)
        self.disks = [{"path": "/dev/x1", "name": "<b>Windows", "model": "Disk", "size": 5 << 30, "locked": False, "mount": str(self.root)}]
        self.w = window.Window()
        self.w.show()
        self.addCleanup(self.w.close)

    def texts(self):
        return [t.text() for t in self.w.stack.currentWidget().findChildren(QLabel)]

    def press(self, text):
        next(b for b in self.w.stack.currentWidget().findChildren(QPushButton) if b.text() == text).click()

    def until(self, text, seconds=20):
        end = time.time() + seconds
        while not any(text in t for t in self.texts()):
            self.assertLess(time.time(), end, self.texts())
            app.processEvents()
            time.sleep(.01)

    def test_all_the_way(self):
        self.assertIn("<b>Windows", self.texts())
        self.press("Open")
        self.until("Whose files?")
        self.press("Choose")  # Anna, the first
        self.until("What should come along?")
        ticks = {t.text(): t for t in self.w.stack.currentWidget().findChildren(QCheckBox)}
        self.assertEqual(sorted(ticks), ["Bookmarks from Chrome", "Bookmarks from Firefox", "Documents", "OneDrive", "Pictures"])
        ticks["OneDrive"].setChecked(False)
        ticks["Bookmarks from Firefox"].setChecked(False)
        self.press("Bring them over")
        self.until("Your things are here")
        self.assertIn("4 files were copied.", self.texts())
        self.assertTrue(any("1 file is only in OneDrive" in t for t in self.texts()), self.texts())
        self.assertEqual([g["title"] for g in json.loads(self.added.read_text())], ["Chrome on Windows"])
        self.assertTrue((self.root / "home/DOCUMENTS/letter.txt").exists())
        self.press("Bring more")
        self.until("Bring your things along.")

    def test_firefox_is_open(self):
        self.fox = True
        self.press("Open")
        self.until("Whose files?")
        self.press("Choose")
        self.until("What should come along?")
        with mock.patch.object(window.ui, "ask", return_value=False) as ask:
            self.press("Bring them over")
        ask.assert_called_once()
        self.assertFalse((self.root / "home").exists())

    def test_a_folder_that_may_not_be_opened(self):
        real = os.stat

        def stat(path, *args, **kw):
            if "secret" in str(path):
                raise PermissionError(13, "Permission denied")
            return real(path, *args, **kw)
        with mock.patch.object(os, "stat", stat):
            self.w.choose_person("/root/secret")
        self.assertTrue(any("no folders of a Windows user" in t for t in self.texts()))

    def test_no_room(self):
        self.w.user = "x"
        self.w.show_choice({"kinds": {"Pictures": {"count": 3, "size": 9 << 30, "linked": 0, "unreadable": 0}}, "free": 1 << 30, "bookmarks": {}})
        self.assertFalse(self.w.go.isEnabled())
        self.w.boxes["Pictures"].setChecked(False)
        self.assertFalse(self.w.go.isEnabled())

    def test_locked(self):
        self.disks[0] |= {"locked": True, "mount": ""}
        self.w.start()
        for problem in (disk.DiskError("This key doesn't open the disk."), None):
            with mock.patch.object(disk, "unlock", side_effect=problem, return_value="/dev/dm-9"), mock.patch.object(disk, "mount", return_value=str(self.root)):
                if problem:
                    self.press("Open")
                self.w.stack.currentWidget().findChild(window.QLineEdit).setText("key")
                self.press("Open")
                self.until("doesn't open" if problem else "Whose files?")
        self.assertEqual(self.w.opened, [("/dev/dm-9", "/dev/x1")])
        self.w.opened.clear()

    def test_a_disk_that_is_pulled_out(self):
        self.press("Open")
        self.press("Choose")
        self.until("What should come along?")
        (self.root / "Users").rename(self.root / "away")
        self.press("Bring them over")
        self.until("disconnected")

    def test_closing_when_the_work_ends_first(self):
        """The question whether to stop is still open, and then there is nothing left to stop."""
        self.press("Open")
        self.press("Choose")

        def ask(*_a, **_k):
            self.until("What should come along?")
            return True
        with mock.patch.object(window.ui, "ask", ask):
            self.w.close()
        end = time.time() + 2
        while self.w.isVisible() and time.time() < end:
            app.processEvents()
        self.assertFalse(self.w.isVisible())

    def test_stop(self):
        (self.root / "slow").touch()
        self.press("Open")
        self.press("Choose")
        self.until("Looking at")
        self.press("Cancel")
        self.until("Bring your things along.")
        self.disks.clear()
        self.w.start()
        self.assertIn("No disk with Windows was found", self.texts())


if __name__ == "__main__":
    unittest.main()
