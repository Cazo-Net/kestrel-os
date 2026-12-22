"""The store's window. It decides what happens; space.py paints it."""
import json
import os
import random
import re
import time
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QFrame, QMainWindow, QScrollArea

from valcon_apps import ui

from . import catalog, pictures
from .space import Space

HERE = Path(__file__).parent
WORKER = ["/usr/bin/python3", "-I", "-c", "import sys; sys.path.insert(0, sys.argv.pop(1)); from valcon_store.flathub import main; sys.exit(main(sys.argv[1:]))",
          str(HERE.parent)]
ROOT = ["/usr/bin/pkexec", "/usr/lib/valcon-apps/valcon_store/debian.py"]
LIVE = Path("/run/live/medium")
DAY = 86400


def size(count):
    return f"{count / 1e9:.1f} GB" if count >= 1e9 else f"{max(1, round(count / 1e6))} MB"


def app_id(ref):
    return ref.split("/")[1]


class Job:
    """One thing for the store to do: a program that prints JSON lines."""

    def __init__(self, argv, kind="", app=None, offer=None, then=None):
        self.argv, self.kind, self.app, self.offer, self.then = argv, kind, app, offer, then
        self.percent, self.stopping, self.answer, self.process, self.rest = 0, False, {}, None, b""

    def words(self):
        return {"install": "Installing", "remove": "Removing", "update": "Updating"}[self.kind]


