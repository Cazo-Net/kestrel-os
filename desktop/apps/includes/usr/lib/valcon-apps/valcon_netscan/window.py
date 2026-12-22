"""The scanner's window: approve a network, scan it, and look at its devices."""
import csv
import datetime
import ipaddress
import json
import sys
from pathlib import Path

from PySide6.QtCore import QLocale, QProcess, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QFrame, QLineEdit, QListWidgetItem, QMainWindow,
                               QProgressBar, QScrollArea, QSplitter, QStackedWidget)

from valcon_ai.cli import create
from valcon_ai.scope import ScopeError
from valcon_apps import sandbox, ui
from valcon_apps.ui import box, button, label, plain

from . import space
from .ports import DEPTHS, KNOWN, looks_like

LIBRARY = Path(__file__).resolve().parents[1]
ENGINE = ["/usr/bin/python3", "-I", "-c", "import runpy, sys; sys.path.insert(0, sys.argv[1]); runpy.run_module('valcon_netscan.engine', "
          "run_name='__main__')", str(LIBRARY)]


def date(text):
    return QLocale().toString(datetime.datetime.fromisoformat(text).astimezone(), QLocale.FormatType.ShortFormat)


class Window(ui.ThemeWatch, QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1120, 720)
        self.net = self.engine = self.shown = None
        self.stopped, self.rest, self.place = False, b"", None
        self.redraw = QTimer(self, singleShot=True, interval=200)   # results come faster than anyone can read
        self.redraw.timeout.connect(self.fill)
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.pages.addWidget(self.make_start())
        self.pages.addWidget(self.make_main())
        self.show_start()

    # The approved networks, and a new one

    def make_start(self):
        self.nets = ui.rows()
        self.nets.itemActivated.connect(lambda i: self.open(i.data(Qt.ItemDataRole.UserRole)))
        self.nets.itemClicked.connect(lambda i: self.open(i.data(Qt.ItemDataRole.UserRole)))
        self.name, self.addresses, self.owner = QLineEdit(), QLineEdit(), QLineEdit()
        self.name.setPlaceholderText("Home, or the client's name")
        self.addresses.setPlaceholderText("192.168.1.0/24")
        self.owner.setPlaceholderText("My own network, or the contract and its date")
        form = QFormLayout()
        form.setSpacing(8)
        form.addRow("Name:", self.name)
        form.addRow("Addresses:", self.addresses)
        form.addRow("Permission:", self.owner)
        self.sure = QCheckBox("This network is mine, or its owner has allowed me to scan it")
        self.problem = label()
        self.problem.hide()
        self.found = label("", "note")
        self.approve_button = button("Approve this network", self.approve, main=True)
        self.form = ui.Card(label("Approve a network", "heading"),
                            label("Scanning a network without its owner's permission is against the law in many countries. "
                                  "Valcon contacts only the addresses that you approve here.", muted=True),
                            form, self.found, self.sure, self.problem, box(1, self.approve_button, across=True))
        self.new_button = button("Approve another network", self.show_form, "list-add")
        return ui.page(1, box(1, ui.page(label("Valcon Network Scanner", "title"),
                                         label("See the devices on your network, what they offer, and what is new since last time.", muted=True),
                                         self.nets, box(self.new_button, 1, across=True), self.form, gap=12), 1, across=True), 2, margins=24)

    def show_form(self):
        self.place = space.here()
        self.form.show()
        self.new_button.hide()
        self.found.setText(f"This computer is on {self.place['network']}." if self.place else "This computer is not on a local network now.")
        if self.place and not self.addresses.text():
            self.addresses.setText(self.place["network"])
        self.name.setFocus()

    def show_start(self):
        if self.engine:
            return
        if self.net:
            self.net.close()
            self.net = None
        self.setWindowTitle("Valcon Network Scanner")
        self.nets.clear()
        saved = space.saved()
        for folder, scope in saved:
            item = QListWidgetItem(QIcon.fromTheme("network-wired"), plain(scope.client, 80))
            item.setData(Qt.ItemDataRole.UserRole, str(folder))
            item.setData(ui.Rows.NOTE, ", ".join(map(str, space.networks(scope)[:4])))
            self.nets.addItem(item)
        self.nets.setVisible(bool(saved))
        self.nets.setMinimumSize(520, min(6, len(saved)) * (self.nets.sizeHintForRow(0) + 2))
        self.nets.setMaximumHeight(max(1, self.nets.minimumHeight()))
        self.form.setVisible(not saved)
        self.new_button.setVisible(bool(saved))
        if not saved:
            self.show_form()
        self.pages.setCurrentIndex(0)

    def approve(self):
        name = self.name.text().strip()
        try:
            for text in self.addresses.text().split():
                try:
                    ipaddress.ip_network(text, strict=False)
                except ValueError:
                    raise ScopeError(f"{text} is not a network or an address. Write it like 192.168.1.0/24. Names are scanned with Valcon Recon.") from None
            if not self.sure.isChecked():
                raise ScopeError("Confirm that you may scan this network.")
            folder = "".join(c if c.isalnum() or c in "-_" else "-" for c in name).strip("-").lower()
            if not folder:
                raise ScopeError("Give the network a name.")
            if not self.owner.text().strip():
                raise ScopeError("Write who allowed the scan, for example “My own network”.")
            engagement = create(folder, name, self.owner.text(), self.addresses.text(), "", "", "")
            space.addresses(engagement.scope)
        except (ScopeError, OSError) as e:
            self.problem.setText(plain(e))
            self.problem.show()
            return
        self.problem.hide()
        for f in (self.name, self.addresses, self.owner):
            f.clear()
        self.sure.setChecked(False)
        self.open(engagement.folder)

    def open(self, folder):
        try:
            self.net = space.Network(folder)
        except (ScopeError, OSError, space.Busy) as e:
            ui.tell(self, "This network cannot be opened", plain(e))
            return
        self.setWindowTitle(plain(self.net.scope.client, 80))
        self.title.setText(plain(self.net.scope.client, 80))
        self.approved.setText("Approved: " + plain(", ".join(map(str, space.networks(self.net.scope))), 100))
        self.shown = None
        self.pages.setCurrentIndex(1)
        self.fill()
        self.scan_button.setFocus()

    # Devices

    def make_main(self):
        self.title, self.approved, self.summary = label("", "title", wrap=False), label("", "note", wrap=False), label("", muted=True, wrap=False)
        self.depth = QComboBox()
        for name, (what, _ports) in DEPTHS.items():
            self.depth.addItem(name)
            self.depth.setItemData(self.depth.count() - 1, what, Qt.ItemDataRole.ToolTipRole)
        self.depth.setToolTip("How many ports to try on each device")
        self.depth.setAccessibleName("How many ports to try on each device")
        self.scan_button = button("Scan", self.start_or_stop, main=True, tip="Scan this network (F5)")
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(4)
        self.progress.setMaximum(1000)
        self.back = button("", self.show_start, "go-previous", tip="All networks")
        top = ui.page(self.back, box(self.title, self.approved, gap=2), 1, self.summary, self.depth, self.scan_button, across=True,
                      margins=(16, 12, 16, 12), gap=12)
        self.list = ui.rows()
        self.list.currentItemChanged.connect(lambda item, _old: self.show_device(item.data(Qt.ItemDataRole.UserRole) if item else None))
        self.export_button = button("Save as a table", self.export, "document-save")
        left = ui.page(self.list, box(self.export_button, 1, across=True), margins=12)
        self.details = box(margins=24, gap=12)
        self.details.setAlignment(Qt.AlignmentFlag.AlignTop)
        inside = ui.page(self.details)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidget(inside)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(area)
        split.setSizes([400, 720])
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        page = ui.page(top, self.progress, ui.Line(), split, gap=0)
        page.layout().setStretch(3, 1)
        QShortcut(QKeySequence("F5"), page, lambda: self.engine or self.start_or_stop(), context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        return page

    def fill(self):
        """Show the devices, and keep the chosen one."""
        net = self.net
        if not net:
            return
        place, own = space.here(), space.own_addresses()
        self.gateway = place["gateway"] if place else ""
        self.own = own
        self.list.blockSignals(True)
        spot = self.list.verticalScrollBar().value()
        self.list.clear()
        fresh = 0
        for key, d in net.listed():
            ports = net.ports(d)
            gone, new = d["last"] != net.number, net.is_new(d)
            fresh += new
            guess, icon = looks_like(ports, d["address"] == self.gateway)
            item = QListWidgetItem(QIcon.fromTheme(icon, QIcon.fromTheme("computer")), self.name_of(d))
            item.setData(Qt.ItemDataRole.UserRole, key)
            facts = [d["address"], "New" if new else "", "Did not answer" if gone else f"{len(ports)} open" if ports else ""]
            item.setData(ui.Rows.NOTE, "  ·  ".join(f for f in facts if f))
            self.list.addItem(item)
            if key == self.shown:
                self.list.setCurrentItem(item)
        self.list.verticalScrollBar().setValue(spot)
        self.list.blockSignals(False)
        here = sum(d["last"] == net.number for d in net.devices.values())
        last = f"  ·  {date(net.scans[-1]['started'])}" if net.scans and not self.engine else ""
        self.summary.setText(f"{here} device{'s' * (here != 1)}" + (f", {fresh} new" if fresh else "") + last if net.scans else "Not scanned yet")
        self.export_button.setEnabled(bool(net.devices))
        self.scan_button.setText("Stop" if self.engine else "Scan again" if net.scans else "Scan")
        self.depth.setEnabled(not self.engine)
        self.back.setEnabled(not self.engine)
        if not self.engine:
            self.progress.setValue(0)
        self.show_device(self.shown)

    def name_of(self, d):
        return plain(d["label"] or d["name"] or ("This computer" if d["address"] in self.own else "")
                     or ("Router" if d["address"] == self.gateway else "") or (d["maker"] if not d["maker"].startswith("Private") else "")
                     or d["address"], 60)

    def show_device(self, key):
        d = self.net.devices.get(key) if self.net else None
        editing = getattr(self, "label_field", None)
        if editing and editing.hasFocus() and key == self.shown and d:
            return   # don't pull the field away while the user types in it
        self.shown, self.label_field = key if d else None, None
        ui.clear(self.details)
        if not d:
            words = ("Choose a device." if self.net and self.net.devices else "Looking for devices…" if self.engine else
                     "Scan this network to see its devices. The scan opens connections and logs in nowhere.")
            self.details.addWidget(label(words, muted=True))
            return
        ports = self.net.ports(d)
        guess, _icon = looks_like(ports, d["address"] == self.gateway)
        self.details.addWidget(label(self.name_of(d), "title"))
        if guess:
            self.details.addWidget(label(guess, muted=True))
        field = self.label_field = QLineEdit(d["label"])
        field.setPlaceholderText("For example: Kitchen printer")
        field.setMaxLength(60)
        field.editingFinished.connect(lambda: self.rename(key, field.text()))
        self.details.addWidget(ui.Card(ui.facts(
            ("Address", d["address"]), ("Name on the network", d["name"]), ("Hardware address", d["mac"]), ("Maker", d["maker"]),
            ("Last seen", date(d["seen"])), ("Your name for it", field))))
        self.details.addWidget(label(f"{len(ports)} open port{'s' * (len(ports) != 1)}" if ports else "No open ports found", "heading"))
        for port, p in ports.items():
            name, note = KNOWN.get(port, ("", ""))
            row = [box(label(str(port), "fixed", wrap=False), label(name or "Unknown service", "strong", wrap=False), 1,
                       *([label("New", "note", wrap=False)] if self.net.number > 1 and p["first"] == self.net.number and d["first"] != self.net.number else []),
                       across=True, gap=12)]
            if p["text"]:
                row.append(label(plain(p["text"]), muted=True, select=True))
            if note:
                row.append(label(note))
            self.details.addWidget(ui.Card(*row, margins=(12, 10, 12, 10), gap=4))
        self.details.addWidget(label("The kind of device is a guess from its ports. The scan does not test for weaknesses.", "note"))

    def rename(self, key, text):
        d = self.net.devices.get(key) if self.net else None
        if d and d["label"] != text.strip():
            d["label"] = text.strip()
            self.keep()
            self.redraw.start()

    def keep(self):
        try:
            self.net.save()
        except OSError as e:
            ui.tell(self, "The results could not be saved", plain(e.strerror))

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save the devices as a table", str(Path.home() / "devices.csv"), "Table (*.csv)")
        if path:
            try:
                with open(path, "w", newline="") as f:
                    csv.writer(f).writerows(self.net.table())
            except OSError as e:
                ui.tell(self, "The table could not be saved", plain(e.strerror))

    # Scanning

    def start_or_stop(self):
        if self.engine:
            self.stopped = True
            self.engine.kill()
            return
        depth = self.depth.currentText()
        place = space.here()
        try:
            job = self.net.job(DEPTHS[depth][1])
            argv = sandbox.wrap(ENGINE, network=True, show=[LIBRARY])
        except (ScopeError, OSError) as e:
            ui.tell(self, "Nothing was scanned", plain(e))
            return
        if self.net.elsewhere(place) and not ui.ask(
                self, "Is this still the approved network?",
                f"This computer is on another network than before, and it uses the same addresses, {place['network']}. "
                "That happens in hotels, offices and other homes. Scan it only if this network is approved too.", "It is approved, scan it", danger=True):
            return
        self.net.remember(place)
        self.net.begin(depth)
        self.stopped, self.rest, self.done = False, b"", False
        self.engine = QProcess(self)
        self.engine.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self.engine.readyReadStandardOutput.connect(self.read)
        self.engine.finished.connect(self.ended)
        self.engine.errorOccurred.connect(lambda e: self.ended() if e == QProcess.ProcessError.FailedToStart else None)
        self.engine.start(argv[0], argv[1:])
        self.engine.write(json.dumps(job).encode())
        self.engine.closeWriteChannel()
        self.fill()

    def read(self):
        *lines, self.rest = (self.rest + self.engine.readAllStandardOutput().data()).split(b"\n")
        if len(self.rest) > 1 << 20:
            self.engine.kill()
        for text in lines:
            text = text.decode(errors="replace")
            if self.net.feed(text):
                if not self.redraw.isActive():
                    self.redraw.start()
                continue
            try:
                m = json.loads(text)
                if m["kind"] == "progress":
                    part = min(1.0, m["done"] / max(1, m["of"]))
                    self.progress.setValue(int(200 * part if m["stage"] == "find" else 200 + 800 * part))
                self.done |= m["kind"] == "done"
            except (ValueError, KeyError, TypeError):
                pass

    def ended(self, *_):
        if not self.engine:
            return
        said = bytes(self.engine.readAllStandardError().data()).decode(errors="replace").strip()
        self.engine.deleteLater()
        self.engine = None
        result = "done" if self.done else "stopped" if self.stopped else "failed"
        try:
            self.net.finish(result)
        except OSError as e:
            ui.tell(self, "The results could not be saved", plain(e.strerror))
        self.fill()
        if result == "failed":
            print(said, file=sys.stderr)
            ui.tell(self, "The scan stopped early", plain(said.split("\n")[-1]) or "The scanner ended without a reason.")

    def restyle(self):
        if self.net:
            self.redraw.start()

    def closeEvent(self, event):
        if self.engine:
            self.stopped = True
            self.engine.kill()
            self.engine.waitForFinished(3000)
        event.accept()
