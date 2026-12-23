"""The steps to a free VPN. The account and the file are the user's own; nothing is asked or sent from here."""
import os
import pathlib
import re
import stat
import sys
import time

from PySide6.QtCore import QStandardPaths, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QFileDialog

sys.path.append("/usr/lib/valcon-apps")
from valcon_apps import ui  # noqa: E402

# Proton's sign-up address itself opens on the paid plans, so the first step starts at the free one.
ACCOUNT = "https://protonvpn.com/free-vpn"
FILES = "https://account.protonvpn.com/downloads#wireguard-configuration"
NAME = "Proton VPN"


def is_wireguard(path):
    """Whether this is an ordinary, small file that looks like a WireGuard one."""
    try:
        with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return False
            return bool(re.search(rb"^\s*\[Interface\]", f.read(65536), re.M | re.I))
    except OSError:
        return False


def newest(folder, since):
    """The WireGuard file that came into the folder last, if one came after that time."""
    found = []
    try:
        for path in pathlib.Path(folder).glob("*.conf"):
            changed = path.lstat().st_mtime
            if changed >= since:
                found.append((changed, path))
    except OSError:
        pass
    return next((path for _, path in sorted(found, reverse=True) if is_wireguard(path)), None)


class FreeVpn(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Get a free VPN")
        self.resize(620, 480)
        self.path = None
        self.folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        self.since = time.time() - 1

        def visit(address):
            return lambda: QDesktopServices.openUrl(QUrl(address))
        self.account = ui.button("Open Proton's free plan", visit(ACCOUNT))
        self.download = ui.button("Open the download page", visit(FILES))
        self.found = ui.label("", "strong")
        self.other, self.add = ui.button("Choose the file…", self.choose), ui.button("Add and turn on", self.accept, main=True)
        self.setLayout(ui.box(
            ui.label("Proton VPN's free plan", "title"),
            ui.label("It has no data limit and works on one device at a time. Proton picks the country. "
                     "Proton runs it, not Valcon, and its rules apply.", muted=True),
            ui.Card(ui.label("1. Make a free account", "strong"),
                    ui.label("Proton shows paid plans as well: choose the free one.", muted=True), ui.box(self.account, 1, across=True)),
            ui.Card(ui.label("2. Get your file", "strong"),
                    ui.label("Sign in, find “WireGuard configuration”, choose Linux, then Create and Download.", muted=True),
                    ui.box(self.download, 1, across=True)),
            ui.Card(self.found),
            ui.label("The file works for a year. After that, extend it on the same page.", "note"), 1,
            ui.box(self.other, 1, ui.button("Cancel", self.reject), self.add, across=True), margins=(28, 24, 28, 24), gap=12))
        self.timer = QTimer(self, interval=1000)
        self.timer.timeout.connect(self.look)
        self.timer.start()
        self.look()

    def show_file(self):
        self.found.setText(f"3. Ready to add: {self.path.name}" if self.path else
                           "3. Valcon sees the file here as soon as it is in your Downloads folder.")
        self.add.setEnabled(self.path is not None)

    def look(self):
        if path := newest(self.folder, self.since):
            self.path = path
        self.show_file()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose the file from Proton", self.folder, "WireGuard files (*.conf);;All files (*)")
        if path:
            self.timer.stop()  # keep what the user chose
            self.path = pathlib.Path(path)
            self.show_file()
