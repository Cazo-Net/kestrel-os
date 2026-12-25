"""The Privacy window. It shows what state.py finds and calls /usr/bin/valcon-privacy to change it."""
import threading

import vpn  # before Qt, so that both use the same GLib main loop
import state
import sys

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QFileDialog, QInputDialog, QMessageBox, QProgressBar, QVBoxLayout, QWidget

sys.path.append("/usr/lib/valcon-apps")
from valcon_apps import ui  # noqa: E402
from valcon_apps.ui import surface  # noqa: E402

TOOL = "/usr/bin/valcon-privacy"


class Window(ui.ThemeWatch, QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(ui.names.name("privacy"))
        self.resize(820, 860)
        self.job = None
        self.next = None  # what to run when the job has worked
        self.switch = None
        self.button = ui.button("Turn on", self.toggle, main=True)
        self.button.setMinimumWidth(120)
        self.page = ui.Opening("tunnel", "", "", self.routes(), ui.label("VPN", "heading"), self.vpn_part(),
                               ui.label("Private browser", "heading"), self.browser_part(),
                               ui.label("Neither makes you anonymous. The VPN's owner can see where your traffic goes, and web sites can still "
                                        "recognize you, for example when you sign in.", "note"), actions=[self.button])
        self.title, self.detail = self.page.title, self.page.note
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.page)
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def routes(self):
        """The three ways out of this computer, and where each one leads."""
        self.rows = {}
        tiles = surface.Flow(170, most=3)
        for kind, name, icon in (("IPv4", "Internet (IPv4)", "world"), ("IPv6", "Internet (IPv6)", "world"), ("DNS", "Name lookups (DNS)", "search")):
            self.rows[kind] = tile = surface.Tile(icon, name)
            tile.setFocusPolicy(Qt.FocusPolicy.NoFocus)     # it only shows something
            tile.setCursor(Qt.CursorShape.ArrowCursor)
            tile.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            tiles.add(tile)
        return tiles

    def vpn_part(self):
        self.choice = QComboBox()
        self.choice.setMinimumWidth(180)
        self.choice.activated.connect(self.chosen)
        self.choice.setAccessibleDescription("VPN")
        self.add, self.remove = ui.button("Add a VPN…", self.add_file), ui.button("Remove", self.remove_vpn)
        self.free = ui.button("Get a free VPN…", self.get_free)
        self.block = surface.Switch("Block everything outside the VPN")
        self.block.chosen.connect(lambda on: self.run("block", "on" if on else "off"))
        file = surface.Row("Your VPN", "Use the WireGuard or OpenVPN file that your provider or your client gave you. If you have none, get a free one.", icon="key")
        file.lines.insertLayout(3, ui.box(self.choice, self.add, self.free, self.remove, 1, across=True, margins=(0, 10, 0, 0)))
        return surface.Rows(file, surface.Row("Block everything outside the VPN", "If the VPN drops, you have no internet until it is back. Printers "
                                              "and other devices on your network are blocked too.", self.block, "hand-stop"),
                            surface.Row("Sign in to a network", "Hotels, trains and cafés often want that first. Their page opens in a window of its own, "
                                        "and a VPN or the block rests until you are online.",
                                        ui.button("Sign in…", lambda: QProcess.startDetached(TOOL, ["signin"])), "wifi"),
                            surface.Row("Scans use the VPN as well", "Tell your client the VPN's address before you test through it.", icon="radar-2"))

    def browser_part(self):
        return surface.Rows(surface.Row(
            "The web through Tor", "A separate browser that forgets everything when you close it. Only this browser uses Tor. Your scans and other "
            "programs don't.", ui.button("Open private browser", lambda: QProcess.startDetached(TOOL, ["browse"])), "eye-off"))

    def refresh(self):
        try:
            self.switch = self.switch or vpn.Switch()
            now, known = state.read(self.switch), self.switch.all()
        except vpn.Problem as e:
            self.title.setText("Unknown")
            self.detail.setText(str(e))
            for w in (self.button, self.choice, self.block, self.add, self.free, self.remove):   # each of them needs an answer first
                w.setEnabled(False)
            return
        self.now = now
        off = now["state"] == "off"
        self.title.setText(now["title"])
        self.detail.setText(now["detail"])
        self.block.setChecked(now["block"] != "off")
        for kind, tile in self.rows.items():
            where = now["routes"][kind]
            tile.say("Blocked" if where == "outside" and now["block"] == "on" else
                     "Encrypted" if kind == "DNS" and now.get("names") and where == "outside" else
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
        if not path:
            return
        try:
            asks = vpn.asks_name(connection := vpn.load(path))
        except vpn.Problem:
            asks = False   # the command says what is wrong
        if asks:
            login, going = QInputDialog.getText(self, "Add a VPN", "Your user name for this VPN. It asks for the password when you turn it on.")
            if going and login.strip():
                self.run("import", path, connection.get_id() or "VPN", login.strip())
        else:
            self.run("import", path)

    def get_free(self):
        from free import NAME, FreeVpn
        steps = FreeVpn(self)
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
        box = QMessageBox(QMessageBox.Icon.Question, "Remove this VPN?", f"“{name}” and its keys are removed from this computer. "
                          "Keep the original file if you need it again.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        box.setTextFormat(Qt.TextFormat.PlainText)     # the name is that of a file from someone else
        if box.exec() == QMessageBox.StandardButton.Yes:
            self.run("remove", self.choice.currentData())

    def run(self, *args):
        if self.job:   # one at a time
            self.refresh()
            return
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
            box = QMessageBox(QMessageBox.Icon.Warning, self.windowTitle(), "That did not work.", parent=self)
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
        self.setFixedWidth(560)
        self.bar = QProgressBar()
        page = ui.Opening("tunnel", "Connecting to Tor", "This can take a minute.", self.bar, ui.box(1, ui.button("Cancel", self.close), across=True),
                          least=200, most=220)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)
        self.resize(560, 360)

    def closeEvent(self, event):
        self.session.stopped.set()


def application(name, icon):
    app = QApplication(["valcon-privacy"])
    surface.tell_when_the_disk_is_full()
    app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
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


def sign_in():
    """Ask before the protection rests, open the page, and say how it went."""
    import signin
    app = application("valcon-signin", "valcon-privacy")
    app.setQuitOnLastWindowClosed(False)

    def box(icon, title, words):
        found = QMessageBox(icon, "Sign in to a network", title)
        found.setTextFormat(Qt.TextFormat.PlainText)
        found.setInformativeText(words)
        return found
    if what := signin.in_the_way():
        ask = box(QMessageBox.Icon.Warning, f"Your {what} will be off until you are signed in.",
                  "Until then, other programs on this computer can reach the internet without it. It comes back as soon as you are online, "
                  "when you close the page, or after ten minutes.")
        go = ask.addButton("Sign in", QMessageBox.ButtonRole.AcceptRole)
        ask.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        ask.exec()
        if ask.clickedButton() is not go:
            return 1
    job = QProcess()

    def ended(code, _status):
        error = bytes(job.readAllStandardError()).decode(errors="replace").strip()
        if code:
            box(QMessageBox.Icon.Information, "Not everything worked." if error else "There is no internet yet.", error.splitlines()[-1] if error else
                "The network has not let this computer in. Open the page again, or ask the people who run the network.").exec()
        app.exit(code)
    job.finished.connect(ended)
    job.start(TOOL, ["signin", "--go"])
    return app.exec()


def main():
    app = application("valcon-privacy", "valcon-privacy")
    window = Window()
    window.show()
    return app.exec()
