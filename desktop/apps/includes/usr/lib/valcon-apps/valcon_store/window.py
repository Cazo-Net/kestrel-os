"""The store's window: groups on the left, apps in the middle, and a page for each app."""
import json
import os
import re
import time
from pathlib import Path

from PySide6.QtCore import QProcess, QRect, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (QComboBox, QFrame, QLineEdit, QListView, QListWidget, QListWidgetItem, QMainWindow, QProgressBar,
                               QScrollArea, QSizePolicy, QStackedWidget, QStyle, QStyledItemDelegate)

from valcon_apps import ui

from . import catalog

HERE = Path(__file__).parent
WORKER = ["/usr/bin/python3", "-I", "-c", "import sys; sys.path.insert(0, sys.argv.pop(1)); from valcon_store.flathub import main; sys.exit(main(sys.argv[1:]))",
          str(HERE.parent)]
ROOT = ["/usr/bin/pkexec", "/usr/lib/valcon-apps/valcon_store/debian.py"]
LIVE = Path("/run/live/medium")
DAY = 86400
APP = Qt.ItemDataRole.UserRole
NOTE, BADGE = APP + 1, APP + 2
ICONS = {"Start here": "go-home", "Internet": "applications-internet", "Office": "applications-office", "Pictures": "applications-graphics",
         "Music and video": "applications-multimedia", "Development": "applications-development", "Security": "security-high",
         "Games": "applications-games", "Learning": "applications-education", "Tools": "applications-utilities", "Installed": "view-list-details"}


def size(count):
    return f"{count / 1e9:.1f} GB" if count >= 1e9 else f"{max(1, round(count / 1e6))} MB"


def app_id(ref):
    return ref.split("/")[1]


class Tiles(QStyledItemDelegate):
    """Draws an app as a tile: its picture, name, one line about it, and a word at the right."""

    def sizeHint(self, option, index):
        view = self.parent()
        width = view.viewport().width() - 2
        return QSize(width // max(1, width // 330), option.fontMetrics.height() * 2 + 34)

    def paint(self, p, option, index):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(option.rect).adjusted(4.5, 4.5, -4.5, -4.5)
        over = option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected)
        p.setPen(ui.tint(.14))
        p.setBrush(ui.tint(.13 if over else .07))
        p.drawRoundedRect(area, 10, 10)
        inside = area.adjusted(12, 8, -12, -8).toRect()
        index.data(Qt.ItemDataRole.DecorationRole).paint(p, QRect(inside.x(), inside.y(), 40, inside.height()))
        inside.setLeft(inside.left() + 52)
        badge = index.data(BADGE) or ""
        p.setFont(ui.font("note"))
        taken = p.fontMetrics().horizontalAdvance(badge) + 8 if badge else 0
        p.setPen(option.palette.color(ui.Role.Highlight))
        p.drawText(inside, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight, badge)
        for text, kind, role, where, less in ((index.data(), "strong", ui.Role.WindowText, Qt.AlignmentFlag.AlignTop, taken),
                                              (index.data(NOTE), "note", ui.Role.PlaceholderText, Qt.AlignmentFlag.AlignBottom, 0)):
            p.setFont(ui.font(kind))
            p.setPen(option.palette.color(role))
            p.drawText(inside, where, p.fontMetrics().elidedText(text or "", Qt.TextElideMode.ElideRight, inside.width() - less))
        p.restore()


