"""Pictures of apps in use. They are fetched only when the user looks at an app, and kept for two weeks.

A picture from the internet can be hostile, so a sandbox without files or network decodes it.
"""
import hashlib
import http.client
import os
import re
import time
import urllib.request

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from valcon_vault.picture import decode

from . import catalog

ALLOWED = re.compile(r"https://(dl\.flathub\.org/(media|repo/screenshots)|appstream\.debian\.org/media)/[\w./@%+~-]+")
LARGEST = 8 << 20
KEEP = 14 * 86400


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, _req, _fp, _code, _msg, _headers, newurl):
        if not ALLOWED.fullmatch(newurl):
            raise ValueError("The picture has moved to another site")
        return urllib.request.Request(newurl, headers=HEADERS)


HEADERS = {"User-Agent": "Valcon-Store"}


def fetch(url):
    """The file behind a picture's address, from the cache if it is there."""
    if not ALLOWED.fullmatch(url):
        raise ValueError("This is not a picture from Flathub or Debian")
    folder = catalog.CACHE / "pictures"
    path = folder / hashlib.sha256(url.encode()).hexdigest()
    try:
        return path.read_bytes()
    except OSError:
        pass
    with urllib.request.build_opener(Stay).open(urllib.request.Request(url, headers=HEADERS), timeout=15) as answer:
        data = answer.read(LARGEST + 1)
    if len(data) > LARGEST:
        raise ValueError("The picture is too large")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        new = path.with_name(f"{path.name}.{os.getpid()}")
        new.write_bytes(data)
        os.replace(new, path)
    except OSError:
        pass  # a full disk is no reason not to show it
    return data


def tidy():
    """Forget pictures that are older than two weeks."""
    try:
        for f in os.scandir(catalog.CACHE / "pictures"):
            if f.stat(follow_symlinks=False).st_mtime < time.time() - KEEP:
                os.unlink(f.path)
    except OSError:
        pass


class Task(QRunnable):
    def __init__(self, loader, ticket, number, url):
        super().__init__()
        self.loader, self.ticket, self.number, self.url = loader, ticket, number, url

    def run(self):
        picture = None
        if self.ticket == self.loader.ticket:  # nobody waits for the pictures of an app that was left
            try:
                w, h, pixels = decode(fetch(self.url))
                picture = QImage(pixels, w, h, w * 3, QImage.Format.Format_RGB888).copy()
            except (OSError, ValueError, http.client.HTTPException):
                pass
        try:
            self.loader.came.emit(self.ticket, self.number, picture)
        except RuntimeError:
            pass  # the window was closed meanwhile


class Loader(QObject):
    came = Signal(int, int, object)

    def __init__(self, parent, show):
        super().__init__(parent)
        self.ticket, self.pool = 0, QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.came.connect(lambda ticket, number, picture: ticket == self.ticket and show(number, picture))

    def load(self, urls):
        self.ticket += 1
        self.pool.clear()
        for number, url in enumerate(urls):
            self.pool.start(Task(self, self.ticket, number, url))

    def close(self):
        self.ticket += 1
        self.pool.clear()
