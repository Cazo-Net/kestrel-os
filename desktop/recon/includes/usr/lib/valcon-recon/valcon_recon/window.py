"""The recon window: start page, live map, tables, and the panel that asks before active steps."""
import shutil
import subprocess
import sys
import threading

from PySide6.QtCore import QEvent, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QSpinBox,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from valcon_ai.cli import HOME, create
from valcon_ai.scope import Scope, ScopeError
from valcon_ai.text import clean, line

from . import bounty_page, explain, report, settings
from .look import SEVERITY, Colours, card, label
from .map import STATES, Map
from .recon import AGAIN, CAZO, FIRST, SECOND, STAGES, Recon, sort_name
from .space import FIELDS, Busy, Space

HOURS = 8   # the longest that one tool may run
LOGO = "/usr/share/icons/hicolor/scalable/apps/valcon-recon.svg"


class Runner(QThread):
    """Runs one approved command, so that the window stays responsive."""
    ended = Signal(object)

    def __init__(self, space, number, argv, targets):
        super().__init__()
        self.space, self.job = space, (number, argv, targets, HOURS * 3600)

    def run(self):
        try:
            self.ended.emit(self.space.run(*self.job))
        except OSError as e:
            self.ended.emit({"result": clean(str(e))})


def button(text, action, name=""):
    b = QPushButton(text, objectName=name)
    b.setAutoDefault(False)
    b.clicked.connect(lambda: action())
    return b


def empty(layout):
    while layout.count():
        item = layout.takeAt(0)
        if w := item.widget():
            w.hide()
            w.deleteLater()
        elif item.layout():
            empty(item.layout())