class Grid(QListWidget):
    def __init__(self):
        super().__init__()
        self.setItemDelegate(Tiles(self))
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.viewport().setAutoFillBackground(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.scheduleDelayedItemsLayout()


class Job:
    """One thing for the store to do: a program that prints JSON lines."""

    def __init__(self, argv, title="", ref="", then=None, quiet=False):
        self.argv, self.title, self.ref, self.then, self.quiet = argv, title, ref, then, quiet
        self.percent, self.stopping, self.answer, self.process, self.rest = 0, False, {}, None, b""


class Window(ui.ThemeWatch, QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.setWindowTitle("Valcon Store")
        self.resize(1120, 740)
        self.path = path
        self.catalog = catalog.Catalog(path)
        self.picks = catalog.picks()
        self.queue, self.job, self.shown, self.source = [], None, None, {}
        self.facts, self.updates, self.looked = {}, None, False
        self.icons = {}

        self.places = ui.rows()
        self.places.setItemDelegate(QStyledItemDelegate(self.places))
        self.places.setFixedWidth(196)
        self.places.setIconSize(QSize(20, 20))
        for name, icon in ICONS.items():
            item = QListWidgetItem(QIcon.fromTheme(icon), name)
            item.setData(APP, name)
            item.setSizeHint(QSize(160, 38))
            self.places.addItem(item)
        self.places.currentItemChanged.connect(lambda item, _old: item and self.open_place())
        self.places.itemClicked.connect(lambda item: self.open_place())

        self.find = QLineEdit()
        self.find.setPlaceholderText("Search all apps")
        self.find.setClearButtonEnabled(True)
        self.find.addAction(QIcon.fromTheme("edit-find"), QLineEdit.ActionPosition.LeadingPosition)
        self.find.textChanged.connect(lambda _text: self.typing.start())
        self.find.returnPressed.connect(self.first_result)
        self.typing = QTimer(self, singleShot=True, interval=90)
        self.typing.timeout.connect(self.search)

        self.heading = ui.label("", "title")
        self.note = ui.label("", muted=True)
        self.more = ui.button("", lambda: None)
        self.grid = Grid()
        self.grid.itemActivated.connect(self.open_item)
        self.grid.itemClicked.connect(self.open_item)
        top = ui.box(ui.box(self.heading, self.note, gap=4), self.more, across=True, margins=(4, 0, 8, 8))
        top.setStretch(0, 1)
        listing = ui.page(top, self.grid)
        listing.layout().setStretch(1, 1)

        self.about = QScrollArea()
        self.about.setWidgetResizable(True)
        self.about.setFrameShape(QFrame.Shape.NoFrame)
        self.about.viewport().setAutoFillBackground(False)
        self.pages = QStackedWidget()
        self.pages.addWidget(listing)
        self.pages.addWidget(self.about)

        self.busy = ui.label("", wrap=False)
        self.bar = QProgressBar()
        self.bar.setMaximumWidth(260)
        self.halt = ui.button("Stop", self.stop)
        self.strip = ui.Card(self.busy, 1, self.bar, self.halt, across=True, margins=(16, 8, 8, 8), gap=12)
        self.strip.hide()
        live = ui.label("You are running Valcon without installing it. Apps you add here are gone after you shut down.", "note")
        live.setVisible(LIVE.exists())
        right = ui.page(self.find, live, self.pages, self.strip, margins=(16, 16, 12, 12), gap=12)
        everything = ui.page(ui.page(self.places, margins=(8, 12, 8, 12)), ui.Line(upright=True), right, across=True, gap=0)
        everything.layout().setStretch(2, 1)
        self.setCentralWidget(everything)

        QShortcut(QKeySequence.StandardKey.Find, self, lambda: (self.find.setFocus(), self.find.selectAll()))
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.back)
        QShortcut(QKeySequence.StandardKey.Back, self, self.back)
        self.read_installed()
        self.places.setCurrentRow(0)
        self.find.setFocus()
        QTimer.singleShot(400, self.freshen)

    # What there is, and what is installed.

    def freshen(self):
        """Fetch Flathub's list if it is older than a day. Nothing runs while the store is closed."""
        listed = catalog.FLATPAK / "appstream/flathub/x86_64/.timestamp"
        try:
            old = Path(listed).stat().st_mtime < time.time() - DAY
        except OSError:
            old = True
        have = catalog.Catalog.info(catalog.CACHE / "catalog.db")
        if old or have.get("made_from") != catalog.stamp(catalog.sources()):
            self.start(Job(["/usr/bin/nice", *WORKER, "refresh"], "Getting the latest list of apps", then=self.freshened, quiet=True))
        self.look_for_updates()

    def look_for_updates(self):
        if not self.looked and any(s == "flathub" for s, _ in self.installed):
            self.looked = True
            self.start(Job([*WORKER, "updates"], "Looking for updates", then=self.found_updates, quiet=True))

    def count_updates(self):
        """Show the number of updates beside Installed, where it is seen from every page."""
        item = self.places.item(self.places.count() - 1)
        item.setText(f"{item.data(APP)} ({len(self.updates)})" if self.updates else item.data(APP))

    def freshened(self, job):
        if job.answer.get("error"):
            self.note.setText("Flathub's list could not be fetched, so some apps may be missing. Check the internet connection.")
            return
        self.catalog = catalog.Catalog(self.path)
        if self.pages.currentIndex() == 0:
            self.show_place()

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

    # The lists.

    def icon(self, path, name):
        if path not in self.icons:
            icon = QIcon(path) if path and os.path.exists(path) else QIcon()
            self.icons[path] = icon if not icon.isNull() else QIcon.fromTheme(name.lower(), QIcon.fromTheme("application-x-executable"))
        return self.icons[path]

    def fill(self, apps, extra=()):
        self.grid.clear()
        here = {a for a, in self.catalog.rows(f"SELECT DISTINCT app FROM offer WHERE source || ' ' || ref IN ({','.join('?' * len(self.installed))})",
                                              *(f"{s} {r}" for s, r in self.installed))} if self.installed else set()
        for a in apps:
            item = QListWidgetItem(self.icon(a["icon"], a["name"]), ui.plain(a["name"], 80))
            item.setData(APP, a["id"])
            item.setData(NOTE, ui.plain(a["summary"], 160))
            item.setData(BADGE, "Installed" if a["id"] in here else "")
            self.grid.addItem(item)
        for name, summary in extra:
            item = QListWidgetItem(self.icon("", name), name)
            item.setData(APP, name)
            item.setData(NOTE, ui.plain(summary, 160))
            item.setData(BADGE, "Installed" if ("debian", name) in self.installed else "")
            self.grid.addItem(item)
        self.grid.scrollToTop()

    def offer_more(self, text="", action=None):
        self.more.clicked.disconnect()
        self.more.setVisible(bool(text))
        self.more.setText(text)
        self.more.clicked.connect(lambda: action())

    def open_place(self):
        if self.find.text():
            self.find.clear()
            self.typing.stop()
        self.show_place()

    def show_place(self):
        """Fill the list for the search text, or for the chosen place."""
        self.pages.setCurrentIndex(0)
        if self.find.text().strip():
            return self.search()
        name = self.places.currentItem().data(APP)
        self.heading.setText(name)
        self.offer_more()
        self.note.setText("")
        if name == "Start here":
            self.note.setText(f"{self.catalog.count():,} apps from Debian and Flathub. These are good ones to begin with." if self.catalog.count() else "")
            self.fill(self.catalog.by_keys(self.picks["start"]))
        elif name == "Installed":
            mine = [self.catalog.by_ref(s, r) for s, r in self.installed]
            self.fill(sorted({a["id"]: a for a in mine if a}.values(), key=lambda a: a["name"].lower()))
            self.show_updates()
        else:
            self.fill(self.catalog.group(name))
        return None

    def search(self):
        self.typing.stop()
        text = self.find.text().strip()
        if not text:
            return self.show_place()
        self.pages.setCurrentIndex(0)
        found = self.catalog.search(text)
        other = catalog.instead_of(text, self.picks["instead"])
        self.heading.setText(f"Results for “{ui.plain(text, 40)}”")
        self.note.setText("" if found else "No app has this name. Debian also has thousands of tools for the terminal.")
        if other:
            use = self.catalog.by_keys(other["use"])
            found = [*use, *(a for a in found if a["id"] not in {u["id"] for u in use})]
            self.note.setText(f"{other['title']} isn't made for Linux. The closest apps come first. Bottles can run some Windows programs, but not all.")
        self.offer_more("Search every Debian package", lambda: self.search_debian(text))
        self.fill(found)
        return None

    def search_debian(self, text):
        p = QProcess(self)

        def done():
            if self.find.text().strip() != text:
                return
            lines = [l.split(" - ", 1) for l in bytes(p.readAllStandardOutput()).decode(errors="replace").splitlines() if " - " in l]
            word = text.lower()
            lines.sort(key=lambda l: (l[0] != word, not l[0].startswith(word), word not in l[0], l[0]))
            self.heading.setText(f"Debian packages for “{ui.plain(text, 40)}”")
            self.note.setText("Many of these are tools for the terminal or parts of other programs." if lines else "Debian has no package about this.")
            self.offer_more("Back to apps", self.search)
            self.fill([], lines[:300])
        p.finished.connect(done)
        p.start("/usr/bin/apt-cache", ["search", "--", *(re.escape(w) for w in text.split())])

    def first_result(self):
        self.search()
        if self.grid.count():
            self.open_item(self.grid.item(0))

    def back(self):
        if self.pages.currentIndex():
            self.pages.setCurrentIndex(0)
            self.shown = None
            self.grid.setFocus()
        elif self.find.text():
            self.find.clear()

    # Updates of Flathub apps. Debian's arrive with the system's own updates.

    def show_updates(self):
        if not any(s == "flathub" for s, _ in self.installed):
            self.note.setText("Debian's apps are updated together with the system.")
        elif self.updates is None:
            self.note.setText("Looking for updates")
            self.look_for_updates()
        elif self.updates:
            self.note.setText(f"{len(self.updates)} {'app has' if len(self.updates) == 1 else 'apps have'} an update. Debian's apps are updated together with the system.")
            self.offer_more("Update all", lambda: self.start(Job([*WORKER, "update"], "Updating apps", "update", self.updated)))
        else:
            self.note.setText("Everything from Flathub is up to date. Debian's apps are updated together with the system.")

    def found_updates(self, job):
        if job.answer.get("done"):
            # Runtimes that apps share count as one update of their own only when no app has one.
            every = job.answer["updates"]
            self.updates = [r for r in every if r.startswith("app/")] or every[:1]
        self.count_updates()
        if self.pages.currentIndex() == 0 and self.places.currentItem().data(APP) == "Installed" and not self.find.text():
            self.show_updates() if job.answer.get("done") else self.note.setText("Could not look for updates. Check the internet connection.")

    def updated(self, job):
        if job.answer.get("done"):
            self.updates = []
        self.count_updates()
        if self.pages.currentIndex() == 0:
            self.show_place()

    # The page of an app.

    def open_item(self, item):
        self.open_app(item.data(APP))

    def open_app(self, which):
        """Show an app by its number in the catalog, or a plain Debian package by its name."""
        if isinstance(which, int):
            app, offers = dict(self.catalog.app(which)), [dict(o) for o in self.catalog.offers(which)]
        else:
            item = next(i for n in range(self.grid.count()) if (i := self.grid.item(n)).data(APP) == which)
            app = {"id": which, "name": which, "summary": item.data(NOTE), "about": "", "icon": "", "launch": "", "kind": "package"}
            offers = [{"source": "debian", "ref": which, "maker": "", "license": "", "free": 1, "verified": None, "homepage": "", "version": ""}]
        self.shown = (app, offers)
        self.draw_app()
        self.about.verticalScrollBar().setValue(0)
        self.pages.setCurrentIndex(1)

    def chosen(self):
        app, offers = self.shown
        return next((o for o in offers if o["source"] == self.source.get(app["id"])), None) or self.has(offers) or offers[0]

    def draw_app(self):
        app, offers = self.shown
        o = self.chosen()
        here = self.has([o])
        picture = ui.label()
        picture.setPixmap(self.icon(app["icon"], app["name"]).pixmap(72, 72))
        picture.setFixedSize(80, 80)
        buttons = []
        mine = next((j for j in [self.job, *self.queue] if j and j.ref == o["ref"]), None)
        if mine:
            b = ui.button("Working" if mine is self.job else "Waiting", lambda: None)
            b.setEnabled(False)
            buttons.append(b)
        elif here:
            if o["source"] == "flathub" or app["launch"] and app["kind"] != "console-application":
                buttons.append(ui.button("Open", lambda: self.launch(app, o), main=True))
            buttons.append(ui.button("Remove", lambda: self.remove(app, o)))
        else:
            buttons.append(ui.button("Install", lambda: self.install(app, o), main=True))
        parts = [ui.box(ui.button("Back", self.back, "go-previous"), 1, across=True),
                 ui.box(picture, ui.box(1, ui.label(ui.plain(app["name"], 120), "title"), ui.label(ui.plain(app["summary"]), muted=True), 1, gap=4), *buttons,
                        across=True, gap=12)]
        parts[1].setStretch(1, 1)
        if len(offers) > 1:
            pick = QComboBox()
            for other in offers:
                pick.addItem(self.origin(other)[0], (other["source"], other["ref"]))
            pick.setCurrentIndex(offers.index(o))
            pick.setAccessibleName("Where to get this app")
            pick.activated.connect(lambda n: self.choose(app, offers[n]))
            parts.append(ui.box(ui.label("Get it from", wrap=False), pick, 1, across=True))
        name, words, warn = self.origin(o)
        parts.append(self.fact_card(name, words, warn))
        if o["free"] == 0:
            parts.append(self.fact_card("Not open source", "Nobody outside its maker can check what this app does. Its own terms of use apply."))
        if o["source"] == "flathub":
            parts.append(self.access_card(o))
        if app["about"]:
            text = ui.label(app["about"][:6000], select=True)
            text.setMaximumWidth(760)
            parts.append(text)
        details = [(k, v) for k, v in (("Made by", o["maker"]), ("Licence", o["license"]), ("Version", o["version"]),
                                       ("Package" if o["source"] == "debian" else "App ID", o["ref"] if o["source"] == "debian" else app_id(o["ref"]))) if v]
        for k, v in details:
            title = ui.label(k, muted=True, wrap=False)
            title.setFixedWidth(90)
            row = ui.box(title, ui.label(ui.plain(v, 200), select=True), across=True, gap=12)
            row.setStretch(1, 1)
            parts.append(row)
        if QUrl(o["homepage"]).scheme() in ("http", "https"):
            parts.append(ui.box(ui.button("Open its website", lambda: QDesktopServices.openUrl(QUrl(o["homepage"])), "internet-services", tip=o["homepage"]), 1, across=True))
        inside = ui.page(*parts, 1, margins=(4, 0, 12, 12), gap=12)
        inside.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        at = self.about.verticalScrollBar().value()
        self.about.setWidget(inside)
        inside.setAutoFillBackground(False)
        self.about.verticalScrollBar().setValue(at)

    @staticmethod
    def origin(o):
        """The name of a source, what it means for the user, and whether to warn."""
        if o["source"] == "debian":
            return "Debian", "Checked and packaged by Debian, and updated together with the system. Installing asks for your password.", False
        if o["verified"]:
            return "Flathub, verified", "Flathub has confirmed that this comes from the app's own maker. It is installed for you only.", False
        return ("Flathub, not verified", "Someone other than the app's maker may have packaged this, and Flathub has not confirmed who. "
                "Install it only if you trust it.", True)

    def fact_card(self, title, words, warn=False):
        icon = ui.label()
        icon.setPixmap(QIcon.fromTheme("dialog-warning" if warn else "dialog-information").pixmap(22, 22))
        icon.setFixedWidth(30)
        card = ui.Card(icon, ui.box(ui.label(title, "strong"), ui.label(words, muted=True), gap=2), across=True, margins=12)
        card.layout().setStretch(1, 1)
        return card

    def access_card(self, o):
        facts = self.facts.get(o["ref"])
        if facts is None:
            self.facts[o["ref"]] = {}
            job = Job([*WORKER, "about", o["ref"]], then=lambda j: self.got_facts(o["ref"], j), quiet=True)
            self.run_beside(job)
            return self.fact_card("What it can reach", "Looking this up")
        if not facts:
            return self.fact_card("What it can reach", "Looking this up")
        if facts.get("error"):
            return self.fact_card("What it can reach", "This could not be looked up. Check the internet connection.")
        lines = [words + "." for _, words in facts["permissions"]]
        lines.append(f"Download: {size(facts['download'])}, plus shared parts the first time. On disk: {size(facts['installed'])}.")
        if facts.get("old"):
            lines.append("No longer maintained: " + ui.plain(facts["old"], 200))
        return self.fact_card("What it can reach", "\n".join(lines), any(broad for broad, _ in facts["permissions"]) or bool(facts.get("old")))

    def got_facts(self, ref, job):
        self.facts[ref] = job.answer if job.answer.get("done") else {"error": True}
        if self.shown and self.chosen()["ref"] == ref:
            self.draw_app()
        if self.facts[ref].get("error"):
            del self.facts[ref]  # try again the next time

    def choose(self, app, offer):
        self.source[app["id"]] = offer["source"]
        QTimer.singleShot(0, self.draw_app)  # not while the box that called this is still in use

    # Doing things.

    def install(self, app, o):
        name = ui.plain(app["name"], 60)
        if o["source"] == "flathub" and not o["verified"] and not ui.ask(
                self, f"Install {name} from an unconfirmed source?", self.origin(o)[1], "Install"):
            return
        argv = [*ROOT, "install", o["ref"]] if o["source"] == "debian" else [*WORKER, "install", o["ref"]]
        self.start(Job(argv, f"Installing {name}", o["ref"], self.changed))

    def remove(self, app, o):
        name = ui.plain(app["name"], 60)
        if not ui.ask(self, f"Remove {name}?", "Your files and the app's settings stay.", "Remove", danger=True):
            return
        argv = [*ROOT, "remove", o["ref"]] if o["source"] == "debian" else [*WORKER, "remove", o["ref"]]
        self.start(Job(argv, f"Removing {name}", o["ref"], self.changed))

    def launch(self, app, o):
        if o["source"] == "flathub":
            QProcess.startDetached("/usr/bin/flatpak", ["run", app_id(o["ref"])])
        else:
            QProcess.startDetached("/usr/bin/kstart", ["--application", app["launch"].removesuffix(".desktop")])

    def changed(self, _job):
        self.read_installed()
        self.updates, self.looked = None, False
        self.look_for_updates()
        if self.pages.currentIndex():
            self.draw_app()
        else:
            self.show_place()

    def start(self, job):
        """Run a job after those that are waiting. Only one changes the system at a time."""
        self.queue.append(job)
        self.next()
        if self.shown and self.pages.currentIndex():
            self.draw_app()

    def next(self):
        if self.job is None and self.queue:
            self.job = self.queue.pop(0)
            self.busy.setText(self.job.title)
            self.bar.setRange(0, 0)
            # apt must not be cut off halfway, so only Flathub's jobs can be stopped.
            self.halt.setVisible(self.job.argv[0] != ROOT[0])
            self.halt.setEnabled(True)
            self.strip.show()
            self.run_beside(self.job)

    def run_beside(self, job):
        p = job.process = QProcess(self)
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
                if job is self.job:
                    self.bar.setRange(0, 100)
                    self.bar.setValue(job.percent)
                    more = f", up to {size(said['bytes'])} to download" if said.get("bytes", 0) > 1e6 else ""
                    self.busy.setText(job.title + more)
            else:
                job.answer = said

    def finish(self, job, code):
        self.hear(job)
        dismissed = job.argv[0] == ROOT[0] and code == 126
        if not job.answer:
            job.answer = {"stopped": True} if job.stopping or dismissed else {"error": "It stopped before it was finished."}
        if job is self.job:
            self.job = None
            self.strip.hide()
        if job.then:
            job.then(job)
        self.next()
        if job.answer.get("error") and not job.quiet:
            ui.tell(self, f"{job.title} didn't work", ui.plain(job.answer["error"], 500))

    def stop(self):
        if self.job:
            job, job.stopping = self.job, True
            self.halt.setEnabled(False)
            job.process.terminate()
            QTimer.singleShot(5000, lambda: job is self.job and job.process.kill())

    def closeEvent(self, event):
        changing = [j for j in [self.job, *self.queue] if j and not j.quiet]
        if changing and not ui.ask(self, "Close the store before it is finished?", "Apps from Flathub that are not finished are not installed. "
                                   "A Debian app that has started is still completed.", "Close", danger=True):
            event.ignore()
            return
        self.queue.clear()
        for p in self.findChildren(QProcess):
            p.blockSignals(True)
            if p.program() != ROOT[0]:
                p.terminate()
                p.waitForFinished(1000)
        event.accept()

    def restyle(self):
        self.icons.clear()
        if self.shown and self.pages.currentIndex():
            self.draw_app()
