"""The Client mode window: choose a client, then open programs in that client's sealed workspace."""
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QSize, QSocketNotifier, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFileDialog, QFormLayout, QLayout, QLineEdit, QListWidgetItem, QMainWindow, QStackedWidget

from valcon_ai.cli import HOME, create
from valcon_ai.scope import Scope, ScopeError
from valcon_ai.text import clean, line
from valcon_apps import ui

from .gallery import Gallery, Reader
from .sealed import Desk, Sealed, burp, forget_clipboard
from .shots import Shots
from .space import FIELDS, Busy

PROGRAMS = (("terminal", "Terminal", "utilities-terminal"), ("browser", "Browser", "firefox-esr"), ("files", "Files", "system-file-manager"))
VAULT = Path("/usr/share/applications/valcon-vault.desktop")
SEALED = ("Programs in the sealed workspace see this client's files and no others. They use the same network, and nothing there checks "
          "that a target is approved. The files are kept when you close it, and only disk encryption protects them on this computer.")


def testers():
    """Programs for testing web applications by hand that are on this computer. They run in the sealed workspace."""
    if Path("/usr/bin/zaproxy").exists():
        yield "zap", "ZAP", "/opt/zaproxy/zap.ico"
    if found := burp():
        yield "burp", "Burp Suite", str(found[2] or "applications-internet")


def outside(space):
    """Valcon's own programs for this client. They run outside the seal, and keep their own checks and approvals."""
    found = []
    if Path("/usr/bin/valcon-recon").exists():
        found.append(("Recon", "valcon-recon", ["valcon-recon", str(space.folder)]))
    if Path("/usr/bin/valcon-ai").exists():
        found.append(("Assistant", "valcon-ai", ["valcon-ai", "window", str(space.folder)]))
    if VAULT.is_file() and "X-Valcon-Folder=true" in VAULT.read_text().splitlines():
        found.append(("Vault", "valcon-vault", ["valcon-vault", "--folder", str(space.folder / "vaults"), "--title", space.short]))
    return found


