"""Screenshots and recordings that are taken on a client's desktop belong to that client.

Spectacle saves all of them in the user's own folders. While a workspace is open, this moves each new one
to the client's folder, if the client's desktop is the one in front at that moment. A link stays behind
until the workspace closes, so that Annotate and Open in Spectacle's message still find the picture.
"""
import gettext
import hashlib
import subprocess
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QStandardPaths, QTimer, QUrl, Signal

# Spectacle's own rules, from its spectacle.kcfg: the group, the folder that it goes into, and its name in English.
PLACES = (("ImageSave", "imageSaveLocation", "translatedScreenshotsFolder", QStandardPaths.StandardLocation.PicturesLocation, "Screenshots"),
          ("VideoSave", "videoSaveLocation", "translatedScreencastsFolder", QStandardPaths.StandardLocation.MoviesLocation, "Screencasts"))
KINDS = {".png", ".jpg", ".jpeg", ".webp", ".avif", ".jxl", ".bmp", ".tif", ".tiff", ".gif", ".webm", ".mp4"}


def setting(group, key):
    try:
        return subprocess.run(["kreadconfig6", "--file", "spectaclerc", "--group", group, "--key", key],
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def folders():
    """Where Spectacle saves pictures and recordings."""
    words = gettext.translation("spectacle", "/usr/share/locale", fallback=True)
    for group, place, name, parent, english in PLACES:
        if chosen := setting(group, place):
            yield Path(QUrl(chosen).toLocalFile() or chosen)
        else:
            yield Path(QStandardPaths.writableLocation(parent), setting(group, name) or words.pgettext("translatable folder name", english))


class Shots(QObject):
    """Files new pictures with a client as long as it lives. here() says if the client's desktop is in front."""

    filed = Signal(str)     # the new path
    failed = Signal(str)    # why a picture stayed where it was

    def __init__(self, space, here, parent=None, places=None):
        super().__init__(parent)
        self.space, self.here = space, here
        self.known, self.growing = {}, {}
        self.shelf = space.folder / "screenshots"
        self.watcher = QFileSystemWatcher(self)
        for folder in places or folders():
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
            self.known[folder] = self.look(folder)
            self.unlink(folder)     # left from a crash
            self.watcher.addPath(str(folder))
        self.watcher.directoryChanged.connect(self.changed)
        self.timer = QTimer(self, singleShot=True, interval=400)
        self.timer.timeout.connect(self.settle)

    @staticmethod
    def look(folder):
        try:
            return {p for p in folder.iterdir() if p.suffix.lower() in KINDS and p.is_file() and not p.is_symlink()}
        except OSError:
            return set()

    def unlink(self, folder):
        for path in folder.iterdir():
            if path.is_symlink() and path.readlink().parent == self.shelf:
                path.unlink()

    def close(self):
        self.settle(last=True)
        for folder in self.known:
            self.unlink(folder)
        self.deleteLater()

    def changed(self, folder):
        folder = Path(folder)
        now = self.look(folder)
        new, self.known[folder] = now - self.known[folder], now
        if new and self.here():     # asked at once: a moment later the user may be somewhere else
            self.growing |= dict.fromkeys(new, -1)
            self.timer.start()

    def settle(self, last=False):
        """Move what is complete. A picture or recording that still grows waits for the next look, unless this is the last one."""
        for path, before in list(self.growing.items()):
            try:
                size = path.stat().st_size
                if size and size == before or last:
                    del self.growing[path]
                    self.filed.emit(str(self.file(path)))
                else:
                    self.growing[path] = size
            except FileNotFoundError:   # deleted, or renamed when it was complete
                self.growing.pop(path, None)
            except OSError as error:
                self.growing.pop(path, None)
                self.failed.emit(f"{path.name} is still in {path.parent}: {error.strerror}")
        if self.growing and not last:
            self.timer.start()

    def file(self, path):
        self.shelf.mkdir(mode=0o700, exist_ok=True)
        n, target = 1, self.shelf / path.name
        while target.exists():
            n += 1
            target = self.shelf / f"{path.stem}-{n}{path.suffix}"
        path.rename(target)
        path.symlink_to(target)
        self.known[path.parent].discard(path)   # the next one can get the same name before Qt speaks up
        with open(target, "rb") as f:
            self.space.log("screenshot filed", file=target.name, sha256=hashlib.file_digest(f, "sha256").hexdigest())
        return target
