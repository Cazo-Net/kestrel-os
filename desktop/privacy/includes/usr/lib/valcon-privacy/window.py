"""The Privacy window. It shows what state.py finds and calls /usr/bin/valcon-privacy to change it."""
import threading

import vpn  # before Qt, so that both use the same GLib main loop
import state
from PySide6.QtCore import QObject, QProcess, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
    QPushButton, QScrollArea, QVBoxLayout, QWidget)

TOOL = "/usr/bin/valcon-privacy"
ICONS = {"on": "security-high", "partial": "security-medium", "waiting": "security-medium", "unknown": "security-low",
         "blocked": "security-medium"}


def text(body, scale=1.0, bold=False):
    label = QLabel(body)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * scale)
    font.setBold(bold)
    label.setFont(font)
    return label


def card():
    frame = QFrame()
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    box = QVBoxLayout(frame)
    box.setContentsMargins(20, 16, 20, 16)
    box.setSpacing(10)
    return frame, box


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Valcon Privacy")
        self.resize(700, 800)
        self.job = None
        self.next = None  # what to run when the job has worked
        self.switch = None
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(16)
        box.addWidget(self.status_card())
        box.addWidget(self.vpn_card())
        box.addWidget(self.browser_card())
        note = text("Neither makes you anonymous. The VPN's owner can see where your traffic goes, and web sites can still "
                    "recognize you, for example when you sign in.")
        note.setContentsMargins(20, 0, 20, 0)
        box.addWidget(note)
        box.addStretch()
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setWidget(inner)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(area)
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def status_card(self):
        frame, box = card()
        row = QHBoxLayout()
        self.icon = QLabel()
        self.title, self.detail = text("", 1.5, True), text("")
        words = QVBoxLayout()
        words.addWidget(self.title)
        words.addWidget(self.detail)
        self.button = QPushButton("Turn on")
        self.button.setDefault(True)
        self.button.setMinimumWidth(120)
        self.button.clicked.connect(self.toggle)
        row.addWidget(self.icon, alignment=Qt.AlignmentFlag.AlignTop)
        row.addLayout(words, 1)
        row.addWidget(self.button, alignment=Qt.AlignmentFlag.AlignVCenter)
        box.addLayout(row)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        self.rows = {}
        for i, (kind, name) in enumerate((("IPv4", "Internet (IPv4)"), ("IPv6", "Internet (IPv6)"), ("DNS", "Name lookups (DNS)"))):
            self.rows[kind] = text("")
            grid.addWidget(text(name), i, 0)
            grid.addWidget(self.rows[kind], i, 1)
        grid.setHorizontalSpacing(24)
        box.addLayout(grid)
        return frame

    def vpn_card(self):
        frame, box = card()
        box.addWidget(text("VPN", 1.2, True))
        box.addWidget(text("Use the WireGuard or OpenVPN file that your provider or your client gave you. If you have none, "
                           "get a free one."))
        row = QHBoxLayout()
        self.choice = QComboBox()
        self.choice.activated.connect(self.chosen)
        self.add, self.remove = QPushButton("Add a VPN…"), QPushButton("Remove")
        self.add.clicked.connect(self.add_file)
        self.remove.clicked.connect(self.remove_vpn)
        row.addWidget(self.choice, 1)
        row.addWidget(self.add)
        row.addWidget(self.remove)
        box.addLayout(row)
        self.free = QPushButton("Get a free VPN…")
        self.free.clicked.connect(self.get_free)
        box.addWidget(self.free, alignment=Qt.AlignmentFlag.AlignLeft)
        self.block = QCheckBox("Block everything outside the VPN")
        self.block.clicked.connect(lambda on: self.run("block", "on" if on else "off"))
        box.addWidget(self.block)
        box.addWidget(text("If the VPN drops, you have no internet until it is back. Printers and other devices on your network "
                           "are blocked too."))
        box.addWidget(text("Scans use the VPN as well. Tell your client the VPN's address before you test through it."))
        return frame

    def browser_card(self):
        frame, box = card()
        box.addWidget(text("Private browser", 1.2, True))
        box.addWidget(text("Opens a separate browser that reaches the web only through the Tor network, and forgets everything when you "
                           "close it. Only this browser uses Tor. Your scans and other programs don't."))
        button = QPushButton("Open private browser")
        button.clicked.connect(lambda: QProcess.startDetached(TOOL, ["browse"]))
        box.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        return frame

    def refresh(self):
        try:
            self.switch = self.switch or vpn.Switch()
            now, known = state.read(self.switch), self.switch.all()
        except vpn.Problem as e:
            self.title.setText("Unknown")
            self.detail.setText(str(e))
            return
        self.now = now
        off = now["state"] == "off"
        self.icon.setPixmap(QIcon.fromTheme("valcon-privacy").pixmap(QSize(48, 48), QIcon.Mode.Disabled) if off else
                            QIcon.fromTheme(ICONS[now["state"]]).pixmap(48, 48))
        self.title.setText(now["title"])
        self.detail.setText(now["detail"])
        self.block.setChecked(now["block"] != "off")
        for kind, label in self.rows.items():
            where = now["routes"][kind]
            label.setText("Blocked" if where == "outside" and now["block"] == "on" else
                          {"vpn": "Through the VPN", "none": "Not available"}.get(where, "Your normal connection"))
        names = [(c.get_id(), c.get_uuid()) for c in known]
        if names != [(self.choice.itemText(i), self.choice.itemData(i)) for i in range(self.choice.count())]:
            picked = self.choice.currentData()
            self.choice.clear()
            for name, uuid in names:
                self.choice.addItem(name, uuid)
            self.choice.setCurrentIndex(max(0, self.choice.findData(picked)))
        if now["vpn"]:
            self.choice.setCurrentIndex(self.choice.findText(now["vpn"]))
        busy = self.job is not None
        self.button.setText("Working…" if busy else "Turn on" if off or (now["state"] == "blocked" and not now["vpn"]) else "Turn off")
        self.button.setEnabled(not busy and (bool(names) or not off))
        self.choice.setEnabled(not busy and bool(names))
        self.block.setEnabled(not busy and (bool(names) or self.block.isChecked()))
        self.add.setEnabled(not busy)
        self.free.setEnabled(not busy)
        self.remove.setEnabled(not busy and bool(names) and not now["vpn"])

    def toggle(self):
        if self.button.text() == "Turn on":
            self.run("on", self.choice.currentData())
        else:
            self.run("off")

    def chosen(self):
        if self.now["vpn"] and self.choice.currentText() != self.now["vpn"]:
            self.run("on", self.choice.currentData())

    def add_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add a VPN", "", "VPN files (*.conf *.ovpn);;All files (*)")
        if path:
            self.run("import", path)

    def get_free(self):
        from free import NAME, FreeVpn
        steps = FreeVpn(self, text)
        if steps.exec() == QDialog.DialogCode.Accepted and not self.job:
            known = {c.get_uuid() for c in self.switch.all()} if self.switch else set()
            self.next = lambda: self.turn_on_new(known)
            self.run("import", str(steps.path), NAME)
        steps.deleteLater()

    def turn_on_new(self, known):
        for i in range(self.choice.count()):
            if self.choice.itemData(i) not in known:
                self.choice.setCurrentIndex(i)
                self.run("on", self.choice.itemData(i))
                return

    def remove_vpn(self):
        name = self.choice.currentText()
        if QMessageBox.question(self, "Remove this VPN?", f"“{name}” and its keys are removed from this computer. "
                                "Keep the original file if you need it again.") == QMessageBox.StandardButton.Yes:
            self.run("remove", self.choice.currentData())

    def run(self, *args):
        self.job = QProcess(self)
        self.job.finished.connect(self.finished)
        self.job.start(TOOL, list(args))
        self.refresh()

    def finished(self, code, _status):
        error = bytes(self.job.readAllStandardError()).decode(errors="replace").strip()
        self.job = None
        then, self.next = self.next, None
        self.refresh()
        if then and not code:
            then()
        if code:
            box = QMessageBox(QMessageBox.Icon.Warning, "Valcon Privacy", "That did not work.", parent=self)
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setInformativeText(error.splitlines()[-1] if error else "")
            box.exec()


