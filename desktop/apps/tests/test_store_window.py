#!/usr/bin/env python3
"""Tests of the store's window: python3 test_store_window.py [folder for screenshots].

Needs a display and python3-pyside6. It uses a made-up list, and stand-ins for the programs
that install apps, so nothing on the system changes.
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
for name in ("XDG_CACHE_HOME", "XDG_DATA_HOME"):
    os.environ.pop(name, None)
LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton

from valcon_apps import ui
from valcon_store import catalog, window

app = QApplication([])
FAKE = pathlib.Path(home.name) / "fake.py"
FAKE.write_text("""import json, pathlib, sys, time
say = lambda **k: print(json.dumps(k), flush=True)
kind, job, *refs = sys.argv[1:]
log = pathlib.Path(sys.argv[0]).with_name("log")
with log.open("a") as f: f.write(" ".join(sys.argv[1:]) + "\\n")
if "slow" in "".join(refs): say(percent=10); time.sleep(20)
if "broken" in "".join(refs): say(error="<b>No space left</b>"); sys.exit(1)
if "dismissed" in "".join(refs): sys.exit(126)
if job == "updates": say(done=True, updates=["app/a.Music/x86_64/stable", "runtime/b.B/x86_64/1"])
elif job == "about": say(done=True, download=5e6, installed=2e9, permissions=[[True, "Can read all your files"]], old="")
else: say(percent=50, bytes=5e6); say(done=True)
""")


def pause(ms):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(.005)
    app.processEvents()


def press_key(widget, key):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        app.sendEvent(widget, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))


def entry(key, name, source="debian", ref="", verified=None, free=True, categories=("Network",), **more):
    return {"key": key, "source": source, "ref": ref or key, "name": name, "summary": f"About {name}", "about": "", "keywords": "",
            "categories": list(categories), "icon": "", "maker": "", "license": "", "free": free, "verified": verified, "homepage": "", "version": "",
            "launch": f"{key}.desktop", "kind": "desktop-application", **more}


ENTRIES = [entry("chat", "Chat"), entry("chat", "Chat", "flathub", "app/a.Chat/x86_64/stable", True), entry("dismissed", "Dismissed"),
           entry("music", "Music", "flathub", "app/a.Music/x86_64/stable", False, False, ["Audio"], homepage="file:///etc/passwd", about="<b>bold</b> text"),
           entry("broken", "Broken"), entry("slow", "Slow", "flathub", "app/a.slow/x86_64/stable", True), entry("org.gimp.gimp", "GIMP", categories=["Graphics"])]


class TestWindow(unittest.TestCase):
    def setUp(self):
        self.said, self.answer = [], True
        base = pathlib.Path(home.name)
        catalog.build(base / "test.db", ENTRIES)
        (base / "log").unlink(missing_ok=True)
        fake = [sys.executable, str(FAKE)]
        for target, name, to in ((ui, "tell", lambda _w, title, text="": self.said.append((title, text))),
                                 (ui, "ask", lambda _w, title, *a, **k: self.said.append((title, "")) or self.answer),
                                 (window, "WORKER", [*fake, "flathub"]), (window, "ROOT", [*fake, "root"]),
                                 (window.Window, "freshen", lambda w: None)):
            p = mock.patch.object(target, name, to)
            p.start()
            self.addCleanup(p.stop)
        self.w = window.Window(base / "test.db")
        self.w.installed = set()
        self.w.read_installed = lambda: None
        self.w.show()
        pause(50)
        self.addCleanup(self.w.close)

    def wait(self, limit=15):
        end = time.time() + limit
        app.processEvents()
        while (self.w.job or self.w.queue) and time.time() < end:
            app.processEvents()
            time.sleep(.01)
        app.processEvents()

    def log(self):
        p = pathlib.Path(home.name) / "log"
        return p.read_text().split("\n")[:-1] if p.exists() else []

    def words(self):
        return "\n".join(x.text() for x in self.w.about.widget().findChildren(QLabel))

    def press(self, text):
        next(b for b in self.w.about.widget().findChildren(QPushButton) if b.text() == text).click()

    def names(self):
        return [self.w.grid.item(i).text() for i in range(self.w.grid.count())]

    def open(self, name):
        self.w.find.setText(name)
        press_key(self.w.find, Qt.Key.Key_Return)
        self.assertEqual(self.w.pages.currentIndex(), 1)
        pause(150)  # the pause after typing must not bring the list back
        self.assertEqual(self.w.pages.currentIndex(), 1)

    def test_browse_and_search(self):
        self.assertEqual(self.names(), ["GIMP"])  # the only suggestion that this list has
        self.w.places.setCurrentRow(1)
        self.assertEqual(self.names(), ["Broken", "Chat", "Dismissed", "Slow"])
        self.w.find.setText("mus")
        pause(200)
        self.assertEqual(self.names(), ["Music"])
        self.w.find.setText("photoshop")
        pause(200)
        self.assertEqual(self.names(), ["GIMP"])
        self.assertIn("isn't made for Linux", self.w.note.text())
        self.w.back()
        pause(200)
        self.assertEqual(len(self.names()), 4)

    def test_install_from_debian_or_flathub(self):
        self.open("chat")
        self.press("Install")
        self.wait()
        self.assertEqual(self.log(), ["root install chat"])
        self.assertEqual(self.said, [])
        self.w.about.widget().findChild(QComboBox).activated.emit(1)
        pause(50)
        self.assertIn("comes from the app's own maker", self.words())
        self.press("Install")
        self.wait()
        self.assertIn("flathub install app/a.Chat/x86_64/stable", self.log())
        self.assertEqual(self.said, [])

    def test_unverified_app_asks_first(self):
        self.answer = False
        self.open("music")
        pause(400)
        for part in ("not verified", "Not open source", "Can read all your files", "2.0 GB", "<b>bold</b> text"):
            self.assertIn(part, self.words())
        self.assertFalse([b for b in self.w.about.widget().findChildren(QPushButton) if "website" in b.text()])  # it is not a web address
        self.press("Install")
        self.assertIn("unconfirmed", self.said[0][0])
        self.assertFalse([l for l in self.log() if "install" in l])
        if SHOTS:
            self.w.grab().save(str(SHOTS / "store-app.png"))

    def test_failures(self):
        self.open("broken")
        self.press("Install")
        self.wait()
        self.assertEqual(self.said, [("Installing Broken didn't work", "<b>No space left</b>")])
        self.said.clear()
        self.open("dismissed")
        self.press("Install")
        self.wait()
        self.assertEqual(self.said, [])  # closing the password box is not an error

    def test_queue_and_stop(self):
        self.open("slow")
        self.press("Install")
        self.open("chat")
        self.press("Install")
        self.assertIn("Waiting", [b.text() for b in self.w.about.widget().findChildren(QPushButton)])
        pause(300)
        self.assertTrue(self.w.strip.isVisible())
        self.assertFalse([l for l in self.log() if "chat" in l])
        self.w.halt.click()
        self.wait()
        self.assertEqual(self.said, [])
        self.assertIn("root install chat", self.log())
        self.assertFalse(self.w.strip.isVisible())

    def test_installed_and_updates(self):
        self.w.installed = {("debian", "chat"), ("flathub", "app/a.Music/x86_64/stable")}
        self.w.places.setCurrentRow(10)
        self.wait()
        self.assertEqual(self.names(), ["Chat", "Music"])
        self.assertIn("1 app has an update", self.w.note.text())
        self.assertEqual(self.w.places.item(10).text(), "Installed (1)")
        self.w.more.click()
        self.wait()
        self.assertIn("flathub update", self.log())
        self.assertIn("up to date", self.w.note.text())
        self.assertEqual(self.w.places.item(10).text(), "Installed")
        self.w.open_item(self.w.grid.item(0))
        self.press("Remove")
        self.wait()
        self.assertIn("root remove chat", self.log())

    def test_closing_in_the_middle_asks(self):
        self.open("slow")
        self.press("Install")
        pause(200)
        self.answer = False
        self.assertFalse(self.w.close())
        self.answer = True
        self.assertTrue(self.w.close())


if __name__ == "__main__":
    unittest.main()
