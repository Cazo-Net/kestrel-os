"""The first page of Gaming on the user's own desktop: it gets Steam, opens it, and has the settings for games.
window.py has the gaming mode, which is an account of its own for games."""
import importlib.machinery
import importlib.util
import os
import sys
from functools import partial

from PySide6.QtCore import QProcess, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QProgressBar, QVBoxLayout, QWidget

TOOL = "/usr/bin/valcon-gaming"
sys.dont_write_bytecode = True
_loader = importlib.machinery.SourceFileLoader("valcon_gaming", TOOL)
gaming = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_gaming", _loader))
_loader.exec_module(gaming)

# The line above adds the folders that these are in.
import frames
import games
import library
from sandboxed import STEAM
from valcon_apps import addon, single, ui
from valcon_apps.job import Job
from valcon_apps.ui import surface
from valcon_graphics import cards, drivers


class Window(ui.ThemeWatch, QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(ui.names.name("gaming"))
        screen = self.screen().availableSize()
        self.resize(min(900, screen.width()), min(780, round(screen.height() * .92)))
        self.job, self.said, self.removing = None, "", False
        self.bar = QProgressBar(maximum=1000, textVisible=False)
        self.main = ui.button("", self.go, main=True)
        self.main.setMinimumWidth(140)
        self.driver = ui.button("Get its driver", partial(QProcess.startDetached, "/usr/bin/valcon-graphics", ["window"]))
        self.terms = ui.button("Valve's terms", lambda: QDesktopServices.openUrl(QUrl(gaming.TERMS)))
        self.page = ui.Opening("pad", "Steam", "", self.bar, self.settings(), actions=[self.main, self.terms])
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.page)
        self.looking = QTimer(self, interval=1000)
        self.looking.timeout.connect(self.look)
        self.show_state()

    def settings(self):
        card = cards.fastest()
        needs = bool(drivers.for_games()) and not drivers.waiting()
        limit, shown = frames.hud()
        self.limit = surface.Segments([(n, str(n) if n else "None") for n in frames.limits(frames.ask(), limit)], room=22)
        self.limit.show_value(limit)
        self.limit.chosen.connect(lambda n: frames.set_hud(n, frames.hud()[1]))
        counter = surface.Switch("Frame counter")
        counter.show_value(shown)
        counter.chosen.connect(lambda on: frames.set_hud(frames.hud()[0], on))
        mode = surface.Switch("Game mode")
        mode.show_value(games.game_mode())
        mode.chosen.connect(games.set_game_mode)
        self.leave = surface.Row("Remove Steam", "Its games go too. What you bought stays in your Steam account.", ui.button("Remove", self.remove), "trash")
        self.apart = ui.button("Open", lambda: os.execv("/usr/bin/python3", ["python3", "-I", gaming.WINDOW]))
        return surface.Rows(
            surface.Row("Your files", "Steam and its games can't open them, nor the drives that you plug in.", icon="shield-check"),
            surface.Row("Graphics card", f"{card.model}. {drivers.brief(card)}." if card else "None found.", self.driver if needs else None, "cube"),
            surface.Row("Does my game run?", "Look up a game that you play online. Its anti-cheat decides.",
                        ui.button("Look up", partial(QProcess.startDetached, TOOL, ["can-run"])), "search"),
            surface.Row("Game mode", "Starts and ends with each game: full power, the screen stays on, and backups wait.", mode, "bolt"),
            surface.Row("Frame limit", "In frames a second. It works at once, also in a game that runs.", self.limit, "brand-speedtest"),
            surface.Row("Frame counter", "Right Shift + F12 shows and hides it while you play.", counter, "chart-line"),
            surface.Row("A separate account for games", "Optional. Epic, GOG, Battle.net and GeForce NOW run there too, and it keeps games "
                        "even further away from your work.", self.apart, "users"),
            self.leave)

    def show_state(self, problem=""):
        ready = STEAM.ready()
        self.bar.hide()
        self.terms.setVisible(not ready)
        self.leave.setVisible(ready or STEAM.left())
        self.leave.setEnabled(True)
        self.main.setEnabled(True)
        if addon.is_live():
            text = "Install Valcon on this computer first. It runs from its live image now, which forgets everything at shutdown."
            self.main.hide()
        elif ready:
            text = "Your games are in Steam. Most Windows games start there too."
            self.main.setText("Open Steam")
        else:
            text = "It comes straight from Valve, opens like any app and keeps itself up to date. The first time, it is a 2 GB download."
            self.main.setText("Try again" if problem else "Get Steam")
        self.page.note.setText(problem or text)

    def go(self):
        if STEAM.ready():
            return self.open()
        self.job = Job(self, [TOOL, "--progress", "fetch", "steam"])
        self.job.said.connect(lambda line: setattr(self, "said", line))
        self.job.told.connect(self.tell)
        self.job.stepped.connect(self.step)
        self.job.ended.connect(self.fetched)
        self.main.setText("Getting Steam")
        self.main.setEnabled(False)
        self.leave.setEnabled(False)
        self.part = 0
        self.tell(0, "Starting")
        self.bar.show()
        self.job.begin()

    def step(self, title):
        self.part += 1  # first comes the sandbox from Flathub, then Steam from Valve
        self.tell(0, title)

    def tell(self, share, text):
        self.bar.setValue(round(500 * (max(self.part, 1) - 1 + share)))
        self.page.note.setText(f"{text}. You can keep working. If you close this window, it goes on from here the next time.")

    def fetched(self, code):
        self.job = None
        if code:
            return self.show_state(ui.plain(self.said) or "Steam could not be downloaded.")
        self.show_state()
        self.open()

    def remove(self):
        away = [str(folder.parent) for folder in library.libraries()[1:] if not folder.is_relative_to(library.HOME / ".var") and folder.is_dir()]
        stays = f"\n\nGames in these folders stay, and you can delete them yourself: {', '.join(away)}" if away else ""
        if not ui.ask(self, "Remove Steam and its games?", "They are deleted from this computer, with saves that are not in Steam's cloud." + stays,
                      "Remove", danger=True):
            return
        self.job = Job(self, [TOOL, "steam", "--remove"])
        self.job.said.connect(lambda line: setattr(self, "said", line))
        self.job.ended.connect(self.removed)
        self.removing = True
        self.main.setText("Removing Steam")
        self.main.setEnabled(False)
        self.leave.setEnabled(False)
        self.job.begin()

    def removed(self, code):
        self.job, self.removing = None, False
        self.show_state((ui.plain(self.said) or "Steam could not be removed.") if code else "")
        if self.isHidden():  # it was closed meanwhile
            self.show() if code else QApplication.quit()

    def open(self, *links):
        """This window goes when Steam's one has come."""
        QProcess.startDetached(TOOL, ["steam", *links])
        self.main.setText("Opening Steam")
        self.main.setEnabled(False)
        self.waited, self.seen = 0, 0
        self.looking.start()

    def look(self):
        self.waited += 1
        self.seen += STEAM.showing()
        if self.seen <= 5 and self.waited <= 90:
            return
        self.looking.stop()
        if self.seen > 5:
            self.close()
        else:
            self.show_state("" if STEAM.running() else "Steam did not open.")

    def come(self, page="", token=""):
        if not self.job:
            self.show_state(STEAM.stopped() if page.endswith("-stopped") else "")
        ui.to_front(self, token)

    def closeEvent(self, event):
        """The download can stop. It goes on from there the next time. A removal goes on without the window."""
        if self.removing:
            event.ignore()
            return self.hide()
        if self.job:
            self.job.terminate()
            self.job.waitForFinished(5000)


def make():
    window = Window()
    if single.page().endswith("-stopped"):
        window.show_state(STEAM.stopped())
    return window


if __name__ == "__main__":
    ui.start("valcon-gaming", ui.names.name("gaming"), make, single=True)
