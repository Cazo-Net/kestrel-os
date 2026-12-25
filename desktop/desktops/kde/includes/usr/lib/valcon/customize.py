"""The window of Customize. valcon-desktop and valcon-terminal do the work; this only calls them."""
import dataclasses
import functools
import importlib.machinery
import importlib.util
import sys
import threading

from PySide6.QtCore import QEvent, QProcess, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QMessageBox, QStackedWidget, QVBoxLayout, QWidget)

import miniature
import valcon_names
from page import DESKTOP
from surface import Entry, tell_when_the_disk_is_full

WIDE = 1000     # the widest a page gets; longer rows are hard to read across


def module(tool):
    """One of the commands as a module, to ask it what is set."""
    loader = importlib.machinery.SourceFileLoader(tool.rpartition("/")[2].replace("-", "_"), tool)
    made = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(made)
    return made


class Window(QWidget):
    answered = Signal(object)

    def __init__(self, pages):
        super().__init__()
        self.setWindowTitle(valcon_names.name("customize"))
        self.resize(1160, 780)
        self.setMinimumSize(600, 320)   # two windows fit side by side on a small screen, and three as well
        self.desktop = module(DESKTOP)
        self.desktop.themes = functools.cache(self.desktop.themes)      # they are part of the system, and every page asks for them often
        self.asking = self.again = self.recolors = self.closed = False
        self.jobs, self.running = [], None
        self.backdrop = None, None
        self.answered.connect(self.show_answers)
        self.later = QTimer(self, singleShot=True, interval=1500)
        self.later.timeout.connect(self.ask)

        self.kinds = {kind.name: kind for kind in pages}
        self.pages, self.shown, self.narrow = {}, None, False
        self.menu = QListWidget()
        self.menu.setItemDelegate(Entry(self.menu))
        self.menu.setMouseTracking(True)
        self.menu.viewport().setAutoFillBackground(False)
        self.menu.viewport().setBackgroundRole(QPalette.ColorRole.Window)     # for the strip behind the scroll bar
        self.menu.setFrameShape(QFrame.Shape.NoFrame)
        self.menu.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.menu.setAccessibleName("Pages")
        for kind in pages:
            item = QListWidgetItem(kind.title)
            item.setData(Qt.ItemDataRole.UserRole, kind.icon)
            item.setToolTip(kind.title)
            self.menu.addItem(item)
        self.stack = QStackedWidget()
        self.state = dict.fromkeys(self.questions())    # what is set now. None is what could not be read.
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        whole = QHBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        side = QVBoxLayout()
        side.setContentsMargins(0, 12, 0, 12)
        side.addWidget(self.menu)
        whole.addLayout(side)
        whole.addWidget(line)
        whole.addWidget(self.stack, 1)
        self.menu.currentRowChanged.connect(lambda number: self.show_page(pages[number].name))

    # Pages

    def page(self, name):
        """A page, built when it is first needed."""
        if name not in self.pages:
            page = self.pages[name] = self.kinds[name](self)
            page.set_edge(self.edge())
            self.stack.addWidget(page.area)
        return self.pages[name]

    def open(self, name):
        self.menu.setCurrentRow(list(self.kinds).index(name) if name in self.kinds else 0)

    def show_page(self, name):
        page, self.shown = self.page(name), name
        self.stack.setCurrentWidget(page.area)
        self.show_state()
        if page.questions():
            self.ask()

    def open_page(self):
        return self.pages.get(self.shown)

    def edge(self):
        """The free room at both sides of a page, so that it stays in the middle of a wide window."""
        return max(18 if self.narrow else 32, (self.width() - (61 if self.narrow else 237) - WIDE) // 2)

    def resizeEvent(self, event):
        """In a narrow window, as in half of a small screen, the list shows only its icons."""
        super().resizeEvent(event)
        self.narrow = self.width() < 800
        self.menu.setFixedWidth(60 if self.narrow else 236)
        for page in self.pages.values():
            page.set_edge(self.edge())

    # What is set now

    def questions(self):
        page = self.open_page()
        return self.desktop.CURRENT | {"theme": self.desktop.current_theme, "wallpaper": self.desktop.wallpaper} | (page.questions() if page else {})

    def ask(self):
        """Read everything at once and beside the window: the desktop answers slowly while it starts again."""
        if self.asking or self.running:
            self.again = True
            return
        self.asking, self.again = True, False
        threading.Thread(target=self.collect, daemon=True).start()

    def collect(self):
        questions, state = self.questions(), {}

        def answer(name):
            try:
                state[name] = questions[name]()
            except (Exception, SystemExit):
                state[name] = None
        workers = [threading.Thread(target=answer, args=(name,), daemon=True) for name in questions]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        try:
            self.answered.emit(state)
        except RuntimeError:
            pass    # the window was closed meanwhile

    def show_answers(self, state):
        self.asking = False
        if self.running or self.jobs:
            self.again = True   # it was read before the last change
            return
        self.state, self.recolors = state, False
        self.show_state()
        if self.again:
            self.ask()

    def show_state(self):
        page = self.open_page()
        if page:
            page.show_state(self.state)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.ask()          # the commands may have been used in the meantime
        elif event.type() == QEvent.Type.PaletteChange and self.isVisible():
            self.show_state()
            self.later.start()  # a shortcut may have changed the theme; its other parts follow the colors

    # Changes

    def set(self, name, value):
        """Show a change at once, and make it."""
        self.state[name] = value
        self.recolors = self.recolors or name in ("theme", "accent")
        self.show_state()
        self.change(DESKTOP, name, str(value))

    def change(self, *job):
        """Queue a command that sets a value. One that still waits to set the same is out of date."""
        self.jobs = [old for old in self.jobs if old[:-1] != job[:-1]]
        self.run(*job)

    def run(self, *job):
        """Queue a command, so that quick changes run in order."""
        self.jobs.append(job)
        self.start_next()

    def start_next(self):
        if self.running or not self.jobs:
            return
        self.running = QProcess(self)
        self.running.finished.connect(self.finished)
        self.running.errorOccurred.connect(lambda what: what == QProcess.ProcessError.FailedToStart and self.finished(1, None))
        tool, *words = self.jobs.pop(0)
        self.running.start(tool, words)

    def finished(self, code, _status):
        said = bytes(self.running.readAllStandardError()).decode(errors="replace").strip()
        self.running.deleteLater()
        self.running = None
        if self.jobs:
            self.start_next()
        elif not self.closed:
            self.ask()
        if code:
            QMessageBox.warning(self, self.windowTitle(), f"That change did not work.\n\n{said or 'It stopped before it was done. Try again.'}")

    def finish(self):
        """After the window was closed. The end of this program would stop a change halfway and lose those that wait."""
        self.closed = True
        while job := self.running:
            if not job.waitForFinished(-1) and job is self.running:
                break

    # The desktop as a drawing

    def desk(self, **other):
        """The desktop as it is set now. other says what is different in the drawing."""
        now = self.state
        return miniature.Desk(**{"colors": self.colors(), "dock": now["dock"] or "bottom", "dock_hides": now["dock-hiding"] == "autohide",
                                 "snapped": now["tiling"] == "on", "gap": now["gaps"] or 0, "workspaces": now["workspaces"] or 4} | other)

    def colors(self):
        """The colors now or, while a new theme or color is on its way, the new ones."""
        theme = self.desktop.themes().get(self.state["theme"])
        if not theme:
            return miniature.Colors.now(self.palette())
        colors, accent = miniature.Colors.of_scheme(theme["scheme"]), self.state["accent"]
        if not self.recolors:
            return dataclasses.replace(miniature.Colors.now(self.palette()), mark=colors.mark)
        return colors if accent in (None, "theme") else dataclasses.replace(colors, accent=QColor(accent))

    def wallpaper(self, value=None):
        """The file with a small version of a wallpaper, or of the one on the desktop."""
        value = value or self.state["wallpaper"] or "theme"
        if value == "theme":
            themes = self.desktop.themes()
            value = str(self.desktop.WALLPAPERS / themes.get(self.state["theme"], themes[self.desktop.DEFAULT])["wallpaper"])
        return self.desktop.small_picture(value)

    def picture(self):
        """The wallpaper as the drawings need it."""
        file = self.wallpaper()
        if self.backdrop[0] != file:
            self.backdrop = file, miniature.cover(file, QSize(960, 540))
        return self.backdrop[1]


def main():
    app = QApplication(sys.argv)
    tell_when_the_disk_is_full()
    app.setApplicationName("valcon-customize")
    app.setDesktopFileName("valcon-customize")
    app.setWindowIcon(QIcon.fromTheme("valcon"))
    app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)      # its text is English, whatever the language of the desktop
    from customize_pages import PAGES   # after the application, because pages measure with its font
    window = Window(PAGES)
    window.open(sys.argv[1] if len(sys.argv) > 1 else "themes")
    window.show()
    code = app.exec()
    window.finish()
    sys.exit(code)
