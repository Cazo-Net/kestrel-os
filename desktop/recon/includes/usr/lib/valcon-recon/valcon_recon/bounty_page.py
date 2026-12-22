"""The pages that start a bug bounty: choose a program, look at what may be tested, open the workspace."""
import datetime

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from valcon_ai.scope import ScopeError
from valcon_ai.text import clean, line

from . import bounty, platforms
from .look import card, label
from .space import Busy

SHOWN = 200     # rows of one list


def button(text, action, name=""):
    b = QPushButton(text, objectName=name)
    b.setAutoDefault(False)
    b.clicked.connect(lambda: action())
    return b


def rows(title, texts, about=""):
    """A card with a title and one line for each text."""
    more = [label(f"and {len(texts) - SHOWN} more", "small")] if len(texts) > SHOWN else []
    return card(label(title, "strong"), *([label(about, "small")] if about else []), *[label(t, selectable=True) for t in texts[:SHOWN]], *more)


def rule_cards(p):
    """What a tester must know about a program beside its targets. p is what bounty.load returns."""
    found = []
    if p["alerts"]:
        found.append(card(*[label(t, "strong") for t in p["alerts"]]))
    if first := bounty.important("\n".join([p["rules"], *(n for _, n in p["notes"])])):
        found.append(rows("Read these rules first", first, "Lines that Valcon found in the program's text. It can miss some, so read the whole text too."))
    if p["unchecked"]:
        found.append(rows("Also out of scope", p["unchecked"], "The program says this in words, so Valcon can't check it. You have to."))
    return found


def read_on(p):
    """When the scope was read, and whether that is long ago."""
    try:
        days = (datetime.date.today() - datetime.date.fromisoformat(p["read"])).days
    except ValueError:
        return "It is not known when this scope was read. Compare it with the program's page."
    when = "today" if days == 0 else "yesterday" if days == 1 else f"{days} days ago"
    return f"Scope read {when}. " + ("Programs change their scope, so read it again before you test." if days > 6 else "Compare it with the program's page before you test.")


class Asker(QThread):
    """Asks a platform, so that the window stays responsive."""
    answered = Signal(object, object)

    def __init__(self, ask):
        super().__init__()
        self.ask = ask

    def run(self):
        try:
            self.answered.emit(self.ask(), None)
        except (platforms.PlatformError, ScopeError) as e:
            self.answered.emit(None, clean(str(e)))


