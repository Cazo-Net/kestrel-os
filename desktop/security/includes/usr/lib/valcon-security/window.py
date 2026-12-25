"""The Security window. /usr/bin/valcon-security does the work; this only calls it.

SecurityPage is a plain widget, so that a settings application can show it too.
"""
import json
import sys

from PySide6.QtCore import QEvent, QProcess, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

sys.path.append("/usr/lib/valcon-apps")
from valcon_apps import ui  # noqa: E402
from valcon_apps.ui import surface  # noqa: E402

TOOL = "/usr/bin/valcon-security"
RECOVERY = ("If security mode ever keeps you from using this computer, restart it and tap F4 until the start menu shows. "
            "Press E there, go to the line that starts with \"linux\", add valcon.security=off at its end and press Ctrl+X. "
            "Security mode then stays off until the next restart, and you can turn it off here.")
STATES = {"on": "On", "off": "Off", "failed": "Not working", "restart": "Almost", "skipped": "Left out", "unavailable": "Not possible here"}
ICONS = {"firewall": "network", "usb": "device-usb", "lock": "lock", "services": "bluetooth", "kernel": "cpu", "browser": "world"}


class SecurityPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.waiting = None
        self.report = None
        self.button = ui.button("Turn security mode on", self.switch, main=True)
        self.button.setEnabled(False)
        self.message = ui.label("", "strong")
        self.message.hide()
        self.parts = QVBoxLayout()
        self.page = ui.Opening("shield", "Security mode", "Checking what is on…", self.message, ui.page(self.parts), actions=[self.button])
        self.summary = self.page.note
        self.shown = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.page)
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
        if out == self.shown:
            return          # nothing changed, so what the user reads or has marked stays
        self.shown = out
        bar = self.page.verticalScrollBar()
        place = bar.value()
        ui.clear(self.parts)
        self.parts.addWidget(self.details(r))
        QTimer.singleShot(0, lambda: bar.setValue(place))

    def details(self, r):
        parts = []
        if r["blocked_usb"]:
            parts += [ui.label("Blocked USB devices", "heading"),
                      ui.label("Allow only what you plugged in yourself. The names come from the devices and can be false. "
                               "A device stays allowed until you unplug it.", muted=True),
                      surface.Rows(*(surface.Row(d["name"], f"Acts as: {d['kind']}. Code {d['code']}",
                                                 ui.button("Allow", lambda i=d["id"]: self.change("allow-usb", i)), "device-usb")
                                     for d in r["blocked_usb"]))]
        always = (surface.Row(item["title"], item["detail"], None if item["on"] else surface.Tag("Off"), "shield-check" if item["on"] else "alert-triangle")
                  for item in r["always"])
        parts += [ui.label("What it changes", "heading"), surface.Rows(*(self.part(part) for part in r["parts"])),
                  ui.label("Protection that is always there", "heading"), surface.Rows(*always),
                  ui.label("Good to know", "heading"),
                  ui.points(("info-circle", "It makes attacks harder", "No setting can make a computer impossible to break into."),
                            ("key", "If it ever locks you out", RECOVERY))]
        return ui.page(*parts, gap=12)

    def part(self, part):
        """A part that is switched off here stays off when security mode is turned on."""
        state, words = part["state"], part["changes"] + "\nWhat stops working: " + part["stops"]
        if part["detail"]:
            words += "\nNow: " + part["detail"]
        controls = [surface.Tag(STATES[state])] if state in ("on", "failed", "restart", "unavailable") else []
        if state == "failed":
            controls.append(ui.button("Try again", lambda: self.change("use", part["id"])))
        if state != "unavailable":
            wanted = surface.Switch(part["title"] + ", part of security mode")
            wanted.setToolTip("Part of security mode")
            wanted.show_value(not part["skipped"])
            wanted.chosen.connect(lambda on: self.change("use" if on else "skip", part["id"]))
            controls.append(wanted)
        row = surface.Row(part["title"], words, ui.page(*controls, across=True, gap=12), ICONS.get(part["id"], "shield-lock"))
        row.title.setFont(surface.sized(1.02, 600))
        return row


class Window(SecurityPage):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(ui.names.name("security"))
        self.resize(860, 860)

    def changeEvent(self, event):
        # Look again when the user comes back, for example after plugging something in.
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow() and self.report:
            self.refresh()
        super().changeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    surface.tell_when_the_disk_is_full()
    app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)      # its text is English
    app.setApplicationName("valcon-security")
    app.setDesktopFileName("valcon-security")
    app.setWindowIcon(QIcon.fromTheme("valcon-security"))
    window = Window()
    window.show()
    sys.exit(app.exec())