class Window(ui.ThemeWatch, QMainWindow):
    def __init__(self, folder=None):
        super().__init__()
        self.space = self.desk = self.shots = self.reader = self.gallery = None
        self.watches = []
        self.setWindowTitle("Client mode")
        self.resize(560, 520)
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)
        self.pages.addWidget(self.make_list())
        self.pages.addWidget(self.make_form())
        self.inside = ui.box(margins=24, gap=14)
        self.pages.addWidget(ui.page(self.inside))
        self.fill()
        if folder:
            self.open(folder)

    # Choosing a client

    def make_list(self):
        self.clients = ui.rows()
        self.clients.itemActivated.connect(lambda item: self.open(item.data(Qt.ItemDataRole.UserRole)))
        self.clients.itemClicked.connect(lambda item: self.open(item.data(Qt.ItemDataRole.UserRole)))
        return ui.page(ui.label("Client mode", "title"),
                       ui.label("Choose a client. A sealed workspace opens, with a terminal, browser and files that belong to this client only.",
                                muted=True),
                       self.clients, ui.button("New client", self.new, "list-add"), margins=24, gap=12)

    def make_form(self):
        self.fields = [QLineEdit() for _ in FIELDS]
        form = QFormLayout()
        for field, (name, hint) in zip(self.fields, FIELDS):
            field.setPlaceholderText(hint)
            form.addRow(name, field)
        self.wrong = ui.label("", "strong")
        self.wrong.hide()
        return ui.page(ui.label("New client", "title"),
                       ui.label("Enter only what the client has approved in writing. Recon and the assistant refuse everything else.", muted=True),
                       form, self.wrong, 1,
                       ui.box(1, ui.button("Cancel", self.fill), ui.button("Open workspace", self.create, main=True), across=True),
                       margins=24, gap=12)

    def fill(self):
        self.clients.clear()
        found = sorted(HOME.glob("*/scope.toml"), key=lambda p: p.stat().st_mtime, reverse=True) if HOME.is_dir() else []
        for path in found:
            try:
                scope = Scope.load(path)
                name, note = scope.client, ", ".join(scope.targets)
            except (ScopeError, OSError):
                name, note = path.parent.name, "Its scope file cannot be read"
            item = QListWidgetItem(QIcon.fromTheme("folder"), line(name, 60))
            item.setData(ui.Rows.NOTE, line(note, 120))
            item.setData(Qt.ItemDataRole.UserRole, str(path.parent))
            self.clients.addItem(item)
        self.pages.setCurrentIndex(0 if found else 1)

    def new(self):
        self.wrong.hide()
        self.pages.setCurrentIndex(1)
        self.fields[0].setFocus()

    def create(self):
        try:
            folder = create(*(f.text() for f in self.fields)).folder
        except (ScopeError, OSError) as e:
            self.wrong.setText(clean(str(e)))
            self.wrong.show()
            return
        self.open(folder)

    # The workspace

    def open(self, folder):
        space = None
        try:
            space = Sealed(folder)
            space.open()
        except (ScopeError, OSError, Busy) as e:
            if space:
                space.close()
            self.fill()
            ui.tell(self, "The workspace was not opened", clean(str(e)))
            return
        self.space = space
        # Ready to read once the workspace or its screen has ended, so nothing needs to look at them from time to time.
        for p in (space.process, space.screen):
            watch = QSocketNotifier(os.pidfd_open(p.pid), QSocketNotifier.Type.Read, self)
            watch.activated.connect(self.ended)
            self.watches.append(watch)
        self.desk = Desk(space.short)
        self.shots = Shots(space, self.desk.in_front, self)
        self.shots.filed.connect(self.filed)
        self.shots.failed.connect(lambda why: ui.tell(self, "The screenshot was not filed with the client", clean(why)))
        self.reader = Reader(space.folder, self)
        self.reader.refresh()
        self.setWindowTitle(f"{space.short} - Client mode")
        self.show_inside()
        self.move_here()

    def move_here(self):
        """Bring this window to the current desktop: it appears on the one where it is shown again."""
        if self.isVisible():
            self.hide()
            self.show()

    def show_inside(self):
        ui.clear(self.inside)
        scope = self.space.scope
        try:
            scope.check_open()
            state = f"Testing is approved until {scope.end}" if scope.end else "Testing is approved, with no end date"
        except ScopeError as e:
            state = line(e)[:1].upper() + line(e)[1:]
        programs, more = ([self.big(name, icon, lambda n=key: self.start(n)) for key, name, icon in some] for some in (PROGRAMS, testers()))
        own = [self.big(name, icon, lambda a=argv: self.launch(a)) for name, icon, argv in outside(self.space)]
        for part in (ui.label(line(scope.client, 60), "title"),
                     ui.Card(ui.label(state, "strong"), ui.label("Approved: " + line(", ".join(scope.targets), 300), muted=True),
                             *([ui.label("Not: " + line(", ".join(scope.exclude), 300), muted=True)] if scope.exclude else [])),
                     ui.label("In the sealed workspace", "strong"), ui.box(*programs, across=True),
                     *([ui.box(*more, across=True)] if more else [])):
            self.inside.addLayout(part) if isinstance(part, QLayout) else self.inside.addWidget(part)
        if own:
            self.inside.addWidget(ui.label("Valcon's own programs, for this client", "strong"))
            self.inside.addLayout(ui.box(*own, across=True))
        self.inside.addWidget(ui.label(SEALED, "note"))
        self.inside.addStretch(1)
        self.pictures = ui.button("Screenshots", self.show_shots, "folder-pictures", tip="Those that you take on this desktop, with a search for the text in them")
        self.inside.addLayout(ui.box(ui.button("Add files", self.add, "document-open", tip="Copy files of yours into the workspace"), self.pictures, 1,
                                     ui.button("Close workspace", self.close_space, "window-close"), across=True))
        self.pages.setCurrentIndex(2)
        self.resize(self.width(), max(self.height(), self.pages.currentWidget().heightForWidth(self.width())))   # or its text is cut off
        programs[0].setFocus()

    @staticmethod
    def big(name, icon, action):
        b = ui.button(name, action, icon)
        b.setIconSize(QSize(24, 24))
        b.setMinimumHeight(48)
        return b

    def start(self, program):
        try:
            self.space.start(program)
        except OSError:
            self.ended()

    def launch(self, argv):
        try:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            ui.tell(self, "It did not start", clean(str(e)))

    def add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Copy files into the workspace", str(Path.home()))
        if not paths:
            return
        try:
            self.space.add(paths)
        except OSError as e:
            ui.tell(self, "The files were not all copied", clean(str(e)))
            return
        self.statusBar().showMessage("Copied. In the workspace they are in client/inbox.", 10000)

    def filed(self, path):
        self.statusBar().showMessage(f"Filed with {self.space.short}: {Path(path).name}", 10000)
        self.gallery.fill() if self.gallery else self.reader.refresh()

    def show_shots(self):
        (self.space.folder / "screenshots").mkdir(mode=0o700, exist_ok=True)
        if not self.gallery:
            self.gallery = Gallery(self.reader, self.space.short, self.launch)
        self.gallery.fill()
        ui.to_front(self.gallery)

    def ended(self):
        """The workspace stopped by itself."""
        if self.space:
            self.finish()
            ui.tell(self, "The workspace has ended", "Its programs are closed. The files are kept, and you can open it again.")

    def finish(self):
        for watch in self.watches:
            watch.setEnabled(False)
            os.close(watch.socket())
            watch.deleteLater()
        self.watches = []
        self.shots.close()
        self.reader.close()
        if self.gallery:
            self.gallery.close()
            self.gallery.deleteLater()
        self.space.close()
        self.desk.close()
        forget_clipboard()
        self.space = self.desk = self.shots = self.reader = self.gallery = None
        self.setWindowTitle("Client mode")
        self.fill()
        self.move_here()

    def close_space(self):
        if not ui.ask(self, "Close the workspace?", "Its programs close, and text that is not saved in them is lost. "
                      "The clipboard and its history are cleared. The client's files are kept.", "Close workspace", danger=True):
            return False
        if self.space:   # it can end while the question is open
            self.finish()
        return True

    def closeEvent(self, event):
        if self.space and not self.close_space():
            event.ignore()
            return
        event.accept()


def main():
    folder = None
    if len(sys.argv) > 1:
        folder = next((f for f in (Path(sys.argv[1]), HOME / sys.argv[1]) if (f / "scope.toml").is_file()), None)
        if not folder:
            sys.exit(f"valcon-client: there is no client folder {sys.argv[1]!r}")
    ui.start("valcon-client", "Client mode", lambda: Window(folder))