class Start(QStackedWidget):
    opened = Signal(object, bool)       # the folder, and whether to open the sealed workspace instead of Recon
    left = Signal()

    def __init__(self, home):
        super().__init__()
        self.home, self.asker, self.found = home, None, []
        self.program = self.plan = None
        self.addWidget(self.make_choose())
        self.check, self.inside = self.make_page()
        self.addWidget(self.check)

    @staticmethod
    def make_page():
        page = QScrollArea(objectName="side")
        page.setWidgetResizable(True)
        page.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget(objectName="inside")
        across = QHBoxLayout(inside)
        across.setContentsMargins(24, 24, 24, 24)
        middle = QVBoxLayout()
        middle.setSpacing(12)
        middle.setAlignment(Qt.AlignmentFlag.AlignTop)
        across.addStretch(1)
        across.addLayout(middle, 6)
        across.addStretch(1)
        page.setWidget(inside)
        return page, middle

    @staticmethod
    def at_left(b):
        """A button at its own width, for a card, where it would fill the row."""
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(b)
        row.addStretch(1)
        return w

    # Choose a program

    def make_choose(self):
        page, middle = self.make_page()
        middle.addWidget(button("‹ Back", self.left.emit), 0, Qt.AlignmentFlag.AlignLeft)
        middle.addWidget(label("Start a bug bounty", "big"))
        middle.addWidget(label("Choose a program. Valcon reads what may be tested and what may not, and refuses everything else. No scan starts by itself.", "muted"))
        self.error = label("", "strong")
        self.error.hide()
        middle.addWidget(self.error)

        self.platform = QComboBox()
        for p in platforms.ALL:
            self.platform.addItem(p.title, p)
        self.platform.setAccessibleName("Platform")
        self.platform.currentIndexChanged.connect(self.choose_platform)
        self.key_box, self.list_box = QWidget(), QWidget()
        self.key_form = QFormLayout(self.key_box)
        self.key_form.setContentsMargins(0, 0, 0, 0)
        column = QVBoxLayout(self.list_box)
        column.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search your programs")
        self.search.textChanged.connect(self.show_programs)
        self.programs = QListWidget()
        self.programs.setMinimumHeight(220)
        self.programs.setSpacing(3)
        self.programs.itemActivated.connect(self.pick)
        self.programs.itemClicked.connect(self.pick)
        self.state = label("", "small")
        for w in (self.search, self.programs, self.state):
            column.addWidget(w)
        column.addWidget(button("Forget the key", self.forget), 0, Qt.AlignmentFlag.AlignLeft)
        middle.addWidget(card(label("Pick one of your programs", "heading"), self.platform, self.key_box, self.list_box))

        self.source = QLineEdit()
        self.source.setPlaceholderText("https://hackerone.com/example, or the program's name")
        self.pasted, self.pasted_out = QPlainTextEdit(), QPlainTextEdit()
        for box, hint in ((self.pasted, "In scope, one on each line:\nexample.com\n*.example.com"), (self.pasted_out, "Out of scope, one on each line:\nblog.example.com")):
            box.setPlaceholderText(hint)
            box.setAccessibleName(hint.split(",")[0])
            box.setFixedHeight(110)
            box.setTabChangesFocus(True)
        middle.addWidget(card(label("Or without a key", "heading"),
                              label("On HackerOne, open the program's scope page and download its CSV file. For other platforms, copy the targets.", "muted"),
                              label("The program's page or name", "small"), self.source,
                              self.at_left(button("Open the CSV file...", self.open_file)),
                              label("Or paste the targets", "small"), self.pasted, self.pasted_out,
                              self.at_left(button("Read the targets", self.read_pasted))))
        return page

    def say(self, text):
        self.error.setText(text)
        self.error.setVisible(bool(text))
        if text:
            self.widget(0).verticalScrollBar().setValue(0)

    def choose_platform(self, *_):
        """Show the programs of the chosen platform, or ask for its key."""
        self.say("")
        self.asker = None       # an answer that is still on its way is for another platform
        p = self.platform.currentData()
        while self.key_form.rowCount():
            self.key_form.removeRow(0)
        self.found = []
        self.show_programs()
        try:
            known = p.saved() is not None
        except platforms.PlatformError as e:
            known = False
            self.say(clean(str(e)))
        self.key_box.setVisible(not known)
        self.list_box.setVisible(known)
        if known:
            self.ask(p.programs, self.on_programs, f"Asking {p.title} for your programs...")
            return
        self.key_form.addRow(label(f"With an API key, Valcon lists your {p.title} programs. It only reads programs and scopes. The key stays on this "
                                   f"computer, in a file that only your account can read, and is sent only to {p.title}.", "muted"))
        fields = []
        for name, secret in p.fields:
            f = QLineEdit()
            if secret:
                f.setEchoMode(QLineEdit.EchoMode.Password)
            fields.append(f)
            self.key_form.addRow(name, f)

        def save():
            try:
                p.save(*(f.text() for f in fields))
            except (platforms.PlatformError, OSError) as e:
                self.say(clean(str(e)))
                return
            self.choose_platform()
        buttons = QHBoxLayout()
        buttons.addWidget(button("Show my programs", save, "go"))
        buttons.addWidget(button("Get a key", lambda: QDesktopServices.openUrl(QUrl(p.keys))))
        buttons.addStretch(1)
        self.key_form.addRow(buttons)

    def forget(self):
        self.platform.currentData().forget()
        self.choose_platform()

    def ask(self, what, then, note):
        self.state.setText(note)
        asker = Asker(what)

        def answered(found, problem):
            if self.asker is not asker:     # another platform or program was chosen meanwhile
                return
            self.asker = None
            self.setEnabled(True)
            self.state.setText("")
            self.say(problem or "")
            if problem is None:
                then(found)
        asker.answered.connect(answered)
        asker.finished.connect(lambda: self.running.discard(asker))
        self.asker = asker
        self.running.add(asker)
        asker.start()

    running = set()     # threads must live until they end

    def on_programs(self, found):
        self.found = sorted(found, key=lambda p: p[1].lower())
        self.show_programs()

    def show_programs(self, *_):
        words = self.search.text().lower().split()
        found = [p for p in self.found if all(w in f"{p[0]} {p[1]}".lower() for w in words)]
        self.programs.clear()
        for number, name, note in found[:SHOWN]:
            item = QListWidgetItem(f"{name}   ·   {note}" if note else name)
            item.setData(Qt.ItemDataRole.UserRole, number)
            self.programs.addItem(item)
        if self.found:
            self.state.setText(f"{len(found)} programs" + (f", the first {SHOWN} are shown. Search to find the others." if len(found) > SHOWN else ""))

    def pick(self, item):
        if self.asker:
            return
        p, number = self.platform.currentData(), item.data(Qt.ItemDataRole.UserRole)
        self.ask(lambda: p.program(number), self.review, "Reading the program's scope and rules...")

    def described(self, entries):
        """A program from a file or pasted text, with the page or name that the hunter typed."""
        text = line(self.source.text(), 300)
        if not text:
            raise ScopeError("Enter the program's page or name first. It is your written permission to test.")
        link = text if text.startswith("https://") else ""
        site = link.split("/")[2].removeprefix("www.") if link else ""
        platform = {"hackerone.com": "HackerOne", "bugcrowd.com": "Bugcrowd"}.get(site, "")
        name = line(link.split("?")[0].rstrip("/").rpartition("/")[2] if link else text, 80)
        return bounty.Program(platform, name, link, entries)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a program's scope", "", "Scope files (*.csv *.json);;All files (*)")
        if path:
            self.take(lambda: bounty.read_file(path))

    def read_pasted(self):
        self.take(lambda: bounty.read_text(self.pasted.toPlainText(), self.pasted_out.toPlainText()))

    def take(self, how):
        try:
            self.review(self.described(how()))
        except (ScopeError, OSError) as e:
            self.say(clean(str(e)))

    # Look at it

    def review(self, program):
        try:
            plan = bounty.sort_out(program.entries)
        except ScopeError as e:
            self.say(clean(str(e)))
            return
        self.say("")
        self.program, self.plan = program, plan
        self.empty(self.inside)
        add = self.inside.addWidget
        add(button("‹ Back", lambda: self.setCurrentIndex(0)), 0, Qt.AlignmentFlag.AlignLeft)
        add(label(line(program.name, 80), "big"))
        add(label("This is what Valcon read. Compare it with the program's page before you go on.", "muted"))
        if program.link:
            add(button("Open the program's page", lambda: QDesktopServices.openUrl(QUrl(program.link))), 0, Qt.AlignmentFlag.AlignLeft)
        for part in rule_cards({"alerts": program.alerts, "rules": program.rules, "unchecked": plan.unchecked,
                                "notes": [(t, n) for t, n in plan.targets.items() if n]}):
            add(part)
        self.boxes = {}
        parts = [label(f"May be tested: {len(plan.targets)}", "strong")]
        for t, note in plan.targets.items():
            parts.append(self.box(t, True))
            if note:
                parts.append(label(line(note, 400), "small", True))
        if any(t.startswith("*.") and t[2:] not in plan.targets for t in plan.targets):
            parts.append(label("*.example.com covers the names below example.com, but not example.com itself.", "small"))
        if not plan.targets:
            parts.append(label("Nothing in this scope is plainly a host that may be tested.", "muted"))
        add(card(*parts))
        if plan.offers:
            parts = [label("Decide these yourself", "strong")]
            for o in plan.offers:
                parts += [self.box(o.entry, False), label(o.why, "small")]
            add(card(*parts))
        if plan.exclude:
            add(rows(f"Never tested: {len(plan.exclude)}", plan.exclude, "A name here also covers every name below it."))
        if plan.unclear:
            add(rows(f"Left out, because it is not clear: {len(plan.unclear)}", [f"{t}: {why}" for t, why in plan.unclear],
                     "To test one of these, read the program's page and add it to scope.toml in the workspace yourself."))
        if plan.others:
            add(rows(f"Not hosts, so Recon doesn't test them: {len(plan.others)}", [t + ("" if inside else " (out of scope)") for t, inside, _ in plan.others]))
        if program.rules:
            whole = QPlainTextEdit(clean(program.rules))
            whole.setReadOnly(True)
            whole.setFixedHeight(240)
            whole.setTabChangesFocus(True)
            whole.setAccessibleName("The program's rules")
            add(card(label("The program's rules", "strong"), whole))
        self.header, self.rate = QLineEdit(), QSpinBox()
        self.header.setPlaceholderText("Optional, such as X-Bug-Bounty: your-name")
        self.rate.setRange(1, 1000)
        self.rate.setValue(bounty.allowed_rate(program.rules))
        self.rate.setSuffix(" a second")
        form = QFormLayout()
        form.addRow(label("Header that the program asks for"), self.header)
        form.addRow(label("Most requests that it allows"), self.rate)
        self.inside.addLayout(form)
        self.wrong = label("", "strong")
        self.wrong.hide()
        add(self.wrong)
        self.go, self.seal = button("Create and open in Recon", lambda: self.create(False), "go"), button("Create and open sealed workspace", lambda: self.create(True))
        end = QHBoxLayout()
        end.addWidget(self.go)
        end.addWidget(self.seal)
        end.addStretch(1)
        self.inside.addLayout(end)
        self.count()
        self.check.verticalScrollBar().setValue(0)
        self.setCurrentIndex(1)

    def empty(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if w := item.widget():
                w.hide()
                w.deleteLater()
            elif item.layout():
                self.empty(item.layout())

    def box(self, entry, on):
        b = self.boxes[entry] = QCheckBox(entry)
        b.setChecked(on)
        b.toggled.connect(self.count)
        return b

    def count(self, *_):
        ready = any(b.isChecked() for b in self.boxes.values())
        for b in (self.go, self.seal):
            b.setEnabled(ready)

    def create(self, sealed):
        try:
            folder = bounty.begin(self.home, self.program, self.plan, [t for t, b in self.boxes.items() if b.isChecked()],
                                  self.header.text(), self.rate.value())
        except (ScopeError, OSError, Busy) as e:
            self.wrong.setText(clean(str(e)))
            self.wrong.show()
            return
        self.setCurrentIndex(0)
        self.opened.emit(folder, sealed)

    def wait(self):
        """Before the window closes: no thread may outlive it."""
        self.asker = None
        for t in list(self.running):
            t.wait()
