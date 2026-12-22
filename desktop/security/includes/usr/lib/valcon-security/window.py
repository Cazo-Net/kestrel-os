"""The Valcon Security window. /usr/bin/valcon-security does the work; this only calls it.

SecurityPage is a plain widget, so that a settings application can show it too.
"""
import json
import sys

from PySide6.QtCore import QEvent, QProcess, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget)

TOOL = "/usr/bin/valcon-security"
RECOVERY = ("If security mode ever keeps you from using this computer, restart it and tap F4 until the start menu shows. "
            "Press E there, go to the line that starts with \"linux\", add valcon.security=off at its end and press Ctrl+X. "
            "Security mode then stays off until the next restart, and you can turn it off here.")
STATES = {"on": ("On", "security-high"), "off": ("Off", "security-low"), "failed": ("Not working", "dialog-error"),
          "restart": ("Almost", "dialog-warning"), "skipped": ("Left out", "security-low"),
          "unavailable": ("Not possible here", "dialog-information")}


def text(body, scale=1.0, faint=False):
    label = QLabel(body)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)  # USB devices choose their own names
    if scale != 1.0:
        font = label.font()
        font.setPointSizeF(font.pointSizeF() * scale)
        font.setBold(True)
        label.setFont(font)
    if faint:
        label.setEnabled(False)
    return label


def icon(name, size=22):
    label = QLabel()
    label.setPixmap(QIcon.fromTheme(name).pixmap(size, size))
    label.setFixedWidth(size + 8)
    label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    return label


class SecurityPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.waiting = None
        self.report = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.addWidget(text("Security mode", 1.6))
        head = QHBoxLayout()
        self.summary = text("Checking what is on…")
        self.button = QPushButton()
        self.button.setMinimumWidth(190)
        self.button.setEnabled(False)
        self.button.clicked.connect(self.switch)
        head.addWidget(self.summary, 1)
        head.addWidget(self.button)
        outer.addLayout(head)
        self.message = text("")
        self.message.hide()
        outer.addWidget(self.message)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(self.area, 1)
        self.refresh()

    def call(self, *args, then):
        """Run the tool as administrator. The system asks for the password where one is needed."""
        if self.process:
            # Only a check runs without blocking the page, so this is a click made meanwhile.
            self.waiting = (args, then)
            return
        self.process = QProcess(self)

        def finished(code, _status):
            out = bytes(self.process.readAllStandardOutput()).decode(errors="replace")
            error = bytes(self.process.readAllStandardError()).decode(errors="replace").strip() or self.process.errorString()
            self.process = None
            if self.waiting:
                args, after = self.waiting
                self.waiting = None
                self.call(*args, then=after)
            else:
                self.setEnabled(True)
                then(code, out, error)
        self.process.finished.connect(finished)
        self.process.errorOccurred.connect(
            lambda e: finished(1, None) if e == QProcess.ProcessError.FailedToStart else None)
        self.process.start("pkexec", [TOOL, *args])

    def refresh(self):
        if self.process:
            return
        self.call("check", "--json", then=self.show_report)

    def change(self, *args):
        def then(code, _out, error):
            # 126 and 127 are pkexec's own: the password question was closed or not answered.
            self.message.setText("Nothing was changed." if code in (126, 127) else error)
            self.message.setVisible(bool(code))
            self.refresh()
        self.setEnabled(False)
        self.summary.setText("Changing the protection. This takes a few seconds.")
        self.call(*args, then=then)

    def switch(self):
        self.change("off" if self.report["mode"] == "on" else "on")

    def show_report(self, _code, out, error):
        try:
            r = self.report = json.loads(out)
        except ValueError:
            self.summary.setText("Security mode could not be checked. " + error)
            return
        on = r["mode"] == "on"
        self.button.setText("Turn security mode off" if on else "Turn security mode on")
        self.button.setIcon(QIcon.fromTheme("security-low" if on else "security-high"))
        self.button.setEnabled(True)
        if on and r["works"]:
            state = "On, and every part you use was just checked."
        elif on:
            state = "On, but not every part works yet. See below."
        elif r["mode"] == "paused":
            state = "Paused for this start of the computer, because it was started with valcon.security=off."
        else:
            state = "Off. One click makes this computer harder to attack, and some things less convenient."
        if r["live"]:
            state += " Valcon is running from its live image, which forgets this at shutdown."
        self.summary.setText(state)
        bar = self.area.verticalScrollBar()
        place = bar.value()
        self.area.setWidget(self.details(r))
        QTimer.singleShot(0, lambda: bar.setValue(place))

    def details(self, r):
        body = QWidget()
        box = QVBoxLayout(body)
        box.setContentsMargins(0, 8, 12, 0)
        box.setSpacing(12)
        if r["blocked_usb"]:
            box.addWidget(text("Blocked USB devices", 1.2))
            box.addWidget(text("Allow only what you plugged in yourself. The names come from the devices and can be false. "
                               "A device stays allowed until you unplug it.", faint=True))
            for device in r["blocked_usb"]:
                row = QHBoxLayout()
                row.addWidget(icon("drive-removable-media-usb"))
                row.addWidget(text(f"{device['name']}\nActs as: {device['kind']}. Code {device['code']}"), 1)
                allow = QPushButton("Allow")
                allow.clicked.connect(lambda _checked, i=device["id"]: self.change("allow-usb", i))
                row.addWidget(allow)
                box.addLayout(row)
        box.addWidget(text("What it changes", 1.2))
        for part in r["parts"]:
            box.addWidget(self.part(part, r["mode"]))
        box.addWidget(text("Protection that is always there", 1.2))
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        for i, item in enumerate(r["always"]):
            grid.addWidget(icon("security-high" if item["on"] else "security-low"), i, 0)
            grid.addWidget(text(f"{item['title']}: {'on' if item['on'] else 'off'}\n{item['detail']}"), i, 1)
        box.addLayout(grid)
        box.addWidget(text("Good to know", 1.2))
        box.addWidget(text("Security mode makes attacks harder. No setting can make a computer impossible to break into."))
        box.addWidget(text(RECOVERY))
        box.addStretch()
        return body

    def part(self, part, mode):
        frame = QFrame()
        frame.setFrameShape(QFrame.Shape.StyledPanel)
        grid = QGridLayout(frame)
        grid.setColumnStretch(1, 1)
        word, name = STATES[part["state"]]
        grid.addWidget(icon(name), 0, 0)
        grid.addWidget(text(part["title"], 1.05), 0, 1)
        state = text(word)
        state.setWordWrap(False)
        grid.addWidget(state, 0, 2)
        lines = part["changes"] + "\nWhat stops working: " + part["stops"]
        if part["detail"]:
            lines += "\nNow: " + part["detail"]
        grid.addWidget(text(lines), 1, 1, 1, 2)
        if part["state"] == "failed":
            again = QPushButton("Try again")
            again.clicked.connect(lambda: self.change("use", part["id"]))
            grid.addWidget(again, 2, 2)
        if part["state"] != "unavailable":
            wanted = QCheckBox("Part of security mode")
            wanted.setChecked(not part["skipped"])
            wanted.clicked.connect(lambda checked: self.change("use" if checked else "skip", part["id"]))
            grid.addWidget(wanted, 2, 1)
        return frame


class Window(SecurityPage):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Valcon Security")
        self.resize(820, 820)

    def changeEvent(self, event):
        # Look again when the user comes back, for example after plugging something in.
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and self.report:
            self.refresh()
        super().changeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("valcon-security")
    app.setDesktopFileName("valcon-security")
    app.setWindowIcon(QIcon.fromTheme("valcon-security"))
    window = Window()
    window.show()
    sys.exit(app.exec())