class Session(QObject):
    """One private browsing session, in a thread, so that the small window stays alive."""
    progress = Signal(int, str)
    opened = Signal()
    ended = Signal(str)

    def __init__(self, args):
        super().__init__()
        self.args, self.stopped = args, threading.Event()

    def run(self):
        from browse import Failed, Stopped, browse as session
        try:
            session(self.args, self.progress.emit, self.stopped.is_set, self.opened.emit)
        except Failed as e:
            self.ended.emit(str(e))
        except Stopped:
            self.ended.emit("")
        except OSError as e:
            self.ended.emit(f"The private browser could not start: {e}")
        else:
            self.ended.emit("")


class Connecting(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.setWindowTitle("Private browser")
        self.setFixedWidth(440)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.addWidget(text("Connecting to Tor", 1.4, True))
        self.note = text("This can take a minute.")
        self.bar = QProgressBar()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.close)
        box.addWidget(self.note)
        box.addWidget(self.bar)
        box.addWidget(cancel, alignment=Qt.AlignmentFlag.AlignRight)

    def closeEvent(self, event):
        self.session.stopped.set()


def application(name, icon):
    app = QApplication(["valcon-privacy"])
    app.setApplicationName(name)
    app.setDesktopFileName(name)
    app.setWindowIcon(QIcon.fromTheme(icon))
    return app


def browse(args):
    app = application("valcon-private-browser", "valcon-private-browser")
    app.setQuitOnLastWindowClosed(False)
    session = Session(args)
    window = Connecting(session)
    session.progress.connect(lambda percent, _text: window.bar.setValue(percent))
    session.opened.connect(window.hide)
    result = []

    def ended(problem):
        window.hide()
        if problem:
            box = QMessageBox(QMessageBox.Icon.Warning, "Private browser", "The private browser is closed.")
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setInformativeText(problem)
            box.exec()
        result.append(1 if problem else 0)
        app.exit(result[0])
    session.ended.connect(ended)
    thread = threading.Thread(target=session.run)
    window.show()
    thread.start()
    app.exec()
    session.stopped.set()
    thread.join()
    return result[0] if result else 0


def main():
    app = application("valcon-privacy", "valcon-privacy")
    window = Window()
    window.show()
    return app.exec()