class Window(QMainWindow):
    def __init__(self, folder=None, explainer=None, bounty=False):
        super().__init__()
        self.setWindowTitle("Valcon Recon")
        self.setWindowIcon(QIcon.fromTheme("valcon-recon", QIcon(LOGO)))
        self.resize(1320, 820)
        self.space = self.recon = self.runner = self.source = None
        self.queue, self.stage, self.stopped, self.picked, self.words = [], None, False, ("", None), {}
        self.explainer = explainer or explain.Explainer()
        self.explainer.more.connect(self.on_words)
        self.explainer.ended.connect(self.on_words_end)
        self.reader = QTimer(self, interval=250)
        self.reader.timeout.connect(self.read)
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.pages.addWidget(self.make_start())
        self.pages.addWidget(self.make_main())
        self.bounty = bounty_page.Start(HOME)
        self.bounty.left.connect(self.go_back)
        self.bounty.opened.connect(self.begin_bounty)
        self.pages.addWidget(self.bounty)
        self.restyle()
        if folder:
            self.open(folder)
        else:
            self.fill_start()
        if bounty:
            self.start_bounty()

    # Start page

    def make_start(self):
        page = QWidget()
        across = QHBoxLayout(page)
        middle = QVBoxLayout()
        middle.setSpacing(12)
        across.addStretch(1)
        across.addLayout(middle, 3)
        across.addStretch(1)
        middle.addStretch(1)
        middle.addWidget(label("Valcon Recon", "big"))
        middle.addWidget(label("Choose a client. Each one has its own workspace: scans for one client cannot see another client's data.", "muted"))
        self.clients = QVBoxLayout()
        self.clients.setSpacing(6)
        middle.addLayout(self.clients)
        self.new_button = button("New client", lambda: self.form.setVisible(not self.form.isVisible()))
        row = QHBoxLayout()
        row.addWidget(self.new_button)
        row.addWidget(button("Start a bug bounty", self.start_bounty))
        row.addStretch(1)
        middle.addLayout(row)
        self.form = QFrame(objectName="card")
        form = QFormLayout(self.form)
        form.setContentsMargins(18, 16, 18, 16)
        form.setSpacing(9)
        form.addRow(label("Enter only what the client has approved in writing. Valcon refuses everything else.", "muted"))
        self.fields = [QLineEdit() for _ in FIELDS]
        for f, (name, hint) in zip(self.fields, FIELDS):
            f.setPlaceholderText(hint)
            form.addRow(name, f)
        self.form_error = label("", "strong")
        self.form_error.hide()
        form.addRow(self.form_error)
        form.addRow(button("Create workspace", self.create, "go"))
        self.form.hide()
        middle.addWidget(self.form)
        middle.addStretch(2)
        area = QScrollArea()   # a snapped window can be too low for the form
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        area.setWidget(page)
        return area

    def fill_start(self):
        empty(self.clients)
        found = sorted(HOME.glob("*/scope.toml"), key=lambda p: p.stat().st_mtime, reverse=True) if HOME.is_dir() else []
        for path in found[:12]:
            try:
                s = Scope.load(path)
                text = f"{s.client}   ·   {', '.join(s.targets[:3])}{' ...' if len(s.targets) > 3 else ''}"
            except (ScopeError, OSError):
                text = f"{path.parent.name}   ·   its scope file cannot be read"
            self.clients.addWidget(button(line(text, 110).replace("&", "&&"), lambda f=path.parent: self.open(f), "client"))
        if not found:
            self.form.show()
            self.new_button.hide()

    def create(self):
        try:
            self.open(create(*(f.text() for f in self.fields)).folder)
        except (ScopeError, OSError) as e:
            self.form_error.setText(clean(str(e)))
            self.form_error.show()

    def start_bounty(self):
        self.bounty.setCurrentIndex(0)
        self.bounty.choose_platform()       # with a saved key, this asks the platform for the programs
        self.pages.setCurrentWidget(self.bounty)

    def begin_bounty(self, folder, sealed):
        if not sealed:
            self.open(folder)
            return
        self.fill_start()
        self.pages.setCurrentIndex(0)
        try:
            subprocess.Popen(["valcon-client", str(folder)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError as e:
            self.tell("The sealed workspace did not open", clean(str(e)))

    def open(self, folder):
        space = None
        try:
            space = Space(folder)
            recon = Recon(space)
        except (ScopeError, OSError, Busy) as e:
            if space:
                space.close()
            self.tell("This client cannot be opened", clean(str(e)))
            if self.recon is None:
                self.fill_start()
            return
        self.leave()
        self.space, self.recon, self.words = space, recon, {}
        self.client.setText(line(space.scope.client, 60))
        self.setWindowTitle(f"{line(space.scope.client, 60)} - Valcon Recon")
        self.approved.setText("Approved: " + line(", ".join(space.scope.targets), 120))
        self.approved.setToolTip("\n".join(space.scope.targets + [f"Not {e}" for e in space.scope.exclude]))
        self.map.show_recon(self.recon)
        self.pages.setCurrentIndex(1)
        self.pick("")
        self.refresh()
        self.go.setFocus()

    def leave(self):
        if self.space:
            self.space.close()
            self.space = None

    # Main page

    def make_main(self):
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        bar = QFrame(objectName="bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(18, 10, 18, 10)
        row.setSpacing(12)
        self.back = button("‹", self.go_back)
        self.back.setAccessibleName("Back to the clients")
        self.back.setToolTip("Back to the clients")
        names = QVBoxLayout()
        names.setSpacing(1)
        self.client, self.approved = label("", "heading"), label("", "small")
        for w in (self.client, self.approved):
            w.setWordWrap(False)
            names.addWidget(w)
        row.addWidget(self.back)
        row.addLayout(names, 1)
        self.views = QButtonGroup(self)
        for i, name in enumerate(("Map", "Hosts", "Issues")):
            b = QPushButton(name)
            b.setCheckable(True)
            b.setChecked(i == 0)
            self.views.addButton(b, i)
            row.addWidget(b)
        row.addSpacing(10)
        self.report_button = button("Report", self.report)
        row.addWidget(self.report_button)
        self.go = QPushButton("Start scan", objectName="go")
        self.go.clicked.connect(self.start_or_stop)
        row.addWidget(self.go)
        column.addWidget(bar)

        strip = QHBoxLayout()
        strip.setContentsMargins(18, 12, 18, 12)
        strip.setSpacing(8)
        self.stages = {}
        for s in STAGES:
            box = QFrame(objectName="stage")
            inner = QVBoxLayout(box)
            inner.setContentsMargins(13, 8, 13, 9)
            inner.setSpacing(1)
            number, note, progress = label("0", "big"), label("", "small"), QProgressBar()
            progress.setTextVisible(False)
            note.setWordWrap(False)
            top = QHBoxLayout()
            top.addWidget(label(s.title, "strong"))
            top.addWidget(number, 0, Qt.AlignmentFlag.AlignRight)
            inner.addLayout(top)
            inner.addWidget(note)
            inner.addWidget(progress)
            box.setToolTip(f"{s.tool}: {s.does}")
            strip.addWidget(box, 1)
            self.stages[s.key] = box, number, note, progress
        column.addLayout(strip)

        body = QHBoxLayout()
        body.setSpacing(0)
        self.map = Map()
        self.map.picked.connect(self.pick)
        self.hosts = self.table(("Host", "State", "Address", "Open ports", "Web", "Reported"))
        self.hosts.itemSelectionChanged.connect(lambda: self.from_table(self.hosts))
        self.issues = self.table(("Severity", "Reported issue", "Where", "In the report"))
        self.issues.itemSelectionChanged.connect(lambda: self.from_table(self.issues))
        self.view = QStackedWidget()
        for w in (self.map, self.hosts, self.issues):
            self.view.addWidget(w)
        self.views.idClicked.connect(self.view.setCurrentIndex)
        body.addWidget(self.view, 1)
        self.side = QScrollArea(objectName="side")
        self.side.setWidgetResizable(True)
        self.side.setFixedWidth(384)
        self.side.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget(objectName="inside")
        self.panel = QVBoxLayout(inside)
        self.panel.setContentsMargins(18, 16, 18, 16)
        self.panel.setSpacing(10)
        self.panel.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.side.setWidget(inside)
        body.addWidget(self.side)
        column.addLayout(body, 1)
        return page

    def table(self, names):
        t = QTableWidget(0, len(names))
        t.setHorizontalHeaderLabels(names)
        t.verticalHeader().hide()
        t.setShowGrid(False)
        t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        t.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        t.setTabKeyNavigation(False)
        t.horizontalHeader().setStretchLastSection(True)
        t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        t.verticalHeader().setDefaultSectionSize(34)
        return t

    def restyle(self):
        self.setStyleSheet(Colours().sheet())
        if self.recon:
            self.refresh()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            QTimer.singleShot(0, self.restyle)
        super().changeEvent(event)

    def go_back(self):
        if self.runner:
            self.tell("A scan is running", "Stop the scan before you leave this client.")
            return
        self.leave()
        self.recon = self.map.recon = None
        self.setWindowTitle("Valcon Recon")
        self.fill_start()
        self.pages.setCurrentIndex(0)

    # Scanning

    def start_or_stop(self):
        if self.runner:
            self.stopped = True
            self.go.setEnabled(False)
            threading.Thread(target=self.space.stop, daemon=True).start()
            return
        try:
            self.recon.begin()
        except (ScopeError, OSError) as e:
            self.problem(e)
            return
        self.words = {}
        self.map.show_recon(self.recon)
        self.space.log("approved", scan="lookup", targets=self.space.scope.targets)
        self.pick("")
        self.follow(FIRST)

    def tell(self, title, text):
        box = QMessageBox(QMessageBox.Icon.Warning, title, "", parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        box.exec()

    def problem(self, e):
        self.tell("Nothing was started", clean(str(e)))

    def follow(self, stages):
        self.queue, self.stopped = list(stages), False
        self.advance()

    def advance(self):
        """Start the next stage, or finish."""
        while self.queue and not self.stopped:
            stage = self.stage = self.queue.pop(0)
            try:
                self.space.reload_scope()  # it may have been edited, or have ended, since the last stage
                argv, targets = self.recon.command(stage)
            except (ScopeError, OSError) as e:
                self.recon.finish(stage, line(e))
                self.queue = []
                self.problem(e)
                break
            if not targets:
                self.recon.finish(stage, "nothing to do")
                continue
            if not shutil.which(argv[0], path="/usr/local/bin:/usr/bin:/bin"):
                self.recon.finish(stage, f"{stage.tool} is not installed")
                self.need(stage)
                continue
            self.launch(stage, argv, targets)
            return
        self.stage = None
        self.refresh()
        if not self.stopped and self.recon.done.get("dns") and "ports" not in self.recon.done:
            self.review()

    def need(self, stage):
        """Nothing is tested unless the approved names were looked up again."""
        if stage is AGAIN and self.recon.done["again"] != "done" and not self.stopped:
            self.queue = []
            self.problem(f"The approved names could not be looked up again: {self.recon.done['again']}")

    def launch(self, stage, argv, targets):
        self.stage = stage
        number = self.recon.numbers[stage.key] = self.space.next_run()
        self.space.log("started", run=number, command=argv, targets=targets)
        self.source, self.rest, self.offset = self.space.runs_dir / f"{number:03d}-{argv[0]}.txt", b"", 0
        self.runner = Runner(self.space, number, argv, targets)
        self.runner.ended.connect(self.on_ended)
        self.runner.start()
        self.reader.start()
        self.refresh()

    def read(self, last=False):
        """Take in what the running tool has printed since the last look."""
        try:
            with open(self.source, "rb") as f:
                f.seek(self.offset)
                new = f.read()
        except FileNotFoundError:
            return
        self.offset += len(new)
        if self.stage is CAZO:
            return  # its result comes as a whole, at the end
        *lines, self.rest = (self.rest + new).split(b"\n")
        if last and self.rest:
            lines.append(self.rest)
        changed = [n for text in lines for n in self.recon.feed(self.stage, text.decode(errors="replace"))]
        if changed or self.recon.percent is not None:
            self.refresh(bool(changed))

    def on_ended(self, record):
        self.reader.stop()
        self.runner.wait()
        self.read(last=True)
        result = "stopped" if self.stopped else "done" if record["result"] == "exit 0" else record["result"]
        if result not in ("done", "stopped"):
            result = self.reason() or result
        self.runner = None
        self.space.log("finished", stage=self.stage.key, result=result)
        self.recon.finish(self.stage, result)
        self.go.setEnabled(True)
        if self.stage is CAZO:
            if result == "done":
                try:
                    self.recon.take_cazo(self.recon.numbers["cazo"])
                except (ValueError, KeyError, TypeError) as e:
                    self.recon.finish(CAZO, f"the answer could not be read: {line(e, 100)}")
            self.stage = None
            self.refresh()
            self.pick("")
            return
        self.need(self.stage)
        self.advance()

    def reason(self):
        """The last thing a failed tool said that is not a result."""
        try:
            said = [t for t in clean(self.source.read_text(errors="replace")).splitlines() if t.strip() and not t.startswith("{")]
        except OSError:
            return ""
        return line(said[-1], 160) if said else ""

    def ask_cazo(self):
        """Offer a scan by CAZO's servers. It is asked for each time, because it sends the domain's name away."""
        self.clear_panel()
        self.picked = ("cazo", None)
        saved, domains = settings.load(), self.recon.cazo_domains()
        self.panel.addWidget(label("Scan with CAZO EASM", "heading"))
        if not domains:
            self.panel.addWidget(label("CAZO's servers scan a whole domain, so the client must have approved the domain and all its "
                                       "subdomains, with none excluded. That is not so for this client, or it is a bug bounty program.", "muted"))
            return
        self.panel.addWidget(label("CAZO's servers scan the domain from outside, and the issues they report are added to this map.", "muted"))
        self.panel.addWidget(card(label("This sends to CAZO", "strong"), label("The domain's name, and nothing else. No finding, host or client "
                                  "name from this workspace is sent. CAZO keeps the scan in your account, and it may use scan credits.")))
        domain, server = QComboBox(), QLineEdit(saved["server"])
        domain.addItems(domains)
        server.setPlaceholderText("https://.../api/v1")
        form = QFormLayout()
        form.addRow("Domain", domain)
        form.addRow("Server", server)
        self.panel.addLayout(form)

        def start():
            try:
                argv, targets = self.recon.cazo_command(domain.currentText(), server.text().strip())
            except ScopeError as e:
                self.problem(e)
                return
            if self.runner or not server.text().strip():
                return
            if not shutil.which("valcon", path="/usr/local/bin:/usr/bin:/bin"):
                self.problem("The valcon command is not installed.")
                return
            settings.save(saved | {"server": server.text().strip()})
            self.space.log("approved", scan="CAZO EASM", targets=targets, server=server.text().strip())
            self.stopped, self.picked = False, ("host", "")
            self.launch(CAZO, argv, targets)
        yes = button("Send the name and scan", start, "go")
        yes.setEnabled(False)
        QTimer.singleShot(700, lambda: self.picked[0] == "cazo" and yes.setEnabled(True))
        self.panel.addWidget(yes)
        self.panel.addWidget(label("You need an API key. Save it once in a terminal with: valcon login", "small"))

    # The report

    def report(self):
        """One click makes the PDF and opens it. The panel then offers changes."""
        if not self.space.findings() and self.recon.issues:
            self.show_report()      # nobody has confirmed anything yet, so ask first
        else:
            self.write_report()

    def summary(self):
        """The tester's own summary, or one made from the records."""
        path = self.space.folder / "summary.txt"
        own = path.read_text() if path.exists() else ""
        return own if own.strip() else report.draft(self.space, self.recon)

    def write_report(self):
        try:
            path = report.make(self.space, self.recon, self.summary(), settings.load())
        except (OSError, ValueError) as e:
            self.show_report()
            self.tell("The report was not written", clean(str(e)))
            return
        self.show_report(path)
        self.open_file(path)

    def open_file(self, path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def show_report(self, path=None):
        self.clear_panel()
        self.picked = ("report", None)
        brand, found = settings.load(), self.space.findings()
        self.panel.addWidget(label("Report", "heading"))
        if path:
            self.panel.addWidget(card(label(f"{path.name} is ready", "strong"),
                                      label(f"It is in {path.parent}. Read it before you send it.", "small")))
            self.panel.addWidget(button("Open it", lambda: self.open_file(path)))
        elif not found and self.recon.issues:
            self.panel.addWidget(label("You have not confirmed any issue yet, so the report would have no findings. "
                                       "Open an issue, check it, and add it to the report.", "muted"))
            self.panel.addWidget(button("Show the issues", lambda: self.pick("")))
        self.panel.addWidget(label(f"{len(found)} confirmed finding{'' if len(found) == 1 else 's'}. Only issues that you confirmed are included.", "muted"))
        self.panel.addWidget(label("Summary for the client", "small"))
        summary = QPlainTextEdit()
        summary.setPlaceholderText("What you tested, what matters most, and what the client should do first.")
        summary.setFixedHeight(140)
        summary.setTabChangesFocus(True)
        saved = self.space.folder / "summary.txt"
        summary.setPlainText(self.summary())
        self.panel.addWidget(summary)
        form, fields = QFormLayout(), {}
        for key, name, hint in (("company", "Company", "Your company"), ("tester", "Tester", "Your name"),
                                ("contact", "Contact", "Email or phone"), ("colour", "Colour", "#C46618"), ("logo", "Logo", "PNG, JPEG or SVG file")):
            fields[key] = QLineEdit(brand[key])
            fields[key].setPlaceholderText(hint)
            form.addRow(name, fields[key])
        self.panel.addWidget(label("Your branding, used for every client", "small"))
        self.panel.addLayout(form)

        def choose():
            path, _ = QFileDialog.getOpenFileName(self, "Choose a logo", "", "Images (*.png *.jpg *.jpeg *.svg *.webp)")
            if path:
                fields["logo"].setText(path)
        self.panel.addWidget(button("Choose a logo", choose))

        def write():
            words = summary.toPlainText()
            try:
                # Text that nobody changed is not kept, so that it follows the findings.
                saved.write_text("" if words.strip() == report.draft(self.space, self.recon).strip() else words)
                settings.save(brand | {k: f.text().strip() for k, f in fields.items()})
            except OSError as e:
                self.tell("The report was not written", clean(str(e)))
                return
            self.write_report()
        self.panel.addWidget(button("Create it again" if path else "Create PDF", write, "go"))

    def confirm(self, i):
        """The tester has checked an issue: take their words for the report."""
        self.clear_panel()
        self.picked = ("confirm", i["id"])
        self.panel.addWidget(label("Add to the report", "heading"))
        self.panel.addWidget(label("The client reads this. The text comes from the check's author, so put it in your own words.", "muted"))
        title, severity = QLineEdit(i["title"]), QComboBox()
        severity.addItems([s.capitalize() for s in SEVERITY])
        severity.setCurrentText(i["severity"].capitalize())
        form = QFormLayout()
        form.addRow("Title", title)
        form.addRow("Severity", severity)
        self.panel.addLayout(form)
        texts = []
        for name, value in (("Why it matters", i["about"]), ("How to fix it", i["fix"])):
            self.panel.addWidget(label(name, "small"))
            t = QPlainTextEdit(value)
            t.setFixedHeight(130)
            t.setTabChangesFocus(True)
            texts.append(t)
            self.panel.addWidget(t)

        def add():
            try:
                self.recon.to_report(i, title.text(), severity.currentText().lower(), *(t.toPlainText() for t in texts))
            except (ScopeError, ValueError, KeyError, OSError) as e:
                self.tell("It was not added", clean(str(e)))
                return
            self.pick_issue(i["id"])
            self.refresh()
        self.panel.addWidget(button("Add it", add, "go"))
        self.panel.addWidget(button("Cancel", lambda: self.pick_issue(i["id"])))

    # Panels

    def clear_panel(self):
        empty(self.panel)
        self.explained = None
        self.side.verticalScrollBar().setValue(0)

    def review(self):
        """Ask before anything connects to the client's systems."""
        self.clear_panel()
        self.picked = ("review", None)
        live = [n for n in sorted(self.recon.hosts, key=sort_name) if self.recon.hosts[n]["state"] == "live"]
        if not live:
            self.panel.addWidget(label("No hosts to test", "heading"))
            self.panel.addWidget(label("No approved name has a public address. The Hosts table says why for each one.", "muted"))
            return
        self.panel.addWidget(label("Test these hosts?", "heading"))
        self.panel.addWidget(label("So far nothing has connected to the client's systems. These steps do, and their monitoring may notice:", "muted"))
        self.panel.addWidget(card(*[label(f"{s.title}: {s.does}.") for s in SECOND]))
        self.boxes = {}
        self.allowed = None
        if program := self.recon.program:
            self.panel.addWidget(label(bounty_page.read_on(program), "strong"))
            for part in bounty_page.rule_cards(program):
                self.panel.addWidget(part)
            self.allowed = QCheckBox("I read the program's rules, and they\nallow automated scans")
            self.allowed.toggled.connect(self.count)
            self.panel.addWidget(self.allowed)
            self.panel.addWidget(button("Read all the rules", self.show_rules))
        rows = []
        for name in live:
            b = self.boxes[name] = QCheckBox(name)
            b.setChecked(self.recon.hosts[name]["chosen"])
            b.setToolTip(", ".join(self.recon.hosts[name]["addresses"]))
            b.toggled.connect(self.count)
            rows.append(b)
        kept = [h["state"] for h in self.recon.hosts.values() if h["state"] not in ("live", "gone")]
        form = QFormLayout()
        self.depth, self.ports, self.rate = QComboBox(), QComboBox(), QSpinBox()
        self.depth.addItem("Quick: the most urgent", "quick")
        self.depth.addItem("Full: can take hours", "full")
        self.ports.addItem("100 most common", "100")
        self.ports.addItem("1,000 most common", "1000")
        self.rate.setRange(1, self.recon.program["rate"] if self.recon.program else 1000)
        self.rate.setValue(self.recon.rate)
        self.rate.setSuffix(" a second")
        for name, w in (("Checks", self.depth), ("Ports", self.ports), ("Requests", self.rate)):
            w.setMinimumWidth(100)
            form.addRow(name, w)
        self.panel.addLayout(form)
        self.panel.addWidget(label("Quick looks for exposed files, unsafe settings and weaknesses that are being exploited now. "
                                   "Checks marked as able to crash services or guess passwords are always left out.", "small"))
        self.yes = button("", self.approve, "go")
        # A click meant for something else must not approve it.
        self.yes.setEnabled(False)
        QTimer.singleShot(700, self.count)
        self.panel.addWidget(self.yes)
        self.panel.addWidget(card(*rows))
        for state in dict.fromkeys(kept):
            self.panel.addWidget(label(f"Left out: {kept.count(state)}. {STATES[state]}.", "small"))
        self.count(ready=False)

    def count(self, *_, ready=True):
        if self.picked[0] != "review":
            return
        n = sum(b.isChecked() for b in self.boxes.values())
        self.yes.setText(f"Test {n} host{'' if n == 1 else 's'}")
        self.yes.setEnabled(bool(n) and ready and (self.allowed is None or self.allowed.isChecked()))

    def approve(self):
        if self.runner:
            return
        if self.recon.program:
            self.space.log("rules read", program=self.recon.program["name"], automated_scans=self.allowed.isChecked())
        self.recon.rate = self.rate.value()
        self.recon.approve({n for n, b in self.boxes.items() if b.isChecked()}, self.depth.currentData(), self.ports.currentData())
        self.picked = ("host", "")
        self.follow([AGAIN, *SECOND])

    def from_table(self, table):
        rows = table.selectionModel().selectedRows()
        if rows:
            kind, value = table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)
            self.pick(value) if kind == "host" else self.pick_issue(value)

    def waiting(self):
        """Whether the scan waits for the tester's approval."""
        return not self.runner and self.recon.done.get("dns") == "done" and "ports" not in self.recon.done

    def pick(self, name):
        self.map.selected = name
        self.map.update()
        if not name and self.waiting():
            self.review()
            return
        self.picked = ("host", name)
        self.show_host()

    def show_host(self):
        self.clear_panel()
        name, r = self.picked[1], self.recon
        if not name:
            self.show_overview()
            return
        h = r.hosts[name]
        self.panel.addWidget(label(name, "heading", True))
        self.panel.addWidget(label(STATES[h["state"]] if h["state"] != "live" or h["chosen"] else "Left out by you", "muted"))
        if self.waiting():
            self.panel.addWidget(button("Back to the approval", lambda: self.pick("")))
        facts = []
        for title, value in (("Address", ", ".join(h["addresses"])), ("Alias of", ", ".join(h.get("cname", []))),
                             ("Known from", ", ".join(h.get("sources", [])[:8])),
                             ("Protected by", h.get("cdn") and f"{h['cdn']} (only ports 80 and 443 are tested)")):
            if value:
                facts += [label(title, "small"), label(value, selectable=True)]
        if h.get("many"):
            facts.append(label("Nearly every port answers. A firewall is probably replying for all of them.", "muted"))
        if facts:
            self.panel.addWidget(card(*facts))
        self.issue_rows([i for i in r.issues if i["host"] == name])
        for port, p in sorted(h["ports"].items(), key=lambda x: int(x[0])):
            title = f"Port {port}" + (f"   {p['service']}" if p.get("service") else "")
            rest = [label(t, "muted", True) for t in (p.get("title"), p.get("product"), ", ".join(p.get("tech", []))) if t]
            if "status" in p:
                rest.insert(0, label(f"Answers with status {p['status']}", "small"))
            self.panel.addWidget(card(label(title, "strong"), *rest))

    def show_rules(self):
        """The rules of the bug bounty program, as they were when its scope was read."""
        self.clear_panel()
        self.picked = ("rules", None)
        p = self.recon.program
        self.panel.addWidget(button("‹ Back", lambda: self.pick("")), 0, Qt.AlignmentFlag.AlignLeft)
        self.panel.addWidget(label(line(" ".join(filter(None, (p["platform"], p["name"])))), "heading", True))
        self.panel.addWidget(label(bounty_page.read_on(p), "muted"))
        if p["link"].startswith("https://"):
            self.panel.addWidget(button("Open the program's page", lambda: QDesktopServices.openUrl(QUrl(p["link"]))))
        for part in bounty_page.rule_cards(p):
            self.panel.addWidget(part)
        for title, texts in (("Notes on the targets", [f"{t}: {n}" for t, n in p["notes"]]),
                             ("Left out, because it is not clear", [": ".join(x) for x in p["unclear"]]),
                             ("Not hosts, so not tested here", [f"{x[0]} ({x[1]})" for x in p["others"]])):
            if texts:
                self.panel.addWidget(bounty_page.rows(title, texts))
        self.panel.addWidget(card(label("The program's text", "strong"), label(p["rules"] or "It was not read with the scope. Read it on the program's page.", selectable=True)))

    def show_overview(self):
        r, issues = self.recon, self.recon.issues
        if r.program:
            self.panel.addWidget(button("The program's rules", self.show_rules))
        if not r.started:
            self.panel.addWidget(label("Ready to scan", "heading"))
            self.panel.addWidget(label("Start scan looks the approved domains up in public sources and DNS. "
                                       "It then shows the hosts it found and asks before it connects to any of them.", "muted"))
            if any(not e.startswith("*.") and not e[0].isdigit() and ":" not in e for e in self.space.scope.targets) and not r.domains():
                self.panel.addWidget(label("To look for subdomains, the scope must approve them, as in *.example.com.", "muted"))
            return
        self.panel.addWidget(label("Reported issues" if issues else "Overview", "heading"))
        if issues:
            self.panel.addWidget(label("Leads from the scanner. Confirm each one before it goes in the report.", "muted"))
            self.issue_rows(sorted(issues, key=lambda i: list(SEVERITY).index(i["severity"]))[:40])
        elif r.done.get("checks") == "done":
            self.panel.addWidget(label("The checks reported nothing. That does not prove that the systems are secure.", "muted"))
        else:
            self.panel.addWidget(label("Select a host on the map to see what is known about it.", "muted"))
        bad = [(s.title, r.done[s.key]) for s in [*STAGES, CAZO] if r.done.get(s.key, "done") not in ("done", "nothing to do")]
        if bad:
            self.panel.addWidget(card(label("Not complete", "strong"), *[label(f"{a}: {b}", "muted") for a, b in bad]))
        if r.left_out:
            self.panel.addWidget(card(label(f"{len(r.left_out)} names found that are not approved", "strong"),
                                      label("They are not tested. If one should be, the client has to approve it in writing.", "small"),
                                      label(", ".join(r.left_out[:30]), "muted", True)))
        if self.runner is None:
            self.panel.addWidget(button("Scan with CAZO EASM...", self.ask_cazo))

    def issue_rows(self, issues):
        for i in issues:
            b = button(f"{i['severity'].capitalize()}   {i['title'][:44]}".replace("&", "&&"), lambda n=i["id"]: self.pick_issue(n), "row")
            b.setIcon(self.mark(i["severity"]))
            b.setToolTip(i["at"].replace("<", "‹"))
            self.panel.addWidget(b)

    @staticmethod
    def mark(severity):
        from PySide6.QtGui import QPainter, QPixmap
        pix = QPixmap(32, 32)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(SEVERITY[severity][0]))
        p.drawEllipse(4, 4, 24, 24)
        p.end()
        return QIcon(pix)

    def pick_issue(self, number):
        self.picked = ("issue", number)
        self.show_issue()

    def show_issue(self):
        self.clear_panel()
        i = next(x for x in self.recon.issues if x["id"] == self.picked[1])
        self.map.selected = i["host"]
        self.map.update()
        self.panel.addWidget(button("‹ " + i["host"], lambda: self.pick(i["host"])), 0, Qt.AlignmentFlag.AlignLeft)
        self.panel.addWidget(label(i["title"], "heading", True))
        self.panel.addWidget(label(f"{i['severity'].capitalize()}, reported by the check {i['check']}", "muted", True))
        self.panel.addWidget(label(i["at"], "mono", True))
        for text in i["shown"]:
            self.panel.addWidget(label(text, "mono", True))
        if i["about"]:
            self.panel.addWidget(label(i["about"], selectable=True))
        if i["fix"]:
            self.panel.addWidget(card(label("Fix, from the check's author", "small"), label(i["fix"], selectable=True)))
        self.explained = i["id"], label(self.words.get(i["id"], ""), selectable=True)
        self.answer = card(label("Valcon AI, on this computer. It can be wrong.", "small"), self.explained[1])
        self.answer.setVisible(i["id"] in self.words)
        self.panel.addWidget(self.answer)
        self.ask = button("Explain in plain language", lambda: self.explain(i))
        self.ask.setEnabled(not self.explainer.isRunning())
        self.panel.addWidget(self.ask)
        if i["reported"]:
            self.panel.addWidget(label("You confirmed this, and it is in the findings for the report.", "muted"))
        else:
            self.panel.addWidget(button("I checked this. Add it to the report", lambda: self.confirm(i), "go"))
        for url in i["links"][:3]:
            self.panel.addWidget(button("Open " + line(url.split("/")[2], 40), lambda u=url: QDesktopServices.openUrl(QUrl(u))))

    def explain(self, i):
        if why := explain.available():
            self.on_words(i["id"], why)
            return
        p = self.recon.hosts[i["host"]]["ports"].get(i["port"], {})
        if self.explainer.ask(i["id"], explain.question(i, " ".join(filter(None, (p.get("service"), p.get("product")))))):
            self.on_words(i["id"], "Reading the result. The first answer takes longest, because the model has to load.")
            self.ask.setEnabled(False)

    def on_words(self, number, text):
        self.words[number] = text
        if self.explained and self.explained[0] == number:
            self.explained[1].setText(text)
            self.answer.show()

    def on_words_end(self, number, problem):
        if problem:
            self.on_words(number, problem)
        if self.explained:
            self.ask.setEnabled(True)

    # Showing the state

    def refresh(self, all_of_it=True):
        r = self.recon
        counts = r.counts()
        waiting = self.waiting()
        for s in STAGES:
            box, number, note, progress = self.stages[s.key]
            running = (self.stage is s or self.stage is AGAIN and s.key == "dns") and self.runner is not None
            done = r.done.get(s.key)
            number.setText(str(counts[s.key]))
            state = "running" if running else "failed" if done not in (None, "done", "nothing to do", "stopped") else "idle"
            text = ("Running" + (f", {r.percent}%" if r.percent is not None else "") if running else
                    {"done": "Done", "nothing to do": "Nothing to do", "stopped": "Stopped", None: "Waiting for you" if waiting and s in SECOND
                     else ""}.get(done, "Not complete"))
            note.setText(text or s.tool)
            progress.setRange(0, 0 if running and r.percent is None else 100)
            progress.setValue(r.percent or 0 if running else 100 if done == "done" else 0)
            if box.property("state") != state:
                box.setProperty("state", state)
                box.style().unpolish(box)
                box.style().polish(box)
        self.report_button.setVisible(bool(r.started))
        self.report_button.setEnabled(not self.runner)
        self.go.setText("Stop" if self.runner else "Scan again" if r.started else "Start scan")
        busy = []
        if self.runner:
            key = self.stage.key
            busy = [n for n in r.hosts if (key == "dns" and r.hosts[n]["state"] == "found") or (self.stage in SECOND and r.testable(n))]
        if all_of_it:
            self.map.refresh(busy)
            self.fill_tables()
            if self.picked[0] == "host" and self.picked[1] in ("", *r.hosts):
                place = self.side.verticalScrollBar().value()
                self.show_host()
                QTimer.singleShot(0, lambda: self.side.verticalScrollBar().setValue(place))

    def fill_tables(self):
        r = self.recon
        rows = []
        for name in sorted(r.hosts, key=sort_name):
            h = r.hosts[name]
            web = next((p["title"] for p in h["ports"].values() if p.get("title")), "")
            found = [i["severity"] for i in r.issues if i["host"] == name]
            rows.append((("host", name), (name, STATES[h["state"]], ", ".join(h["addresses"]), ", ".join(sorted(h["ports"], key=int)), web,
                                          ", ".join(f"{found.count(s)} {s}" for s in SEVERITY if s in found)), r.severity(name)))
        self.fill(self.hosts, rows, 5, (250, 200, 150, 150, 190))
        rows = [(("issue", i["id"]), (i["severity"].capitalize(), i["title"], i["at"], "Yes" if i["reported"] else "No"), i["severity"])
                for i in sorted(r.issues, key=lambda i: list(SEVERITY).index(i["severity"]))]
        self.fill(self.issues, rows, 0, (110, 340, 360))

    def fill(self, table, rows, marked, widths):
        table.blockSignals(True)
        chosen = table.currentRow()
        first = table.rowCount() == 0
        table.setRowCount(len(rows))
        for y, (key, texts, severity) in enumerate(rows):
            for x, text in enumerate(texts):
                item = QTableWidgetItem(text)
                item.setToolTip(text.replace("<", "‹"))
                if x == 0:
                    item.setData(Qt.ItemDataRole.UserRole, key)
                if x == marked and severity:
                    item.setIcon(self.mark(severity))
                table.setItem(y, x, item)
        if first:
            for x, w in enumerate(widths):
                table.setColumnWidth(x, w)
        if 0 <= chosen < len(rows) and not first:
            table.selectRow(chosen)
        table.blockSignals(False)

    def closeEvent(self, event):
        if self.runner:
            if QMessageBox.question(self, "Stop the scan?", "Closing the window stops the scan. What it has found so far is kept.") \
                    != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.stopped, self.queue = True, []
            self.space.stop()
            self.runner.wait()
            self.reader.stop()
            self.read(last=True)
            self.recon.finish(self.stage, "stopped")
        self.explainer.close()
        self.bounty.wait()
        self.leave()
        event.accept()


def main(argv=None):
    from pathlib import Path
    argv = sys.argv if argv is None else argv
    app = QApplication(argv[:1])
    app.setApplicationName("valcon-recon")
    app.setDesktopFileName("valcon-recon")
    folder, bounty = None, argv[1:] == ["--bounty"]
    if len(argv) > 1 and not bounty:
        folder = next((f for f in (Path(argv[1]), HOME / argv[1]) if (f / "scope.toml").is_file()), None)
        if not folder:
            print(f"valcon-recon: there is no client folder {argv[1]!r}", file=sys.stderr)
            return 1
    w = Window(folder, bounty=bounty)
    w.show()
    return app.exec()
