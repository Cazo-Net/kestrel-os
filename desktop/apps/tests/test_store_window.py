#!/usr/bin/env python3
"""Tests of the store's window: python3 test_store_window.py [folder for screenshots].

Needs a display and python3-pyside6. It uses a made-up list, and stand-ins for the programs
that install apps, so nothing on the system changes.
"""
import json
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
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from valcon_store import catalog, pictures, space, window

app = QApplication([])
FAKE = pathlib.Path(home.name) / "fake.py"
FAKE.write_text("""import json, pathlib, sys, time
say = lambda **k: print(json.dumps(k), flush=True)
kind, job, *refs = sys.argv[1:]
log = pathlib.Path(sys.argv[0]).with_name("log")
with log.open("a") as f: f.write(" ".join(sys.argv[1:]) + "\\n")
if "slow" in "".join(refs): say(percent=10); time.sleep(3 if "short" in refs[0] else 20)
if "broken" in "".join(refs): say(error="<b>No space left</b>"); sys.exit(1)
if "dismissed" in "".join(refs): print("Error executing command as another user: Not authorized", file=sys.stderr); sys.exit(127)
if "nobody" in "".join(refs): print("Error executing command as another user: No authentication agent found.", file=sys.stderr); sys.exit(127)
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
            "launch": f"{key}.desktop", "kind": "desktop-application", "shots": "", **more}


SHOTS_OF = json.dumps([["https://dl.flathub.org/media/1.png", 752, 408], ["https://dl.flathub.org/media/2.png", 600, 600]])
ENTRIES = [entry("chat", "Chat", shots=SHOTS_OF), entry("chat", "Chat", "flathub", "app/a.Chat/x86_64/stable", True), entry("dismissed", "Dismissed"), entry("nobody", "Nobody"),
           entry("music", "Music", "flathub", "app/a.Music/x86_64/stable", False, False, ["Audio"], homepage="file:///etc/passwd", about="<b>bold</b> text"),
           entry("broken", "Broken"), entry("slow", "Slow", "flathub", "app/a.slow/x86_64/stable", True), entry("org.gimp.gimp", "GIMP", categories=["Graphics"]),
           entry("short", "Short", "flathub", "app/a.slowshort/x86_64/stable", True), entry("plain", "Plain"),
           *(entry(f"game{n}", f"Game {n:02}", categories=["Game"]) for n in range(25))]


class TestWindow(unittest.TestCase):
    def setUp(self):
        base = pathlib.Path(home.name)
        catalog.build(base / "test.db", ENTRIES)
        (base / "log").unlink(missing_ok=True)
        fake = [sys.executable, str(FAKE)]
        self.launched = []
        for target, name, to in ((window, "WORKER", [*fake, "flathub"]), (window, "ROOT", [*fake, "root"]), (window.Window, "freshen", lambda w: None),
                                 (window.Window, "launch", lambda w, app, o: self.launched.append(o["ref"])), (pictures, "fetch", lambda url: url),
                                 (pictures, "decode", self.decode)):
            p = mock.patch.object(target, name, to)
            p.start()
            self.addCleanup(p.stop)
        self.pictures = True
        self.w = window.Window(base / "test.db")
        self.s = self.w.space
        self.w.installed = set()
        self.w.read_installed = lambda: None
        self.w.show()
        pause(50)
        self.addCleanup(self.end)

    def end(self):
        self.w.queue.clear()
        if self.w.job:
            self.w.job.process.kill()
            self.wait()
        self.w.leaving = False
        self.w.close()

    def decode(self, _url):
        if not self.pictures:
            raise ValueError("damaged")
        picture = QImage(752, 408, QImage.Format.Format_RGB888)
        picture.fill(QColor("#3060A0"))
        return 752, 408, bytes(picture.constBits())

    def wait(self, limit=15):
        end = time.time() + limit
        app.processEvents()
        while (self.w.job or self.w.queue) and time.time() < end:
            app.processEvents()
            time.sleep(.01)
        app.processEvents()

    def until(self, true, limit=30):
        """Wait for an answer. A slow computer needs seconds only to start Python."""
        end = time.time() + limit
        while not true() and time.time() < end:
            pause(20)

    def rest(self, limit=8):
        """Wait until nothing moves."""
        end = time.time() + limit
        pause(20)
        while self.s.timer.isActive() and time.time() < end:
            pause(20)
        self.assertFalse(self.s.timer.isActive(), "it never comes to rest")

    def shot(self, name):
        if SHOTS:
            self.rest()
            self.w.grab().save(str(SHOTS / f"store-{name}.png"))

    def log(self):
        p = pathlib.Path(home.name) / "log"
        return p.read_text().split("\n")[:-1] if p.exists() else []

    def words(self):
        return "\n".join(x.text() for x in self.s.panel.findChildren(QLabel))

    def buttons(self):
        return [b.text() for b in self.s.buttons if b.alpha.b > 0]

    def names(self):
        return [b.app["name"] for b in self.s.bodies]

    def type(self, text):
        self.s.find.setText(text)
        self.s.typed.emit(text)
        pause(200)

    def open(self, name):
        self.s.find.setText(name)
        self.s.typed.emit(name)
        press_key(self.s.find, Qt.Key.Key_Return)
        self.assertIn(self.s.place, ("app", "install"))
        pause(200)  # the pause after typing must not bring the list back
        self.assertIn(self.s.place, ("app", "install"))

    def test_search(self):
        self.assertEqual((self.s.place, self.names()), ("home", ["GIMP"]))  # the only suggestion that this list has
        self.shot("home")
        self.type("mus")
        self.assertEqual((self.s.place, self.names()), ("results", ["Music"]))
        self.type("photoshop")
        self.assertEqual(self.names(), ["GIMP"])
        self.assertIn("isn't made for Linux", self.s.note)
        self.type("nothing of the kind")
        self.assertEqual((self.names(), self.s.note), ([], "Nothing has this name."))
        self.w.back()
        self.assertEqual((self.s.place, self.s.find.text()), ("home", ""))

    def test_enter_opens_the_chosen_app(self):
        self.type("game")
        body = self.s.bodies[1]
        press_key(body.hit, Qt.Key.Key_Return)
        self.assertEqual((self.s.place, self.w.body.app["name"]), ("app", body.app["name"]))

    def test_typing_goes_to_the_field(self):
        self.type("chat")
        self.w.open_app(self.s.bodies[0])
        app.sendEvent(self.s, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_M, Qt.KeyboardModifier.NoModifier, "m"))
        pause(200)
        self.assertEqual((self.s.find.text(), self.s.place, self.names()), ("m", "results", ["Music"]))

    def test_screens_of_results(self):
        self.type("game")
        many = self.s.per_screen()
        first = self.names()
        self.assertEqual(len(first), many)
        self.assertIn("More", self.buttons())
        self.shot("results")
        self.w.turn_page(1)
        self.assertFalse(set(first) & set(self.names()))
        self.assertIn("Previous", self.buttons())
        for _ in range(9):
            self.w.turn_page(1)
        self.assertEqual(self.w.page, 24 // many)
        self.assertIn("Search every Debian package", self.buttons())
        self.w.open_app(self.s.bodies[0])
        self.w.back()
        self.assertEqual(self.w.page, 24 // many)  # back where the user was

    def test_pictures(self):
        self.open("chat")
        self.rest()
        self.assertEqual([s.fitted is not None for s in self.s.shots], [True, True])
        self.shot("app")
        self.s.turn(1)
        self.s.turn(1)
        self.assertEqual(self.s.slide.b, 1)
        self.pictures = False
        self.open("game 01")
        self.open("chat")
        self.rest()
        self.assertEqual(self.s.shots, [])  # it moves to the middle, and can still be installed
        self.assertIn("Install", self.buttons())

    def test_install(self):
        self.open("chat")
        press_key(self.s.go, Qt.Key.Key_Return)
        self.assertEqual(self.s.place, "install")
        self.wait()
        self.assertEqual(self.log()[0], "flathub install app/a.Chat/x86_64/stable")  # the maker's own comes first
        self.assertTrue(self.s.done)
        self.w.installed = {("flathub", "app/a.Chat/x86_64/stable")}
        self.assertIn("Open", self.buttons())
        self.shot("ready")
        self.s.go.click()
        self.assertEqual(self.launched, ["app/a.Chat/x86_64/stable"])

    def test_nothing_warns_or_asks_on_the_way(self):
        self.open("music")
        for text in (*self.buttons(), self.s.note, self.s.words, self.s.reason):
            self.assertNotRegex(text.lower(), "verif|warn|trust|communit|risk")
        self.s.go.click()
        self.wait()
        self.assertIn("flathub install app/a.Music/x86_64/stable", self.log())

    def test_about_tells_the_truth(self):
        self.open("music")
        self.s.more.click()
        self.until(lambda: "Looking this up" not in self.words())
        for part in ("Packaged by the community", "not confirmed", "Not open source", "Can read all your files", "2.0 GB", "<b>bold</b> text"):
            self.assertIn(part, self.words())
        self.assertFalse([b for b in self.s.panel.findChildren(QPushButton) if "website" in b.text()])  # it is not a web address
        self.shot("about")
        self.s.more.click()
        self.assertEqual((self.s.place, self.s.panel), ("app", None))

    def test_other_source(self):
        self.open("chat")
        self.s.more.click()
        self.assertIn("own maker", self.words())
        next(b for b in self.s.panel.findChildren(QPushButton) if "Debian" in b.text()).click()
        pause(50)
        self.assertIn("Packaged by Debian", self.words())
        self.s.go.click()
        self.wait()
        self.assertIn("root install chat", self.log())

    def test_failures(self):
        self.open("broken")
        self.s.go.click()
        self.wait()
        self.assertEqual((self.s.failed, self.s.reason), (True, "<b>No space left</b>"))
        self.assertIn("Try again", self.buttons())
        self.shot("failed")
        self.s.go.click()
        self.wait()
        self.assertEqual(self.log().count("root install broken"), 2)
        self.w.back()
        self.assertEqual(self.s.place, "app")
        self.open("dismissed")
        self.s.go.click()
        self.wait()
        self.assertEqual((self.s.place, self.s.failed), ("app", False))  # closing the password box is not an error
        self.open("nobody")
        self.s.go.click()
        self.wait()
        self.assertEqual((self.s.place, self.s.failed), ("install", True))  # but it is one if no box can open

    def test_queue_and_stop(self):
        self.open("slow")
        self.s.go.click()
        self.until(lambda: self.s.ring.b)
        self.assertEqual(self.s.ring.b, .1)
        self.w.back()
        self.assertIn("Installing Slow  10 %", self.buttons())
        self.open("plain")
        self.s.go.click()
        self.assertEqual(self.s.words, "Waiting for Slow")
        self.assertFalse([l for l in self.log() if "plain" in l])
        self.w.back()
        self.open("slow")
        self.assertEqual((self.s.place, self.s.words, self.s.ring.b), ("install", "Installing", .1))
        self.s.halt.click()
        self.wait()
        self.assertEqual((self.s.place, self.s.failed), ("app", False))
        self.assertIn("root install plain", self.log())
        self.assertIn("Plain is ready", self.buttons())
        self.s.work.click()
        self.assertEqual((self.s.place, self.s.hero.app["name"]), ("app", "Plain"))

    def test_my_apps(self):
        self.w.installed = {("debian", "chat"), ("flathub", "app/a.Music/x86_64/stable")}
        self.w.show_mine()
        self.until(lambda: "Update 1 app" in self.buttons())
        self.assertEqual(self.names(), ["Music", "Chat"])  # what the user added comes first
        self.assertIn("Update 1 app", self.buttons())
        self.s.row[0].click()
        self.wait()
        self.assertIn("flathub update", self.log())
        self.assertIn("Everything is up to date", self.buttons())
        self.w.open_app(self.s.bodies[1])
        self.assertIn("Open", self.buttons())
        self.s.drop.click()
        self.assertFalse([l for l in self.log() if "remove" in l])  # one click could be a slip
        self.s.drop.click()
        self.wait()
        self.assertIn("root remove chat", self.log())
        self.assertEqual(self.s.place, "app")

    def test_closing_finishes_the_work(self):
        self.open("short")
        self.s.go.click()
        pause(300)
        with mock.patch.object(QApplication, "quit") as quit_:
            self.assertFalse(self.w.close())
            self.assertFalse(self.w.isVisible())
            self.wait()
            quit_.assert_called_once()

    def test_still_when_idle_and_without_animations(self):
        self.type("chat")
        self.rest()
        painted = []
        with mock.patch.object(space.Space, "paint_stars", lambda *_: painted.append(1)):
            self.s.find.clearFocus()
            pause(100)
            painted.clear()
            pause(700)
            self.assertEqual(painted, [])
        with mock.patch.object(space.Glide, "still", True):
            self.w.open_app(self.s.bodies[0])
            app.processEvents()
            self.assertFalse(self.s.timer.isActive())
            self.assertEqual(self.s.hero.x.at(self.s.now()), self.s.hero.x.b)

    def test_sizes(self):
        self.open("chat")
        for w, h in ((760, 600), (1920, 1080), (1160, 760)):
            self.w.resize(w, h)
            self.rest()
            r = self.s.rect()
            for b in self.s.buttons:
                if b.alpha.b:
                    self.assertTrue(r.contains(b.geometry()), (w, h, b.text()))


class TestPictures(unittest.TestCase):
    def test_addresses(self):
        ok = pictures.ALLOWED.fullmatch
        self.assertTrue(ok("https://dl.flathub.org/media/org/kde/krita/a1/screenshots/image-1_1248x677@1.png"))
        for url in ("http://dl.flathub.org/media/x.png", "https://dl.flathub.org.evil.example/media/x.png", "https://evil.example/media/x.png",
                    "file:///etc/passwd", "https://dl.flathub.org@evil.example/media/x", "https://dl.flathub.org/repo/x", "https://dl.flathub.org/media/x\n"):
            self.assertFalse(ok(url), url)
            with self.assertRaises(ValueError):
                pictures.fetch(url)


if __name__ == "__main__":
    passed = unittest.main(exit=False).result.wasSuccessful()
    home.cleanup()
    sys.stdout.flush()
    os._exit(not passed)  # as ui.start() does it: Python and Qt can crash when they take each other apart