class Window(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.setWindowTitle("Valcon Store")
        self.resize(1160, 760)
        self.path = path
        self.catalog = catalog.Catalog(path)
        self.picks = catalog.picks()
        self.queue, self.job, self.watched, self.finished_app = [], None, None, None
        self.body, self.offers, self.source, self.facts, self.sure = None, [], {}, {}, False
        self.updates, self.looked, self.leaving = None, False, False
        self.listing, self.apps, self.page, self.note, self.asked = "home", [], 0, "", ""
        self.icons = {}

        s = self.space = Space()
        self.setCentralWidget(s)
        s.typed.connect(lambda _text: self.typing.start())
        s.entered.connect(self.first_result)
        s.chosen.connect(self.open_app)
        s.leave.connect(self.back)
        s.main.connect(self.main_action)
        s.about.connect(self.toggle_about)
        s.owned.connect(self.show_mine)
        s.remove.connect(self.remove)
        s.stop.connect(self.stop)
        s.watch.connect(self.watch)
        s.further.connect(self.turn_page)
        self.typing = QTimer(self, singleShot=True, interval=130)
        self.typing.timeout.connect(self.search)
        self.quiet = QTimer(self, singleShot=True, interval=8000)
        self.quiet.timeout.connect(lambda: self.job or s.set_work(""))
        self.loader = pictures.Loader(self, s.set_shot)

        for keys, does in ((QKeySequence.StandardKey.Find, self.to_field), (Qt.Key.Key_Escape, self.back), (QKeySequence.StandardKey.Back, self.back),
                           (Qt.Key.Key_PageDown, lambda: self.move(1)), (Qt.Key.Key_PageUp, lambda: self.move(-1)),
                           ("Ctrl+Right", lambda: self.move(1)), ("Ctrl+Left", lambda: self.move(-1))):
            QShortcut(QKeySequence(keys), self, does)
        self.read_installed()
        self.show_home()
        s.find.setFocus()
        QTimer.singleShot(1500, self.freshen)  # after the first picture has come to rest

    def to_field(self):
        self.space.find.setFocus()
        self.space.find.selectAll()

    def move(self, step):
        self.space.turn(step) if self.space.place == "app" else self.turn_page(step)

    # What there is, and what is installed.

    def freshen(self):
        """Fetch Flathub's list if it is older than a day. Nothing runs while the store is closed."""
        listed = catalog.FLATPAK / "appstream/flathub/x86_64/.timestamp"
        try:
            old = listed.stat().st_mtime < time.time() - DAY
        except OSError:
            old = True
        have = catalog.Catalog.info(catalog.CACHE / "catalog.db")
        if old or have.get("made_from") != catalog.stamp(catalog.sources()):
            self.run(Job(["/usr/bin/nice", *WORKER, "refresh"], then=self.freshened))
        self.look_for_updates()
        pictures.tidy()

    def freshened(self, job):
        if job.answer.get("done"):
            self.catalog = catalog.Catalog(self.path)
            if self.listing == "home" and self.space.place == "home" and self.home_apps() != [b.app["key"] for b in self.space.bodies]:
                self.show_home()
            elif self.space.place == "results" and self.listing == "search":
                self.search()

    def look_for_updates(self):
        if not self.looked and any(s == "flathub" for s, _ in self.installed):
            self.looked = True
            self.run(Job([*WORKER, "updates"], then=self.found_updates))

    def found_updates(self, job):
        if job.answer.get("done"):
            # Runtimes that apps share count as one update of their own only when no app has one.
            every = job.answer["updates"]
            self.updates = [r for r in every if r.startswith("app/")] or every[:1]
        self.redraw_mine()

    def read_installed(self):
        """Read what is installed from dpkg's and flatpak's own files, which takes a few milliseconds."""
        found, name = set(), ""
        try:
            with open("/var/lib/dpkg/status", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.startswith("Package: "):
                        name = line[9:].strip()
                    elif line == "Status: install ok installed\n" or line == "Status: hold ok installed\n":
                        found.add(("debian", name))
        except OSError:
            pass
        for base in (catalog.FLATPAK, Path("/var/lib/flatpak")):
            for active in base.glob("app/*/x86_64/*/active"):
                found.add(("flathub", f"app/{active.parts[-4]}/x86_64/{active.parts[-2]}"))
        self.installed = found

    def has(self, offers):
        """The offer that is installed, if any."""
        return next((o for o in offers if (o["source"], o["ref"]) in self.installed), None)

    # Places: home, a search, and the user's own apps.

    def icon(self, app):
        path = app["icon"]
        if path not in self.icons:
            pixmap = QPixmap(path) if path and os.path.exists(path) else QPixmap()
            if pixmap.isNull():
                name = "utilities-terminal" if app["kind"] == "package" else app["name"].lower()
                pixmap = QIcon.fromTheme(name, QIcon.fromTheme("application-x-executable")).pixmap(128, 128)
            self.icons[path if path else app["key"]] = pixmap
            return pixmap
        return self.icons[path]

    @staticmethod
    def clean(app):
        return {**dict(app), "name": ui.plain(app["name"], 80), "summary": ui.plain(app["summary"], 160)}

    def home_apps(self):
        """Nine of the suggestions, others every day."""
        keys = [a["key"] for a in self.catalog.by_keys(self.picks["start"])]
        random.Random(time.strftime("%Y%j")).shuffle(keys)
        return keys[:9]

    def show_home(self):
        self.listing, self.body = "home", None
        apps = [self.clean(a) for a in self.catalog.by_keys(self.home_apps())]
        self.space.show_home(apps, [self.icon(a) for a in apps])

    def show_list(self, listing, apps, note="", page=0, past=True):
        """Show one screenful of apps. More of them lie behind."""
        self.listing, self.apps, self.note, self.body = listing, apps, note, None
        s = self.space
        many = s.per_screen()
        self.page = max(0, min(page, (len(apps) - 1) // many))
        part = [self.clean(a) for a in apps[self.page * many:(self.page + 1) * many]]
        s.show_results(part, [self.icon(a) for a in part], past, note, owned=listing == "mine")
        row = []
        if self.page:
            row.append(("Previous", lambda: self.turn_page(-1)))
        if (self.page + 1) * many < len(apps):
            row.append(("More", lambda: self.turn_page(1)))
        elif listing == "search":
            row.append(("Search every Debian package", self.search_debian))
        if listing == "mine" and self.updates:
            row.append((f"Update {len(self.updates)} app{'s' * (len(self.updates) > 1)}", self.update_all))
        s.set_row(*row)

    def turn_page(self, step):
        if self.space.place == "results":
            to = self.page + step
            if 0 <= to * self.space.per_screen() < len(self.apps):
                self.show_list(self.listing, self.apps, self.note, to, past=step > 0)

    def search(self):
        self.typing.stop()
        text = self.space.find.text().strip()
        if not text:
            if self.space.place != "home":
                self.show_home()
            return
        found = self.catalog.search(text)
        other = catalog.instead_of(text, self.picks["instead"])
        note = "" if found else "Nothing has this name."
        if other:
            use = self.catalog.by_keys(other["use"])
            found = [*use, *(a for a in found if a["key"] not in {u["key"] for u in use})]
            note = f"{other['title']} isn't made for Linux. These are the closest."
        self.show_list("search", found, note)

    def search_debian(self):
        """Look through all of Debian's packages, which also has tools for the terminal."""
        text = self.space.find.text().strip()
        p = QProcess(self)

        def done():
            if self.space.find.text().strip() != text or self.space.place != "results":
                return
            lines = [l.split(" - ", 1) for l in bytes(p.readAllStandardOutput()).decode(errors="replace").splitlines() if " - " in l]
            word = text.lower()
            lines.sort(key=lambda l: (l[0] != word, not l[0].startswith(word), word not in l[0], l[0]))
            apps = [{"key": f"package:{name}", "name": name, "summary": summary, "about": "", "icon": "", "launch": "", "kind": "package",
                     "categories": "", "shots": ""} for name, summary in lines[:200]]
            self.show_list("packages", apps, "Many of these are tools for the terminal." if apps else "Debian has nothing about this.")
        p.finished.connect(done)
        p.start("/usr/bin/apt-cache", ["search", "--", *(re.escape(w) for w in text.split())])

    def first_result(self):
        self.search()
        if self.space.place == "results" and self.space.bodies:
            self.open_app(self.space.bodies[0])

    def show_mine(self):
        self.space.find.clear()
        self.typing.stop()
        self.looked = self.looked and self.updates is not None
        self.look_for_updates()
        self.draw_mine()

    def draw_mine(self, page=0, past=True):
        mine = {a["key"]: a for s, r in self.installed if (a := self.catalog.by_ref(s, r))}
        # What the user added comes before what the image brought along.
        added = {a["key"] for s, r in self.installed if s == "flathub" and (a := self.catalog.by_ref(s, r))}
        apps = sorted(mine.values(), key=lambda a: (a["key"] not in added, a["name"].lower()))
        self.show_list("mine", apps, "" if apps else "Apps that you install are found here.", page, past)

    def redraw_mine(self):
        if self.listing == "mine" and self.space.place == "results":
            self.draw_mine(self.page)

    def back(self):
        place = self.space.place
        self.sure = False
        if place == "about" or place == "install" and self.body:
            self.watched = None
            self.show_app()
            self.show_work()
        elif place == "app" and self.listing != "home":
            self.loader.load([])
            if self.listing == "mine":
                self.draw_mine(self.page, past=False)
            else:
                self.show_list(self.listing, self.apps, self.note, self.page, past=False)
        elif place != "home":
            self.space.find.clear()
            self.show_home()
        if place != "about":
            self.space.find.setFocus()

    # One app.

    def open_app(self, body):
        """Fly to the app that was chosen."""
        self.typing.stop()
        self.body, self.sure = body, False
        app = body.app
        row = next(iter(self.catalog.by_keys([app["key"]])), None)
        self.offers = [dict(o) for o in self.catalog.offers(row["id"])] if row else [
            {"source": "debian", "ref": app["name"], "maker": "", "license": "", "free": 1, "verified": None, "homepage": "", "version": ""}]
        job = next((j for j in [self.job, *self.queue] if j and j.app and j.app["key"] == app["key"]), None)
        self.watch(job) if job else self.show_app()

    def chosen(self):
        app = self.body.app
        return (next((o for o in self.offers if o["source"] == self.source.get(app["key"])), None) or self.has(self.offers)
                or catalog.best(self.offers, app["categories"]))

    def opens(self, app, o):
        return o["source"] == "flathub" or bool(app["launch"]) and app["kind"] != "console-application"

    def show_app(self):
        app, o = self.body.app, self.chosen()
        here = self.has([o])
        shots = json.loads(app["shots"] or "[]")
        fresh = self.space.place not in ("app", "about") or self.space.hero is not self.body
        self.space.show_app(self.body, [s[1:] for s in shots], ("Open" if self.opens(app, o) else "Installed") if here else "Install", owned=bool(here))
        self.space.go.setEnabled(not here or self.opens(app, o))
        self.space.go.setFocus()
        if fresh:
            self.loader.load([s[0] for s in shots])

    def main_action(self):
        """The one amber button: install, open, or try again."""
        app, o = self.body.app, self.chosen()
        if self.space.place == "install" and self.space.failed and self.watched.kind == "remove":
            self.sure = True
            self.remove()
        elif self.has([o]):
            self.launch(app, o)
        else:
            self.install(app, o)

    def install(self, app, o):
        argv = [*ROOT, "install", o["ref"]] if o["source"] == "debian" else [*WORKER, "install", o["ref"]]
        job = Job(argv, "install", app, o, self.changed)
        self.start(job)
        self.watch(job)

    def remove(self):
        if not self.sure:  # a second click, so that a slip doesn't remove anything
            self.sure = True
            self.space.drop.setText("Yes, remove it")
            self.space.set_buttons()
            QTimer.singleShot(4000, self.unsure)
            return
        self.sure = False
        app, o = self.body.app, self.chosen()
        argv = [*ROOT, "remove", o["ref"]] if o["source"] == "debian" else [*WORKER, "remove", o["ref"]]
        job = Job(argv, "remove", app, o, self.changed)
        self.start(job)
        self.watch(job)

    def unsure(self):
        if self.sure:
            self.sure = False
            self.space.drop.setText("Remove")
            self.space.set_buttons()

    def launch(self, app, o):
        if o["source"] == "flathub":
            QProcess.startDetached("/usr/bin/flatpak", ["run", app_id(o["ref"])])
        else:
            QProcess.startDetached("/usr/bin/kstart", ["--application", app["launch"].removesuffix(".desktop")])

    # What is known about an app, for those who ask.

    def toggle_about(self):
        if self.space.place == "about":
            self.show_app()
        else:
            self.show_about()

    @staticmethod
    def origin(o):
        if o["source"] == "debian":
            return "Packaged by Debian and updated together with the system. Installing asks for your password."
        if o["verified"]:
            return "From the app's own maker, which Flathub has confirmed. Installed for you only."
        return "Packaged by the community on Flathub, which has not confirmed a link to the app's maker. Installed for you only."

    def show_about(self):
        app, o = self.body.app, self.chosen()
        facts = self.facts.get(o["ref"]) if o["source"] == "flathub" else {}
        if facts is None:
            self.facts[o["ref"]] = facts = {}
            self.run(Job([*WORKER, "about", o["ref"]], then=lambda j: self.got_facts(o["ref"], j)))
        reach = "Everything that you can reach yourself, as all apps from Debian"
        sizes = ""
        if o["source"] == "flathub":
            reach = "Looking this up" if not facts else "This could not be looked up. Is the internet connected?" if facts.get("error") else \
                "\n".join(words for _, words in facts["permissions"])
            if facts.get("download"):
                sizes = f"{size(facts['download'])} to download, plus shared parts the first time. {size(facts['installed'])} on disk."
        rows = [("Where from", self.origin(o)), ("Made by", o["maker"]), ("Can reach", reach), ("Size", sizes), ("Version", o["version"]),
                ("Licence", o["license"]), ("", "Not open source, so nobody outside its maker can check what it does." if o["free"] == 0 else ""),
                ("", "No longer maintained: " + facts["old"] if facts.get("old") else ""),
                ("Package" if o["source"] == "debian" else "App ID", o["ref"] if o["source"] == "debian" else app_id(o["ref"]))]
        parts = []
        if app["about"]:
            parts += [ui.label(app["about"][:6000], select=True), 0]
        for name, words in rows:
            if words:
                title = ui.label(name, muted=True, wrap=False)
                title.setFixedWidth(96)
                title.setAlignment(Qt.AlignmentFlag.AlignTop)
                line = ui.box(title, ui.label("\n".join(ui.plain(w, 400) for w in words.split("\n")), select=True), across=True, gap=12)
                line.setStretch(1, 1)
                parts.append(line)
        links = []
        if not self.has(self.offers):
            for other in self.offers:
                if other is not o:
                    links.append(ui.button("Use Debian's version" if other["source"] == "debian" else "Use Flathub's version", lambda other=other: self.choose(other)))
        if QUrl(o["homepage"]).scheme() in ("http", "https"):
            links.append(ui.button("Open its website", lambda: QDesktopServices.openUrl(QUrl(o["homepage"])), tip=o["homepage"]))
        if links:
            parts.append(ui.box(*links, 1, across=True))
        inside = ui.page(*parts, 1, margins=28, gap=12)
        panel = QScrollArea()
        look = QPalette(self.space.palette())
        for role, color in ((QPalette.ColorRole.Window, "#0C0E11"), (QPalette.ColorRole.Button, "#161A1F"), (QPalette.ColorRole.ButtonText, "#DDE2E7"),
                            (QPalette.ColorRole.PlaceholderText, "#8D969F")):
            look.setColor(role, QColor(color))
        panel.setPalette(look)
        panel.setAutoFillBackground(True)
        panel.setFrameShape(QFrame.Shape.NoFrame)
        panel.setWidgetResizable(True)
        panel.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        panel.setWidget(inside)
        inside.setAutoFillBackground(True)  # opaque, so that scrolling doesn't paint the stars again
        self.space.show_panel(panel)

    def got_facts(self, ref, job):
        self.facts[ref] = job.answer if job.answer.get("done") else {"error": True}
        if self.space.place == "about" and self.chosen()["ref"] == ref:
            self.show_about()
        if self.facts[ref].get("error"):
            del self.facts[ref]  # try again the next time

    def choose(self, offer):
        self.source[self.body.app["key"]] = offer["source"]
        QTimer.singleShot(0, self.show_about)  # not while the button that called this is still in use

    # Jobs.

    def watch(self, job=None):
        """Show a job in full: the app inside its ring."""
        job = job or self.watched or self.job
        if job is None or job.app is None:
            app = self.finished_app
            if app:
                self.space.set_work("")
                self.open_app(self.body_of(app))
            return
        if self.body is None or self.body.app["key"] != job.app["key"]:
            self.open_app(self.body_of(job.app))
            return
        self.watched = job
        self.space.set_work("")
        self.space.show_install(self.body, self.job_words(job), job.percent / 100, self.can_stop(job))
        self.space.find.clearFocus()

    def body_of(self, app):
        """The app as it is on the screen, or a new one that comes from far away."""
        s = self.space
        found = next((b for b in s.bodies if b.app["key"] == app["key"]), None)
        if not found:
            s.pass_by()
            found = s.new_body(app, self.icon(app))
        return found

    def job_words(self, job):
        return job.words() if job is self.job else f"Waiting for {ui.plain(self.job.app['name'], 40) if self.job and self.job.app else 'an update'}"

    @staticmethod
    def can_stop(job):
        return job.argv[0] != ROOT[0] and job.kind == "install"  # apt must not be cut off halfway

    def show_work(self, text=""):
        """Keep a job in the corner while the user looks at something else."""
        job = self.job
        if text:
            self.quiet.start()
        elif job and job is not self.watched:
            self.quiet.stop()
            text = f"{job.words()} {ui.plain(job.app['name'], 40) if job.app else 'apps'}  {job.percent} %"
        elif self.quiet.isActive():
            return
        self.space.set_work(text)

    def update_all(self):
        self.start(Job([*WORKER, "update"], "update", then=self.updated))
        self.updates = []
        self.redraw_mine()

    def updated(self, job):
        self.updates, self.looked = None, False
        self.look_for_updates()
        self.finished_app = None
        self.show_work("Everything is up to date" if job.answer.get("done") else "" if job.answer.get("stopped") else "The update didn't work")

    def changed(self, job):
        """An install or a removal is over, one way or the other."""
        self.read_installed()
        self.updates, self.looked = None, False
        self.look_for_updates()
        name, seen, answer = ui.plain(job.app["name"], 40), job is self.watched, job.answer
        self.finished_app = job.app
        if answer.get("done"):
            if job.kind == "remove":
                if seen:
                    self.watched = None
                    self.show_app()
                else:
                    self.show_work(f"{name} is removed")
            elif seen:
                opens = self.opens(job.app, job.offer)
                self.space.go.setEnabled(True)
                self.space.arrived("Ready until you shut down" if LIVE.exists() else "Ready", opens)
            else:
                self.show_work(f"{name} is ready")
        elif answer.get("error"):
            if seen:
                self.space.go.setEnabled(True)
                self.space.fail("It didn't work", ui.plain(answer["error"], 220))
            else:
                self.show_work(f"{name} didn't work")
        elif seen:  # stopped, or the password box was closed
            self.watched = None
            self.show_app()
        self.redraw_mine()

    def start(self, job):
        """Run a job after those that are waiting. Only one changes the system at a time."""
        self.queue.append(job)
        self.next()

    def next(self):
        if self.job is None and self.queue:
            self.job = self.queue.pop(0)
            if self.job is self.watched:
                self.space.words = self.job_words(self.job)
                self.space.update()
            self.run(self.job)
            self.show_work()

    def run(self, job):
        p = job.process = QProcess(self)
        if job.argv[0] != ROOT[0]:
            p.setStandardErrorFile(QProcess.nullDevice())
        p.readyReadStandardOutput.connect(lambda: self.hear(job))
        p.finished.connect(lambda code, _status: self.finish(job, code))
        p.errorOccurred.connect(lambda e: e == QProcess.ProcessError.FailedToStart and self.finish(job, 127))
        p.start(job.argv[0], job.argv[1:])

    def hear(self, job):
        *lines, job.rest = (job.rest + bytes(job.process.readAllStandardOutput())).split(b"\n")
        for line in lines:
            try:
                said = json.loads(line)
            except ValueError:
                continue
            if "percent" in said:
                job.percent = said["percent"]
                if job is self.watched and self.space.place == "install":
                    self.space.progress(job.percent / 100)
                elif job is self.job:
                    self.show_work()
            else:
                job.answer = said

    def finish(self, job, code):
        self.hear(job)
        # pkexec says 126 when the password box was closed, but with KDE's box it is 127 and these words.
        dismissed = job.argv[0] == ROOT[0] and (code == 126 or code == 127 and b"Not authorized" in bytes(job.process.readAllStandardError()))
        if not job.answer:
            job.answer = {"stopped": True} if job.stopping or dismissed else {"error": "It stopped before it was finished."}
        if job is self.job:
            self.job = None
        if job.then:
            job.then(job)
        self.next()
        if self.leaving and not self.job:
            self.close()
            QApplication.quit()

    def stop(self):
        job = self.watched
        if job in self.queue:
            self.queue.remove(job)
            job.answer = {"stopped": True}
            job.then(job)
        elif job is self.job and job:
            job.stopping = True
            self.space.halt.alpha.to(0, 200, self.space.now())
            job.process.terminate()
            QTimer.singleShot(5000, lambda: job is self.job and job.process.kill())

    def closeEvent(self, event):
        """Work that has begun is finished in the background, and then the store ends."""
        if self.job or self.queue:
            self.leaving = True
            self.hide()
            event.ignore()
            return
        self.loader.close()
        for p in self.findChildren(QProcess):
            p.blockSignals(True)
            p.terminate()
            p.waitForFinished(1000)
        event.accept()
