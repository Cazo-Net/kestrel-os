"""The steps to a free VPN. The account and the file are the user's own; nothing is asked or sent from here."""
import os
import pathlib
import re
import stat
import time

from PySide6.QtCore import QStandardPaths, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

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
    def __init__(self, parent, text):
        super().__init__(parent)
        self.setWindowTitle("Get a free VPN")
        self.setMinimumWidth(520)
        self.path = None
        self.folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        self.since = time.time() - 1
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(12)
        box.addWidget(text("Proton VPN's free plan", 1.3, True))
        box.addWidget(text("It has no data limit and works on one device at a time. Proton picks the country. "
                           "Proton runs it, not Valcon, and its rules apply."))
        self.account, self.download = QPushButton("Open Proton's free plan"), QPushButton("Open the download page")
        for number, (words, button, address) in enumerate((
                ("Make a free account. Proton shows paid plans as well: choose the free one.", self.account, ACCOUNT),
                ("Sign in, find “WireGuard configuration”, choose Linux, then Create and Download.", self.download, FILES)), 1):
            row = QHBoxLayout()
            row.addWidget(text(f"{number}. {words}"), 1)
            row.addWidget(button)
            box.addLayout(row)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _=False, a=address: QDesktopServices.openUrl(QUrl(a)))
        self.found: QLabel = text("")
        box.addWidget(self.found)
        row = QHBoxLayout()
        self.other, cancel, self.add = QPushButton("Choose the file…"), QPushButton("Cancel"), QPushButton("Add and turn on")
        self.other.setAutoDefault(False)
        cancel.setAutoDefault(False)
        self.add.setDefault(True)
        self.other.clicked.connect(self.choose)
        cancel.clicked.connect(self.reject)
        self.add.clicked.connect(self.accept)
        row.addWidget(self.other)
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(self.add)
        box.addLayout(row)
        box.addWidget(text("The file works for a year. After that, extend it on the same page."))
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
