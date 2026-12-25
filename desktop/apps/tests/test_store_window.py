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
sys.path.append(str(LIB.parents[4] / "desktops/kde/includes/usr/lib/valcon"))     # what all of Valcon's windows are made of
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QPainter
from PySide6.QtWidgets import QApplication, QLabel

from valcon_store import catalog, look, pictures, window

app = QApplication([])
FAKE = pathlib.Path(home.name) / "fake.py"
FAKE.write_text("""import json, pathlib, sys, time
say = lambda **k: print(json.dumps(k), flush=True)
kind, job, *refs = sys.argv[1:]
log = pathlib.Path(sys.argv[0]).with_name("log")
with log.open("a") as f: f.write(" ".join(sys.argv[1:]) + "\\n")
if "frozen" in "".join(refs): say(percent=30); say(waiting=True); time.sleep(1); say(waiting=False); time.sleep(1)
if "slow" in "".join(refs): say(percent=10); time.sleep(3 if "short" in refs[0] else 20)
if "broken" in "".join(refs): say(error="<b>Something odd</b>"); sys.exit(1)
if "refused" in "".join(refs): say(error="This app doesn't fit beside: chat", final=True); sys.exit(1)
if job == "updates" and log.with_name("offline").exists(): say(error="No such ref", offline=True); sys.exit(1)
if "unsaved" in "".join(refs) and job == "remove" and "--close" not in refs: say(error="It is still open.", open=True); sys.exit(1)
if "failing" in "".join(refs) and job == "launch": say(error="no runtime"); sys.exit(1)
if "failing" in "".join(refs) and job == "update": say(error="Hash sum mismatch"); sys.exit(1)
if "dismissed" in "".join(refs): print("Error executing command as another user: Not authorized", file=sys.stderr); sys.exit(127)
if "nobody" in "".join(refs): print("Error executing command as another user: No authentication agent found.", file=sys.stderr); sys.exit(127)
if job == "updates": say(done=True, updates=["app/a.Music/x86_64/stable", "runtime/b.B/x86_64/1"])
elif job == "about": say(done=True, download=5e6, installed=2e9, permissions=[[True, "Can read all your files"]], old="")
elif kind == "package": say(done=True, package="good-tool")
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
           entry("broken", "Broken"), entry("refused", "Refused"), entry("slow", "Slow", "flathub", "app/a.slow/x86_64/stable", True), entry("org.gimp.gimp", "GIMP", categories=["Graphics"]),
           entry("short", "Short", "flathub", "app/a.slowshort/x86_64/stable", True), entry("plain", "Plain"),
           entry("open", "Open one", "flathub", "app/a.unsaved/x86_64/stable", True), entry("failing", "Failing", "flathub", "app/a.failing/x86_64/stable", True), entry("frozen", "Frozen", "flathub", "app/a.frozen/x86_64/stable", True),
           entry("org.openrgb.openrgb", "OpenRGB", "flathub", "app/org.openrgb.OpenRGB/x86_64/stable", True),
           *(entry(f"game{n}", f"Game {n:02}", categories=["Game"]) for n in range(25))]


LAUNCH = window.Window.launch  # the tests put another one in its place


class TestWindow(unittest.TestCase):
    def setUp(self):
        base = pathlib.Path(home.name)
        catalog.build(base / "test.db", ENTRIES)
        (base / "log").unlink(missing_ok=True)
        fake = [sys.executable, str(FAKE)]
        self.launched = []
        for target, name, to in ((window, "WORKER", [*fake, "flathub"]), (window, "ROOT", ["/usr/bin/env", *fake, "root"]), (window, "DEVICES", ["/usr/bin/env", *fake, "devices"]), (window.Window, "freshen", lambda w: None),
                                 (window.Window, "launch", lambda w, item, o: self.launched.append(o["ref"])), (pictures, "fetch", lambda url: url),
                                 (pictures, "decode", self.decode), (window.Window, "ask_apt", lambda w, ref: w.got_facts(ref, {"version": "7.1", "download": 9e6, "installed": 2e7}))):
            p = mock.patch.object(target, name, to)
            p.start()
            self.addCleanup(p.stop)
        self.pictures = True
        with mock.patch.object(window.Window, "read_installed", lambda w: setattr(w, "installed", set())):
            self.w = window.Window(base / "test.db")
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

    def wait(self, limit=30):
        self.until(lambda: not self.w.job and not self.w.queue, limit)

    def until(self, true, limit=90):
        """Wait for an answer. A slow computer needs seconds only to start Python."""
        end = time.time() + limit
        while not true() and time.time() < end:
            pause(20)
        self.assertTrue(true())

    def shot(self, name):
        if SHOTS:
            pause(600)
            self.w.grab().save(str(SHOTS / f"store-{name}.png"))

    def log(self):
        p = pathlib.Path(home.name) / "log"
        return p.read_text().split("\n")[:-1] if p.exists() else []

    @property
    def page(self):
        return self.w.stack.currentWidget()

    def words(self):
        pause(50)
        return "\n".join(x.text() for x in self.page.findChildren(QLabel) if x.isVisible())

    def pills(self):
        return [b.text() for b in self.page.findChildren(look.Pill) if not b.isHidden()]

    def pill(self, text):
        return next(b for b in self.page.findChildren(look.Pill) if b.text() == text and not b.isHidden())

    def cards(self):
        return {c.item.name: c for c in self.page.findChildren(look.Card)}

    def type(self, text):
        self.w.find.setText(text)
        self.w.find.textEdited.emit(text)
        pause(200)

    def open(self, name):
        self.w.find.setText(name)
        self.w.find.textEdited.emit(name)
        press_key(self.w.find, Qt.Key.Key_Return)
        self.assertEqual((self.page.tab, self.w.item.name), ("app", name))
        pause(200)  # the pause after typing must not bring the list back
        self.assertEqual(self.page.tab, "app")

    def test_tabs(self):
        self.assertEqual((self.page.tab, list(self.cards())), ("Discover", ["GIMP"]))  # the only suggestion that this list has
        self.assertIsNone(self.w.hero)
        self.w.tabs.tabs["Create"].click()
        self.assertEqual((self.page.tab, sorted(self.cards())), ("Create", ["GIMP", "Music"]))
        self.assertEqual(len(self.page.findChildren(look.Card)), 2)  # nothing twice
        self.w.back()
        self.assertEqual(self.page.tab, "Discover")
        self.pill("See all tools →").click()
        self.assertEqual(self.page.tab, "group")
        self.w.back()
        self.assertEqual((self.page.tab, self.w.stack.count()), ("Discover", 1))

    def test_featured(self):
        catalog.build(pathlib.Path(home.name) / "test.db", [
            *ENTRIES, entry("com.obsproject.studio", "OBS Studio", "flathub", "app/com.a.Obs/x86_64/stable", True, version="33.0"), entry("org.kde.krita", "Krita")])
        self.w.freshened(window.Job([]))
        self.assertIsNone(self.w.hero)  # it didn't work, so nothing changes
        job = window.Job([])
        job.answer = {"done": True}
        self.w.freshened(job)
        self.w.feature(0)
        self.until(lambda: "5 MB" in self.w.hero.facts)
        self.assertEqual((self.w.hero.item.name, self.w.hero.facts, self.w.hero.item.verified), ("OBS Studio", ["v33.0", "5 MB", "Open Source"], True))
        self.shot("discover")
        self.w.hero.dots[1].click()
        self.assertEqual((self.w.hero.item.name, self.w.hero.facts, self.w.hero.item.verified), ("Krita", ["v7.1", "9 MB", "Open Source"], False))
        self.w.hero.get.click()
        self.wait()
        self.assertIn("root install org.kde.krita", self.log())
        self.w.hero.more.click()
        self.assertEqual((self.page.tab, self.w.item.name), ("app", "Krita"))
        for f in catalog.picks()["featured"]:
            self.assertTrue((look.ART / f"{f['art']}.webp").exists(), f["art"])

    def test_ratings(self):
        self.w.show_tab("Create")
        self.assertIsNone(self.cards()["GIMP"].item.rating)
        job = window.Job([])
        job.answer = {"done": True}
        with mock.patch.object(window.ratings, "read", lambda: {"org.gimp.gimp": [3.86, 728]}):
            self.w.freshened(job)  # they come while the page is open
        self.assertEqual({n: c.item.rating for n, c in self.cards().items()}, {"GIMP": [3.86, 728], "Music": None})
        self.w.open_app(self.cards()["GIMP"].item)
        self.shot("rated")

    def test_search(self):
        self.type("mus")
        self.assertEqual((self.page.tab, list(self.cards())), ("search", ["Music"]))
        self.type("photoshop")
        self.assertEqual(list(self.cards()), ["GIMP"])
        self.assertIn("isn't made for Linux", self.words())
        self.type("nothing of the kind")
        self.assertFalse(self.cards())
        self.assertIn("Nothing has this name.", self.words())
        self.assertEqual(self.w.stack.count(), 2)  # each letter's list replaces the last one
        self.w.back()
        self.assertEqual((self.page.tab, self.w.find.text()), ("Discover", ""))
        self.type("chat")
        self.type("")
        self.assertEqual(self.page.tab, "Discover")

    def test_long_lists_grow(self):
        page = look.Page("group")
        grid = self.w.grid(page, self.w.catalog.group("Games"), portion=6)
        self.assertEqual(len(grid.cards), 6)
        for _ in range(9):
            page.near_end.emit()
        self.assertEqual(len({c.item.key for c in grid.cards}), 25)
        page.deleteLater()

    def test_keyboard(self):
        self.type("game")
        card = list(self.cards().values())[1]
        press_key(card, Qt.Key.Key_Return)
        self.assertEqual((self.page.tab, self.w.item.name), ("app", card.item.name))
        app.sendEvent(self.page, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_M, Qt.KeyboardModifier.NoModifier, "m"))
        pause(200)
        self.assertEqual((self.w.find.text(), self.page.tab, list(self.cards())), ("m", "search", ["Music"]))
        self.w.back()
        self.assertEqual((self.page.tab, self.w.item.name), ("app", card.item.name))  # back through every page
        self.w.back()
        self.w.back()
        self.assertEqual(self.page.tab, "Discover")

    def test_pictures(self):
        self.open("Chat")
        self.until(lambda: len(self.w.shots.full) == 2)
        self.shot("app")
        self.w.resize(look.px(640), look.px(700))
        self.until(lambda: self.w.shots.long > 0)    # the window is smaller now, and there is more to see
        self.w.shots.turn(1)
        self.until(lambda: self.w.shots.at.value > 0)
        self.pictures = False
        self.open("Game 01")
        self.open("Chat")
        self.until(lambda: self.w.shots.isHidden())  # no empty frames, and it can still be installed
        self.assertIn("Install", self.pills())

    def test_install_from_a_card(self):
        self.type("chat")
        card = self.cards()["Chat"]
        self.assertTrue(card.item.verified)
        card.pill.click()
        self.assertNotIn("Install", self.pills())
        self.wait()
        self.assertEqual(self.log()[0], "flathub install app/a.Chat/x86_64/stable")  # the maker's own comes first
        self.assertIn("Chat is ready", self.w.notice.words)
        self.w.installed = {("flathub", "app/a.Chat/x86_64/stable")}
        self.w.show_states()
        self.shot("ready")
        self.assertEqual(card.pill.text(), "Open")
        card.pill.click()
        self.w.notice.pill.click()
        self.assertEqual(self.launched, ["app/a.Chat/x86_64/stable"] * 2)

    def test_nothing_warns_or_asks_on_the_way(self):
        self.open("Music")
        self.assertFalse(self.w.item.verified)  # no badge, because nobody has confirmed its maker
        for text in (*self.pills(), *self.w.head.facts, self.words().replace(self.w.item.app["about"], "")):
            self.assertNotRegex(text.lower(), "verif|warn|trust|communit|risk")
        self.w.stack.currentWidget().go.click()
        self.wait()
        self.assertIn("flathub install app/a.Music/x86_64/stable", self.log())

    def test_about_tells_the_truth(self):
        self.open("Music")
        self.pill("About this app").click()
        self.until(lambda: "Looking this up" not in self.words())
        for part in ("Packaged by the community", "not confirmed", "Not open source", "Can read all your files", "2.0 GB", "<b>bold</b> text"):
            self.assertIn(part, self.words())
        self.assertNotIn("Open Source", self.w.head.facts)
        self.assertNotIn("Open its website", self.pills())  # it is not a web address
        self.shot("about")
        self.pill("About this app").click()
        pause(50)
        self.assertNotIn("Packaged by", self.words())

    def test_other_source(self):
        self.open("Chat")
        self.pill("About this app").click()
        self.until(lambda: "own maker" in self.words())
        self.pill("Use Debian's version").click()
        pause(50)
        self.assertIn("Packaged by Debian", self.words())
        self.assertFalse(self.w.item.verified)
        self.page.go.click()
        self.wait()
        self.assertIn("root install chat", self.log())

    def test_valcons_own_way(self):
        self.w.catalog.db.close()
        catalog.build(pathlib.Path(home.name) / "test.db", [entry("com.valvesoftware.steam", "Steam", "flathub", "app/com.a.Steam/x86_64/stable", False)])
        self.w.catalog = catalog.Catalog(pathlib.Path(home.name) / "test.db")
        self.type("steam")
        self.assertEqual({n: c.pill.text() for n, c in self.cards().items()}, {"Steam": "Install"})  # without Valcon Gaming in the image
        self.w.installed = {("valcon", "valcon-gaming")}
        self.type("steam")
        self.assertEqual({n: c.pill.text() for n, c in self.cards().items()}, {"Valcon Gaming": "Open", "Steam": "Set up"})
        self.cards()["Steam"].pill.click()
        self.assertEqual((self.launched, self.log()), (["valcon-gaming"], []))
        self.w.open_app(self.cards()["Steam"].item)
        self.pill("About this app").click()
        self.assertIn("Set up by Valcon Gaming", self.words())
        self.assertNotIn("Remove", self.pills())

    def test_failures(self):
        self.open("Broken")
        self.page.go.click()
        self.wait()
        self.assertEqual((self.w.notice.words, self.w.notice.more), ("Broken couldn't be installed", "<b>Something odd</b>"))
        self.assertFalse(self.w.notice.timer.isActive())  # it stays until it is read
        self.shot("failed")
        self.w.notice.pill.click()
        self.wait()
        self.assertEqual(self.log().count("root install broken"), 2)
        self.w.notice.shut.click()
        self.assertTrue(self.w.notice.isHidden())
        self.open("Refused")
        self.page.go.click()
        self.wait()
        self.assertEqual((self.w.notice.more, self.w.notice.pill.isHidden()), ("This app doesn't fit beside: chat", True))  # trying again would not help
        self.w.notice.shut.click()
        self.open("Dismissed")
        self.page.go.click()
        self.wait()
        self.assertTrue(self.w.notice.isHidden())  # closing the password box is not an error
        self.assertEqual(self.page.go.text(), "Install")
        self.open("Nobody")
        self.page.go.click()
        self.wait()
        self.assertIn("couldn't be installed", self.w.notice.words)  # but it is one if no box can open
        self.assertIn("question for your password", self.w.notice.more)

    def test_a_failed_update_is_tried_again(self):
        self.w.installed = {("flathub", "app/a.failing/x86_64/stable")}
        self.w.updates, self.w.looked = ["app/a.failing/x86_64/stable"], True
        self.open("Failing")
        self.page.go.click()
        self.wait()
        self.until(lambda: not self.w.looking)
        self.w.updates = ["app/a.Music/x86_64/stable"]  # even if the list says something else by now
        self.w.notice.pill.click()
        self.wait()
        self.assertEqual((self.log().count("flathub update app/a.failing/x86_64/stable"), self.launched), (2, []))

    def test_queue_and_stop(self):
        self.open("Slow")
        go = self.page.go
        go.click()
        self.until(lambda: go.text() == "10 %")
        self.open("Plain")
        self.page.go.click()
        self.assertEqual(self.page.go.text(), "Waiting")
        self.assertFalse([l for l in self.log() if "plain" in l])
        self.page.go.click()
        self.assertEqual((self.page.go.text(), self.w.queue), ("Install", []))  # taken off the list
        self.page.go.click()
        self.open("Slow")
        self.assertEqual((self.page.go.text(), self.page.go.stops), ("10 %", True))
        self.page.go.click()
        self.wait()
        self.assertEqual(self.page.go.text(), "Install")
        self.assertIn("root install plain", self.log())
        self.assertIn("Plain is ready", self.w.notice.words)

    def test_a_second_start_shows_this_window(self):
        self.w.showMinimized()
        self.w.come("", "")
        self.assertFalse(self.w.isMinimized())
        self.w.leaving = True  # it was closed while it installed something, and opened again before that was over
        self.w.come("", "")
        self.assertFalse(self.w.leaving)
        self.assertIn("single=True", (pathlib.Path(look.__file__).parents[3] / "bin/valcon-store").read_text())

    def test_another_app_asks_for_a_search(self):
        self.w.come("updates")
        self.assertEqual(self.w.stack.currentWidget().tab, "Updates")
        self.w.come("find=Slow")
        self.assertEqual((self.w.place(), self.w.find.text()), ("search", "Slow"))

    def test_what_people_type(self):
        for text in ("musci", "music app", "MUSIC!"):
            self.type(text)
            self.assertEqual(next(iter(self.cards()), None), "Music", text)
        self.type("netflix")
        self.assertIn("Open netflix.com", self.pills())

    def test_a_tool_that_no_list_of_apps_has(self):
        def ask(_w, argv, done):
            done(["hydra", "chat", "hydra-gtk", "musci"] if argv[1] == "pkgnames" else [f"{argv[-1][1:-1]} - very fast network logon cracker"] if argv[-1] in ("^hydra$", "^musci$") else [])
        with mock.patch.object(window.Window, "ask", ask):
            self.type("hydra")
            self.assertEqual(next(iter(self.cards())), "hydra")
            self.assertNotIn("Nothing has this name.", self.words())
            self.type("chat")
            self.assertEqual(list(self.cards()).count("chat"), 0)  # the app has it already
            self.type("musci")  # not a misspelled "music" then
            self.assertEqual(list(self.cards()), ["musci"])
            self.assertNotIn("Nothing is called", self.words())
            self.type("hydra")
            self.cards()["hydra"].pill.click()
            self.wait()
        self.assertIn("root install hydra", self.log())
        self.assertEqual((self.w.notice.words, self.w.notice.more), ("hydra is ready", "It works in the terminal."))

    def test_updates_without_the_internet(self):
        offline = pathlib.Path(home.name) / "offline"
        offline.touch()
        self.addCleanup(lambda: offline.unlink(missing_ok=True))
        self.w.installed = {("flathub", "app/a.Music/x86_64/stable")}
        self.w.show_tab("Updates")
        self.until(lambda: "can't be reached" in self.page.words)
        self.assertNotIn("up to date", self.words())
        offline.unlink()
        self.w.show_tab("Discover")
        self.w.show_tab("Updates")
        self.until(lambda: "Update all" in self.pills())

    def test_updates_that_nobody_can_look_for(self):
        self.w.installed = {("flathub", "app/a.Music/x86_64/stable")}
        self.w.updates, self.w.looking, self.w.looked = ["app/a.Music/x86_64/stable"], True, True
        job = window.Job([])
        job.answer = {"error": "Could not get lock"}
        self.w.found_updates(job)
        self.assertEqual(self.w.updates, ["app/a.Music/x86_64/stable"])  # what was known stays
        self.w.updates = None
        self.w.show_tab("Updates")
        self.assertIn("Looking for updates didn't work. Another program", self.page.words)
        self.until(lambda: "Update all" in self.pills())  # it looks again by itself
        self.w.installed, self.w.looked = {("debian", "chat")}, False
        self.w.show_tab("Updates")
        self.w.show_tab("Updates")
        self.assertNotIn("up to date", self.page.words)  # Debian's apps weren't looked at

    def test_an_app_that_valcon_needs(self):
        base = pathlib.Path(home.name)
        (base / "part").write_text("chat plain valcon-tools")
        gone = {"chat": ["Remv valcon-tools [1]", "Remv chat [1]"], "plain": ["Remv plain [1]"]}
        self.w.installed = {("debian", "chat"), ("debian", "plain")}
        with mock.patch.object(window, "PART_OF_VALCON", base / "part"), mock.patch.object(window.Window, "ask", lambda _w, argv, done: done(gone.get(argv[-1], []))):
            self.open("Chat")
            self.assertNotIn("Remove", self.pills())
            self.w.back()
            self.open("Plain")
            self.assertIn("Remove", self.pills())

    def test_a_search_before_the_list_is_here(self):
        base = pathlib.Path(home.name)
        catalog.build(base / "short.db", [e for e in ENTRIES if e["source"] == "debian"])
        self.w.catalog = catalog.Catalog(base / "short.db")
        self.w.come("find=OpenRGB")
        self.assertIn(window.FETCHING, self.words())
        job = window.Job([])
        self.w.freshened(job)                # no internet
        self.assertIn("Most apps need the internet", self.words())
        job.answer = {"done": True}
        self.w.freshened(job)                # the whole list came
        self.assertIn("OpenRGB", self.cards())

    def test_the_list_changes_under_a_page(self):
        """A card must keep to its app, whatever number that has in the new list."""
        base = pathlib.Path(home.name)
        old = self.w.catalog.by_keys(["music", "chat"])
        catalog.build(base / "new.db", [e for e in reversed(ENTRIES) if e["key"] != "chat"])
        self.w.catalog = catalog.Catalog(base / "new.db")
        self.assertEqual([(i.name, i.offers[0]["ref"]) for i in self.w.items(old)], [("Music", "app/a.Music/x86_64/stable")])

    def test_the_first_start_without_the_internet(self):
        with mock.patch.object(window.Window, "has_flathub", lambda _w: False):
            self.w.fetch()
            self.w.finish = lambda *_a: None
            self.w.freshened(window.Job([]))
            self.assertTrue(self.w.later.isActive())
            self.type("chat")
            self.assertFalse(self.w.fetching)  # it has just tried
            with mock.patch.object(window.QTimer, "remainingTime", lambda _t: 0):
                self.type("cha")
            self.assertTrue(self.w.fetching)

    def test_enter_opens_what_is_shown(self):
        self.type("game")
        first = self.page.grid.cards[0].item.key
        with mock.patch.object(self.w, "search", side_effect=AssertionError):
            self.w.first_result()
        self.assertEqual((self.page.tab, self.w.item.key), ("app", first))

    def test_a_long_name_stays_inside(self):
        self.w.resize(look.px(620), look.px(480))
        self.type("w" * 90)
        pause(50)
        self.assertLessEqual(self.page.widget().width(), self.page.viewport().width())

    def test_a_damaged_package(self):
        path = pathlib.Path(home.name) / "tool.deb"
        path.write_text("<html>Not found</html>")
        self.w.come(f"open={path}")
        self.assertIn("This file is damaged", self.words())
        self.assertNotIn("Windows", self.words())

    def test_the_internet_goes_away(self):
        self.open("Frozen")
        go = self.page.go
        go.click()
        self.until(lambda: go.text() == "No internet")
        self.assertTrue(go.stops)
        self.until(lambda: go.text() == "30 %")
        self.wait()
        self.assertEqual(self.w.notice.words, "Frozen is ready")

    def test_a_double_click_does_not_stop(self):
        self.open("Slow")
        go = self.page.go
        with mock.patch.object(look.Pill, "underMouse", lambda _p: True):
            go.click()
            go.click()
            self.assertTrue(self.w.job and not self.w.job.stopping)
            app.sendEvent(go, QEvent(QEvent.Type.Leave))
            go.click()  # the mouse has come back for it
            self.assertTrue(self.w.job.stopping)

    def test_updates(self):
        self.w.installed = {("debian", "chat"), ("flathub", "app/a.Music/x86_64/stable"), ("flathub", "app/a.slowshort/x86_64/stable")}
        self.w.show_tab("Updates")
        self.assertIn("Looking for updates", self.page.words)
        self.until(lambda: "Update all" in self.pills())
        self.assertIn("1 app has a new version", self.words())
        self.assertEqual((list(self.cards()), self.w.tabs.count), (["Music", "Short", "Chat"], 1))  # what the user added comes first
        self.assertEqual(self.cards()["Music"].pill.text(), "Update")
        self.shot("updates")
        self.cards()["Music"].pill.click()
        self.wait()
        self.assertIn("flathub update app/a.Music/x86_64/stable", self.log())
        self.until(lambda: "Update all" in self.pills())
        self.pill("Update all").click()
        self.assertIn("Updating your apps", self.page.words)
        self.wait()
        self.assertIn("flathub update", self.log())
        self.assertEqual(self.w.notice.words, "Everything is up to date")

    def test_remove(self):
        self.w.installed = {("debian", "chat")}
        self.open("Chat")
        self.assertIn("Open", self.pills())
        self.pill("Remove").click()
        self.assertFalse([l for l in self.log() if "remove" in l])  # one click could be a slip
        self.pill("Yes, remove it").click()
        self.wait()
        self.assertIn("root remove chat", self.log())
        self.assertEqual(self.w.notice.words, "Chat is removed")

    def test_remove_an_app_that_is_open(self):
        self.w.installed = {("flathub", "app/a.unsaved/x86_64/stable")}
        self.open("Open one")
        self.pill("Remove").click()
        self.pill("Yes, remove it").click()
        self.wait()
        self.assertEqual((self.w.notice.words, self.w.notice.pill.text()), ("Open one is still open", "Remove it anyway"))
        self.w.notice.pill.click()
        self.wait()
        self.assertEqual(self.w.notice.words, "Open one is removed")
        self.assertIn("flathub remove --close app/a.unsaved/x86_64/stable", self.log())

    def test_an_app_that_does_not_start(self):
        self.open("Failing")
        LAUNCH(self.w, self.w.item, self.w.item.offers[0])
        self.assertEqual(self.w.notice.words, "Opening Failing")
        self.until(lambda: self.w.notice.words == "Failing didn't start")
        self.assertEqual((self.w.notice.more, self.w.notice.pill.text()), ("no runtime", "Try again"))

    def test_closing_finishes_the_work(self):
        self.open("Short")
        self.page.go.click()
        pause(300)
        with mock.patch.object(QApplication, "quit") as quit_:
            self.assertFalse(self.w.close())
            self.assertFalse(self.w.isVisible())
            self.wait()
            quit_.assert_called_once()

    def test_still_when_idle(self):
        self.type("game")
        self.page.setFocus()
        painted = []

        def quiet():
            painted.clear()
            pause(700)
            return not painted
        with mock.patch.object(look, "brush", lambda widget: painted.append(widget) or QPainter(widget)):
            self.until(quiet, 15)

    def test_without_animations(self):
        with mock.patch.object(look, "moves", lambda _w: False):
            self.open("Chat")
            self.assertTrue(self.w.fade.isHidden())
            self.page.scroll.to(0)
            self.assertFalse([m for m in self.w.findChildren(look.Move) if m.state() == look.Move.State.Running])

    def test_sizes(self):
        self.open("Chat")
        for w, h in ((620, 480), (900, 700), (1920, 1080), (1130, 800)):
            self.w.resize(look.px(w), look.px(h))
            pause(60)
            for b in (*self.w.top.findChildren(look.Pressed), self.w.find):
                self.assertTrue(b.parent().rect().contains(b.geometry()), (w, h, b.accessibleName()))
            self.assertFalse(self.w.find.geometry().intersects(self.w.tabs.geometry()), (w, h))
            inside = self.page.inside
            for b in self.page.findChildren(look.Pill):
                if b.isVisible():
                    self.assertTrue(inside.rect().contains(b.rect().translated(b.mapTo(inside, b.rect().topLeft()))), (w, h, b.text()))
        self.w.show_group("Games")
        for w in (620, 900, 1920):
            self.w.resize(look.px(w), look.px(800))
            pause(60)
            last = list(self.cards().values())[-1]
            self.assertLessEqual(last.geometry().bottom(), last.parent().height())

    def test_a_file_that_needs_an_app(self):
        """A Word file and the like: the store shows what opens it."""
        page = self.w.stack.currentWidget
        with mock.patch.dict(self.w.picks, opens=[{"types": ["application/msword"], "use": ["org.gimp.gimp"]}, {"types": ["model/stl"], "use": ["not.there"]},
                                                 {"types": ["x-scheme-handler/mailto"], "use": ["org.gimp.gimp"]}]):
            self.w.come("open=/nowhere/letter.doc")
            pause(500)
            self.assertEqual([c.item.key for c in page().findChildren(look.Card)], ["org.gimp.gimp"])
            self.assertEqual(page().words, "Files like this need this app. Install it, then open the file again.")
            for fetching, says in ((True, "Still fetching"), (False, "Connect to the internet")):
                with mock.patch.object(self.w, "fetching", fetching):
                    self.w.come("open=/nowhere/part.stl")
                    self.assertIn(says, page().words)
            self.w.come("open=mailto:<b>me</b>@example.org")
            self.assertEqual(page().words, "Links like this need this app. Install it, then open the link again."
                                           " Do you read your mail on a website? Choose Gmail or Outlook in Settings, under Apps.")
            self.assertFalse([b for b in page().findChildren(look.Pill) if "Inspect" in b.text()])
            self.w.come("open=/nowhere/letter.exe")
            self.assertIn("for Windows", page().words)

    def test_windows_installer(self):
        """Opening an installer for Windows shows the app for Valcon, never runs the file, and gives way to a search."""
        said = lambda: self.w.stack.currentWidget().words
        titles = lambda: [l.text() for l in self.w.stack.currentWidget().findChildren(QLabel)]
        self.w.come("open=/nowhere/ChatSetup-x64.exe")
        pause(500)
        self.assertEqual(self.w.place(), "search")
        self.assertEqual([c.item.key for c in self.w.stack.currentWidget().findChildren(look.Card)], ["chat"])
        self.assertIn("Here is the app", said())
        self.w.come("open=/nowhere/Photoshop_Set-Up.exe")
        pause(500)
        self.assertEqual([c.item.key for c in self.w.stack.currentWidget().findChildren(look.Card)], ["org.gimp.gimp"])
        self.assertEqual(said(), "Adobe Photoshop isn't made for Linux. This is the closest.")
        self.w.come("open=/nowhere/Install VALORANT.exe")
        self.assertIn("only runs on Windows", said())
        self.w.installed = {("valcon", "valcon-graphics")}
        self.w.come("open=/nowhere/NVIDIA_app_v11.0.1.189.exe")
        self.assertEqual([c.item.key for c in self.w.stack.currentWidget().findChildren(look.Card)], ["valcon-graphics"])
        self.w.come("open=/nowhere/<b>unknown</b> thing.exe")
        pause(500)
        self.assertIn("knows no app", said())
        self.assertTrue(any("<b>unknown" in t or "&lt;b&gt;" in t for t in titles()) or any("thing.exe" in t for t in titles()))
        job = mock.Mock(answer={"done": True})
        self.w.freshened(job)  # a new list came: look again
        self.assertIn("knows no app", said())
        with mock.patch.object(window.QProcess, "startDetached") as start:
            next(b for b in self.w.stack.currentWidget().findChildren(look.Pill) if "Inspect" in b.text()).click()
        self.assertEqual(start.call_args[0], ("/usr/bin/valcon-inspector", ["/nowhere/<b>unknown</b> thing.exe"]))
        self.w.find.setText("game")
        self.w.search()
        self.assertEqual(self.w.stack.currentWidget().installer, "")
        for page in ("open=relative.exe", "open=", "other", ""):
            self.w.come(page)
            self.assertEqual(self.w.stack.currentWidget().installer, "")

    def test_start_an_app_for_windows(self):
        for known, words in (({"programs": [{"name": "A"}]}, ["start", "a" * 24, "0"]), ({"alone": True, "file": "/x/a.exe"}, ["start", "a" * 24, "0"]),
                             ({"file": "/x/a.exe"}, ["open", "/x/a.exe"])):
            app = mock.Mock(key="a" * 24, known=known, first=0)
            with mock.patch.object(window.for_windows, "App", return_value=app), mock.patch.object(window.QProcess, "startDetached") as start, \
                    mock.patch.dict(os.environ):
                os.environ.pop("VALCON_CLIENT", None)
                LAUNCH(self.w, mock.Mock(**{"name": "A"}), {"source": "windows", "ref": "a" * 24})
            command, arguments = start.call_args[0]
            self.assertEqual((command, arguments[-len(words) - 1:]), ("/usr/bin/systemd-run", ["/usr/bin/valcon-windows", *words]))

    def test_run_a_program_for_windows(self):
        """Opening a program itself: what the store says and offers, and that it gets Windows support first."""
        place = pathlib.Path(home.name) / "Games/One/Thing.exe"
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_bytes(b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0" + bytes([0x4C, 1]) + bytes(16) + bytes([2, 1]) + bytes(68) + b"\2" + bytes(400))
        said = lambda: self.page.words
        started = []
        fake = [sys.executable, str(FAKE), "windows"]
        with mock.patch.object(window, "WINDOWS", fake), mock.patch.object(window, "GAMING", ["/nowhere"]), \
                mock.patch.object(window.QProcess, "startDetached", lambda *words: started.append(words)):
            self.w.come(f"open={place}")
            self.assertIn("113 MB", said())
            self.assertEqual(self.pills(), ["Run it", "Run it with its folder", "Inspect this file"])
            self.pill("Run it").click()
            self.until(lambda: started)
            self.assertEqual(self.log(), ["windows add"])
            self.assertEqual(started[0][1][-4:], ["open", "--key", window.windows_file.key(place), str(place)])
            (place.parent / "Thing_Data").mkdir()
            self.w.come(f"open={place}")
            self.assertIn("“Thing_Data” beside it", said())
            self.assertEqual(self.pills(), ["Run it", "Inspect this file"])
            with mock.patch.object(window.support, "ready", lambda proton=False: None if proton else pathlib.Path("/x")):
                started.clear()
                self.pill("Run it").click()
                self.assertEqual(started[0][1][-5:], ["open", "--key", window.windows_file.key(place), "--with-folder", str(place)])
                app = window.for_windows.App(window.windows_file.key(place))
                app.place.mkdir(parents=True)
                app.save(proton=True)   # it did not run in Wine
                self.w.come(f"open={place}")
                self.assertIn("Proton is 599 MB", said())
                started.clear()
                self.pill("Run it with Proton").click()
                self.assertEqual(started[0][1][-6:], ["open", "--with", "proton", "--key", window.windows_file.key(place), str(place)])
                app.save(worked=True, name="thing", programs=[{"name": "Good <b>App</b>", "path": "x.lnk"}])
                self.w.come(f"open={place}")
                self.assertEqual(self.pills(), ["Open Good <b>App</b>", "Install it again", "Inspect this file"])
                # It is one of the user's apps, and can be opened and removed there.
                type(self.w).read_installed(self.w)
                self.w.show_tab("Updates")
                self.assertIn("Windows support", self.cards())
                self.w.open_app(self.cards()["Good <b>App</b>"].item)
                self.assertIn("Remove", self.pills())
                # What runs it is the user's choice.
                self.w.show_about()
                self.pill("Open it with Proton from now on").click()
                self.until(lambda: "Open it with what Valcon chooses from now on" in self.pills())
                self.shot("windows-proton")
                self.assertEqual(window.for_windows.App(app.key).known["choice"], "Proton")
                self.pill("Open it with what Valcon chooses from now on").click()
                self.until(lambda: "Open it with Proton from now on" in self.pills())
                self.w.start_removing(self.w.item, self.w.item.offers[0])
                self.wait()
                self.assertEqual(self.log()[-1], f"windows remove {app.key}")
            # A protected game is left to Valcon Gaming.
            gaming = pathlib.Path(home.name) / "gaming"
            gaming.write_text("#!/bin/sh\necho '{\"answer\": \"no\", \"title\": \"<b>This game\", \"text\": \"It needs Windows.\"}'\n")
            gaming.chmod(0o755)
            with mock.patch.object(window, "GAMING", [str(gaming), "can-run"]):
                self.w.come(f"open={place}")
                self.assertIn("<b>This game. It needs Windows.", said())
                self.assertEqual(self.pills(), ["See how to play it", "Inspect this file"])

    def test_a_program_downloaded_for_linux(self):
        """An AppImage, a package and things for other systems: what the store says and offers, and what the buttons start."""
        place = pathlib.Path(home.name) / "Downloads"
        place.mkdir(exist_ok=True)
        app, started = b"\x7fELF\2\1\1\0AI\2".ljust(18, b"\0") + b"\x3e\0" + bytes(100), []

        def come(name, data):
            (place / name).write_bytes(data)
            self.w.come(f"open={place / name}")
            return self.page.words
        with mock.patch.object(window.QProcess, "startDetached", lambda *words: started.append(words)), \
                mock.patch.object(window, "PACKAGE", ["/usr/bin/env", sys.executable, str(FAKE), "package"]):
            said = come("GIMP-3.0-x86_64.AppImage", app)
            self.assertIn("keeps it up to date", said)
            self.assertEqual((list(self.cards()), self.pills()), (["GIMP"], ["Install", "Run it", "Run it with your files", "Inspect this file"]))
            self.shot("appimage")
            self.pill("Run it").click()
            self.pill("Run it with your files").click()
            self.assertEqual([[*s[1][-5:-3], *s[1][-2:-1]] for s in started], [["open", "--key", "--apart"], ["open", "--key", "--with-my-files"]])
            said = come("Unheard_1.0.AppImage", app)
            self.assertNotIn("up to date", said)
            self.assertEqual(self.cards(), {})
            for name, data, words in (("gimp.rpm", b"\xed\xab\xee\xdb", "Fedora"), ("Gimp.apk", b"PK\3\4", "Android")):
                self.assertIn(words, come(name, data))
                self.assertEqual((list(self.cards()), self.pills()), (["GIMP"], ["Install", "Inspect this file"]))
            ref = "[Flatpak Ref]\nName=a.Music\nUrl=https://{}/repo/\n"
            come("music.flatpakref", ref.format("dl.flathub.org").encode())
            self.assertEqual(list(self.cards()), ["Music"])
            self.assertIn("comes from evil.example", come("music.flatpakref", ref.format("evil.example").encode()))
            self.assertEqual(self.cards(), {})
            self.assertIn("damaged", come("x.deb", b"!<arch>\ndebian-binary   "))
            self.assertEqual(self.pills(), ["Inspect this file"])
            with mock.patch.object(window.linux_file, "package", lambda path: {"package": "good<b>tool", "version": "1.0"}):
                self.assertIn("installs good<b>tool 1.0", come("x.deb", b"!<arch>\ndebian-binary   "))
                self.shot("deb")
                with mock.patch.object(window.for_linux, "remember") as remember:
                    self.pill("Install this file").click()
                    self.wait()
                    remember.assert_called_with("good-tool")
                self.assertEqual(self.log()[-1], f"package {place / 'x.deb'} {window.for_linux.key_of(place / 'x.deb')}")
        # They are among the user's apps, and can be removed there.
        mine = window.for_linux.App("a" * 24)
        mine.place.mkdir(parents=True)
        mine.save(worked=True, name="Good App")
        with mock.patch.object(window.for_linux, "packages", lambda: {"good-tool": None}), \
                mock.patch.object(window, "LINUX", [sys.executable, str(FAKE), "linux"]):
            type(self.w).read_installed(self.w)
            self.w.show_tab("Updates")
            self.w.open_app(self.cards()["good-tool"].item)
            self.w.toggle_about()
            self.assertIn("From a package file", self.words())
            self.w.start_removing(self.w.item, self.w.item.offers[0])
            self.wait()
            self.assertEqual(self.log()[-1], "root remove good-tool")
            self.w.show_tab("Updates")
            self.w.open_app(self.cards()["Good App"].item)
            self.assertIn("Remove", self.pills())
            self.w.start_removing(self.w.item, self.w.item.offers[0])
            self.wait()
            self.assertEqual(self.log()[-1], f"linux remove {mine.key}")

    def test_lights_need_the_system_too(self):
        """An app for lights gets its access with the install, and loses it when it goes."""
        self.type("openrgb")
        item = self.cards()["OpenRGB"].item
        self.w.install(item, item.offers[0])
        self.until(lambda: "ready" in self.w.notice.words)
        self.w.start_removing(item, item.offers[0])
        self.until(lambda: "removed" in self.w.notice.words)
        self.assertEqual(self.log(), ["flathub install app/org.openrgb.OpenRGB/x86_64/stable", "devices allow org.openrgb.OpenRGB",
                                      "flathub remove app/org.openrgb.OpenRGB/x86_64/stable", "devices forbid org.openrgb.OpenRGB"])

    def test_lights_without_the_password(self):
        with mock.patch.object(window, "DEVICES", ["/bin/false"]):
            self.type("openrgb")
            item = self.cards()["OpenRGB"].item
            self.w.install(item, item.offers[0])
            self.until(lambda: "can't reach your devices yet" in self.w.notice.words)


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
