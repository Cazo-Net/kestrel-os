"""The Valcon Gaming window. /usr/bin/valcon-gaming does the work; this only calls it."""
import html
import importlib.machinery
import importlib.util
import sys

from PySide6.QtCore import QProcess, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

TOOL = "/usr/bin/valcon-gaming"
sys.dont_write_bytecode = True
_loader = importlib.machinery.SourceFileLoader("valcon_gaming", TOOL)
gaming = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_gaming", _loader))
_loader.exec_module(gaming)


def text(body, scale=1.0):
    label = QLabel(body)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.RichText)
    label.setOpenExternalLinks(True)
    if scale != 1.0:
        font = label.font()
        font.setPointSizeF(font.pointSizeF() * scale)
        font.setBold(True)
        label.setFont(font)
    return label


def bullets(items):
    return "<ul style='margin-left: -18px'>" + "".join(f"<li style='margin-bottom: 6px'>{i}</li>" for i in items) + "</ul>"


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Valcon Gaming")
        self.resize(760, 760)
        self.process = None
        self.pages = QStackedWidget()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.addWidget(self.pages)
        self.show_state()

    def show_page(self, page):
        while self.pages.count():
            old = self.pages.widget(0)
            self.pages.removeWidget(old)
            old.deleteLater()
        self.pages.addWidget(page)

    def show_state(self):
        state = gaming.status()
        if state.startswith("not installed"):
            self.show_page(self.add_page(kept="games kept" in state))
        else:
            self.show_page(self.remove_page(finished=state == "installed"))

    def add_page(self, kept):
        page = QWidget()
        box = QVBoxLayout(page)
        box.addWidget(text("Add gaming to Valcon", 1.6))
        box.addWidget(text("This installs Steam. It is off until you add it, and you can remove it here."))
        if kept:
            box.addWidget(text("Your games from last time are still here and will come back."))
        changes = [f"<b>{html.escape(title)}.</b> {html.escape(detail)}" for title, detail in gaming.CHANGES]
        warnings = [html.escape(w) for w in gaming.WARNINGS + ([gaming.NVIDIA] if gaming.has_nvidia() else [])]
        details = text(f"<h3>What it adds</h3>{bullets(changes)}<h3>Before you choose</h3>{bullets(warnings)}"
                       f"<p><a href='{gaming.TERMS}'>Read Valve's terms</a></p>")
        details.setAlignment(Qt.AlignmentFlag.AlignTop)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setWidget(details)
        box.addWidget(area, 1)
        if gaming.is_live():
            box.addWidget(text("<b>Install Valcon on this computer first.</b> It is running from its live image, "
                               "which loses everything at shutdown."))
            return page
        form = QFormLayout()
        first, second = QLineEdit(), QLineEdit()
        for field in (first, second):
            field.setEchoMode(QLineEdit.EchoMode.Password)
        first.setPlaceholderText("At least 8 characters")
        form.addRow("Password for the gaming account:", first)
        form.addRow("Type it again:", second)
        box.addLayout(form)
        agree = QCheckBox("I have read what this adds to my computer")
        box.addWidget(agree)
        button = QPushButton("Add gaming")
        button.setEnabled(False)

        def check():
            button.setEnabled(agree.isChecked() and len(first.text()) >= 8 and first.text() == second.text())
        first.textChanged.connect(check)
        second.textChanged.connect(check)
        agree.toggled.connect(check)
        button.clicked.connect(lambda: self.start("Adding gaming", ["install"], first.text() + "\n"))
        box.addWidget(button, alignment=Qt.AlignmentFlag.AlignRight)
        QTimer.singleShot(0, first, first.setFocus)
        return page

    def remove_page(self, finished):
        page = QWidget()
        box = QVBoxLayout(page)
        if finished:
            box.addWidget(text("Gaming is installed", 1.6))
            box.addWidget(text("Steam runs in its own account. Your screen locks and the login screen opens: "
                               "log in there as <b>gaming</b>. The first time, Steam downloads itself from Valve. "
                               "Log out of that account when you finish."))
            go = QPushButton("Go to the gaming account")
            go.clicked.connect(lambda: QProcess.startDetached(TOOL, ["play"]))
            box.addWidget(go, alignment=Qt.AlignmentFlag.AlignLeft)
            box.addSpacing(24)
        else:
            box.addWidget(text("The last install was cut short", 1.6))
            box.addWidget(text("Remove what it left behind, then you can try again."))
        box.addWidget(text("Remove gaming", 1.2))
        box.addWidget(text("This removes Steam, the libraries added for it and the package source. "
                           "It closes the gaming account if it is open."))
        delete = QCheckBox("Also delete the gaming account, with its games and saves")
        box.addWidget(delete)
        button = QPushButton("Remove gaming")
        button.clicked.connect(lambda: self.confirm_removal(delete.isChecked()))
        box.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        box.addStretch()
        return page

    def confirm_removal(self, delete):
        if delete and QMessageBox.question(self, "Delete the games?", "Games and saves in the gaming account are deleted "
                                           "for good. Continue?") != QMessageBox.StandardButton.Yes:
            return
        self.start("Removing gaming", ["remove"] + (["--delete-games"] if delete else []))

    def start(self, title, command, secret=""):
        page = QWidget()
        box = QVBoxLayout(page)
        self.title = text(title, 1.6)
        self.note = text("This can take several minutes. Keep this window open.")
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.log = QPlainTextEdit(readOnly=True)
        self.back = QPushButton("Continue")
        self.back.setEnabled(False)
        self.back.clicked.connect(self.show_state)
        for widget in (self.title, self.note, self.bar):
            box.addWidget(widget)
        box.addWidget(self.log, 1)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.back)
        box.addLayout(row)
        self.show_page(page)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyRead.connect(self.read)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed_to_start)
        self.process.start("/usr/bin/pkexec", [TOOL, *command])
        self.process.write(secret.encode())
        self.process.closeWriteChannel()

    def read(self):
        for line in bytes(self.process.readAll()).decode(errors="replace").splitlines():
            self.log.appendPlainText(line)
            if line.startswith("== "):
                self.note.setText(html.escape(line[3:]) + ". Keep this window open.")

    def failed_to_start(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.finished(127)

    def finished(self, code, _status=None):
        self.read()
        self.process = None
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.back.setEnabled(True)
        if code in (126, 127):
            self.note.setText("Nothing was changed, because permission was not given.")
        elif code:
            self.note.setText("That did not work. The last lines below say why.")
        else:
            self.note.setText("Finished.")

    def closeEvent(self, event):
        if self.process:
            QMessageBox.information(self, "Still working", "Wait until this finishes. Stopping halfway leaves packages half installed.")
            event.ignore()


app = QApplication(sys.argv)
app.setApplicationName("valcon-gaming")
app.setDesktopFileName("valcon-gaming")
app.setWindowIcon(QIcon.fromTheme("applications-games"))
window = Window()
window.show()
sys.exit(app.exec())
