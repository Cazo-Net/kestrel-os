"""The window: choose the Windows disk, choose what to bring, and watch it come."""
import json
import os
from pathlib import Path

from PySide6.QtCore import QLocale, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import QCheckBox, QFileDialog, QLineEdit, QMainWindow, QProgressBar, QStackedWidget

from valcon_apps import ui
from valcon_apps.job import Job
from valcon_apps.ui import box, button, label

from . import disk, files, firefox

WORKER = ["/usr/bin/valcon-move"]
ICONS = {"Documents": "folder-documents", "Pictures": "folder-pictures", "Desktop": "user-desktop", "Downloads": "folder-download", "Music": "folder-music",
         "Videos": "folder-videos", "OneDrive": "folder-cloud"}


def size(n):
    return QLocale().formattedDataSize(int(n), 1, QLocale.DataSizeFormat.DataSizeTraditionalFormat)


def many(n, one, more):
    return f"{QLocale().toString(n)} {one if n == 1 else more}"


class Opening(QThread):
    """Opens a disk, which can wait for a password."""
    ended = Signal(str, str, str)  # the folder, the opened partition, or what went wrong

    def __init__(self, parent, found, key=""):
        super().__init__(parent)
        self.found, self.key = found, key

    def run(self):
        path = self.found["path"]
        try:
            if self.found["locked"]:
                path = disk.unlock(path, self.key)
            self.ended.emit(disk.mount(path), path, "")
        except (disk.DiskError, OSError) as e:
            unlocked = path != self.found["path"]
            if unlocked:
                disk.close(path, self.found["path"])
            self.ended.emit("", "", str(e) if not unlocked else f"The key is right. {e}")


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Move from Windows")
        self.resize(860, 660)
        self.setMinimumSize(520, 440)
        self.job, self.opening, self.opened, self.user, self.seen, self.leaving = None, None, [], "", {}, False
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self.start()

    # The pages.

    def show_page(self, title, text, *parts, below=(), picture=""):
        """With a picture of light, the title and the text stand in a large card."""
        if picture:
            area = ui.Opening(picture, title, text, *parts, wide=860)
        else:
            inner = ui.page(label(title, "title"), label(text, muted=True), *parts, 1, margins=(28, 24, 28, 16), gap=12)
            inner.setMaximumWidth(860)
            area = ui.Scroll(ui.page(1, inner, 1, across=True))
            area.widget().layout().setStretch(1, 1000)
        page = ui.page(area, box(*below, across=True, margins=(28, 0, 28, 20)) if below else 0, gap=0)
        old = self.stack.currentWidget()
        self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        if old:
            self.stack.removeWidget(old)
            old.deleteLater()

    def start(self, problem=""):
        cards = []
        for d in disk.candidates():
            about = " · ".join(t for t in (ui.plain(d["model"], 60), size(d["size"]), "locked with BitLocker" if d["locked"] else "") if t)
            cards.append(ui.Card(box(label(ui.plain(d["name"], 60), "strong", wrap=False), label(about, "note", wrap=False), gap=2), 1,
                                 button("Open", lambda d=d: self.open(d), main=not cards), across=True))
        text = "Your files and bookmarks from Windows are copied. Windows and everything on its disk stay as they are."
        if not cards:
            cards.append(ui.Card(label("No disk with Windows was found", "strong"),
                                 label("Connect the disk, or a USB disk with a copy of your files, and look again. You can also choose a folder, such as an old backup.")))
        if problem:
            cards.insert(0, self.warn(problem))
        self.show_page("Bring your things along.", text, *cards, picture="glide", below=(button("Look again", self.start, "view-refresh"), 1, button("Choose a folder…", self.choose, "folder-open")))

    @staticmethod
    def warn(text):
        words = label(text)
        colors = words.palette()
        colors.setColor(words.foregroundRole(), ui.warning())
        words.setPalette(colors)
        return words

    def open(self, found):
        if found["mount"]:
            self.choose_person(found["mount"])
        elif found["locked"]:
            self.ask_key(found)
        else:
            self.begin_opening(found)

    def ask_key(self, found, problem=""):
        key = QLineEdit()
        key.setPlaceholderText("Password, or recovery key with 48 digits")
        key.setAccessibleName("BitLocker password or recovery key")
        key.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        go = button("Open", lambda: key.text().strip() and self.begin_opening(found, key.text()), main=True)
        key.returnPressed.connect(go.click)
        self.show_page("This disk is locked with BitLocker", "Windows often turns BitLocker on by itself. The recovery key is then in your Microsoft account, "
                       "at account.microsoft.com/devices/recoverykey. Valcon uses it once and doesn't keep it.",
                       *([self.warn(problem)] if problem else []), key, below=(button("Back", self.start), 1, go))
        key.setFocus()

    def begin_opening(self, found, key=""):
        self.wait("Opening the disk", "It is opened so that nothing on it can change. Valcon may ask for your password.")
        self.opening = Opening(self, found, key)

        def ended(folder, path, problem):
            if folder:
                self.opened.append((path, found["path"] if found["locked"] else ""))
            if folder:
                self.choose_person(folder)
            elif found["locked"]:
                self.ask_key(found, problem)
            else:
                self.start(problem)
        self.opening.ended.connect(ended)
        self.opening.start()

    def wait(self, title, text, *below):
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        self.show_page(title, text, bar, below=below)

    def choose(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose a copy of Windows, or of someone's folder there", "/")
        if folder:
            self.choose_person(folder)

    def choose_person(self, folder):
        people = disk.people(folder)
        if not people and any(os.path.isdir(Path(folder) / name) for name, _k in files.KINDS):
            people = [Path(folder)]
        if not people:
            self.start("There are no folders of a Windows user in this place.")
        elif len(people) == 1:
            self.look(str(people[0]))
        else:
            self.show_page("Whose files?", "This Windows has more than one user.", *(
                ui.Card(label(ui.plain(p.name, 60), "strong"), 1, button("Choose", lambda p=p: self.look(str(p))), across=True) for p in people),
                below=(button("Back", self.start), 1))

    def look(self, user):
        self.user = user
        self.wait("Looking at what is there", "This can take a few minutes on a full disk.", button("Cancel", self.stop), 1)
        self.work("look", {"user": user}, self.show_choice)

    def show_choice(self, seen):
        self.seen = seen
        self.boxes, self.marks = {}, {}
        rows = []
        for name, k in seen["kinds"].items():
            self.boxes[name] = tick = QCheckBox(name)
            tick.setIcon(QIcon.fromTheme(ICONS[name]))
            tick.setChecked(bool(k["count"]))
            tick.setEnabled(bool(k["count"]))
            tick.toggled.connect(self.add_up)
            note = f"{many(k['count'], 'file', 'files')}, {size(k['size'])}"
            if k["linked"]:
                note += f". {many(k['linked'], 'more is', 'more are')} only in OneDrive or a link"
            rows.append(box(tick, 1, label(note, "note", wrap=False), across=True))
        for name, count in seen["bookmarks"].items():
            self.marks[name] = tick = QCheckBox("Bookmarks from " + name.removesuffix(" on Windows"))
            tick.setIcon(QIcon.fromTheme("bookmarks"))
            tick.setChecked(True)
            tick.toggled.connect(self.add_up)
            rows.append(box(tick, 1, label(many(count, "bookmark", "bookmarks"), "note", wrap=False), across=True))
        if not rows:
            self.start("This user has no files or bookmarks to bring.")
            return
        self.sum = label("", "note")
        self.go = button("Bring them over", self.bring, main=True)
        self.show_page("What should come along?", "Files go into the folders with the same name here. A file that is there already stays, and the other one gets a number.",
                       ui.Card(*rows, gap=12), label("Saved passwords stay behind, because Windows locks them to itself. Sign in to your browser's sync, or "
                                                     "export them there and import the file in Firefox.", "note"),
                       below=(button("Back", self.start), 1, self.sum, self.go))
        self.add_up()

    def add_up(self):
        need = sum(self.seen["kinds"][n]["size"] for n, b in self.boxes.items() if b.isChecked())
        fits = need <= self.seen["free"]
        some = any(b.isChecked() for b in (*self.boxes.values(), *self.marks.values()))
        self.go.setEnabled(fits and some)
        self.sum.setText(f"{size(need)} of {size(self.seen['free'])} free" if fits else f"{size(need)} don't fit: {size(self.seen['free'])} are free")

    def bring(self):
        kinds = [n for n, b in self.boxes.items() if b.isChecked()]
        marks = [n for n, b in self.marks.items() if b.isChecked()]
        while marks and firefox.running():
            if not ui.ask(self, "Close Firefox first", "Its bookmarks can only be added while it is closed. Close it, then go on.", "It is closed"):
                return
        need = sum(self.seen["kinds"][n]["size"] for n in kinds)
        bar, now = QProgressBar(), label("", muted=True)
        bar.setRange(0, 1000)
        self.show_page("Bringing your things over", "You can keep working in the meantime.", bar, now, below=(1, button("Stop", self.stop)))

        def stepped(name):
            now.setText(name)
            if name == "Bookmarks":
                bar.setRange(0, 0)
        self.work("copy", {"user": self.user, "kinds": kinds, "bookmarks": marks, "size": need}, self.show_end)
        self.job.stepped.connect(stepped)
        self.job.told.connect(lambda share, done: (bar.setValue(int(share * 1000)), now.setText(f"{size(done)} of {size(need)}")))

    def show_end(self, got):
        parts = [label(many(got["copied"], "file was", "files were") + " copied.", "strong")]
        if got["there"]:
            parts.append(label(many(got["there"], "file was", "files were") + " here already."))
        if got.get("bookmarks"):
            parts.append(label(many(got["bookmarks"], "bookmark is", "bookmarks are") + " in Firefox now, in the bookmarks bar."))
        elif got.get("bookmarks") == 0:
            parts.append(label("The bookmarks were in Firefox already."))
        if "firefox" in got:
            parts.append(self.warn("The bookmarks could not be added. Close Firefox and try again: the files are not copied twice."))
        if got["linked"]:
            parts.append(label(many(got["linked"], "file is", "files are") + " only in OneDrive or a link, so there was nothing to copy. Get them at onedrive.com."))
        if lost := len(got["failed"]) + got["unreadable"]:
            names = ", ".join(ui.plain(n, 60) for n in got["failed"][:5] if n)
            parts.append(self.warn(many(lost, "file or folder", "files or folders") + " could not be read" + (f": {names}" if names else "") + ("…" if lost > 5 else ".")))
        self.show_page("Your things are here.", "Windows still has all of them.", ui.Card(*parts), picture="strike", below=(
            button("Bring more", self.start), 1, button("Open my files", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path.home())))), button("Done", self.close, main=True)))

    # The work.

    def work(self, what, order, then):
        self.job = job = Job(self, [*WORKER, f"--{what}"], json.dumps(order))
        job.stopped, answer = False, {}

        def said(line):
            if line.startswith("@ "):
                answer.update(json.loads(line[2:]))

        def ended(_code):
            if self.leaving:
                self.close()
            elif job.stopped:
                self.start("You stopped it. What was copied so far is in your folders, and is not copied again." if what == "copy" else "")
            elif not answer or "error" in answer:
                self.start(answer.get("error") or "Something went wrong while reading the disk. Is it still connected?")
            else:
                then(answer)
        job.said.connect(said)
        job.ended.connect(ended)
        job.begin()

    def stop(self):
        if self.job and self.job.running():
            self.job.stopped = True
            self.job.terminate()

    def closeEvent(self, event):
        if self.job and self.job.running():
            event.ignore()
            if self.leaving or self.stack.currentWidget().isEnabled() and ui.ask(self, "Stop bringing your things over?", "What is copied already stays. You can go on later.", "Stop"):
                self.leaving = True
                if self.job.running():
                    self.stop()
                else:  # it ended during the question
                    QTimer.singleShot(0, self, self.close)
            return
        if self.opening:
            self.opening.wait(1000)
        self.hide()
        for path, locked in self.opened:  # here and now: what outlives the app may be ended with it
            disk.close(path, locked)
        event.accept()
