"""The window that says if a game's anti-cheat lets it run here, and opens the ways there are to play it.

Without a file it asks for the game's name. With one, it ends with ANYWAY if the user wants to open the file all the same,
so that Valcon Store does that.
"""
import argparse
import datetime
import importlib.machinery
import importlib.util
import os
import sys
from functools import partial

from PySide6.QtCore import QProcess, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget

TOOL = "/usr/bin/valcon-gaming"
sys.dont_write_bytecode = True
_loader = importlib.machinery.SourceFileLoader("valcon_gaming", TOOL)
gaming = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_gaming", _loader))
_loader.exec_module(gaming)

# The line above adds the folders that these are in.
import anticheat
import can_run
from valcon_apps import ui
from valcon_apps.job import REFUSED, Job
from valcon_apps.scene import AS_ROOT
from valcon_apps.ui import surface
from valcon_graphics.window import leave

ANYWAY = 10
LIST = "https://areweanticheatyet.com/"
STREAMS = "https://www.nvidia.com/en-us/geforce-now/games/"
SHORT = {can_run.YES: "Runs", can_run.LOCKED: "Needs a special start", can_run.NO: "Doesn't run", can_run.UNKNOWN: "Not yet"}
OF_ROOT = {"locked-start": "anticheat", "windows": "windows"}  # the ways that prepare the next start, and their command
ICONS = {"steam": "device-gamepad-2", "heroic": "device-gamepad-2", "proton": "device-gamepad-2", "geforcenow": "world", "windows": "app-window",
         "locked-start": "shield-lock"}
TITLES = {"locked-start": "The special start", "windows": "Windows"}
NOTES = {
    "steam": "Steam brings the anti-cheat's part for Linux along.",
    "heroic": "Heroic opens Epic's games. It is in the gaming mode, an account of its own for games.",
    "heroic-strict": "In Heroic's settings, under Advanced, first allow games with broken or denied anti-cheat. It doesn't install Fortnite until then.",
    "proton": "It runs Windows games from files, in an account of their own. If the anti-cheat's part for Linux is missing there, it says so "
              "and gets it through Steam.",
    "geforcenow": "The game runs on NVIDIA's computers, and you play it here. NVIDIA's app is in the gaming mode.",
    "windows": "The next start is Windows. After that, the computer starts as usual.",
    "locked-start": "Valcon gets Epic's anti-cheat service from Epic. It is closed source, has all rights, and runs only while such a game does. "
                    "Only the next start is different: nothing can change the core of the system in it.",
}


def browse(address):
    QDesktopServices.openUrl(QUrl(address))


class Window(ui.ThemeWatch, QWidget):
    def __init__(self, path=""):
        super().__init__()
        self.setWindowTitle("Does my game run?")
        screen = self.screen().availableSize()
        self.resize(min(900, screen.width()), min(780, round(screen.height() * .92)))
        self.path, self.job, self.said, self.wanted = path, None, "", ""
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        if path:
            self.found = can_run.look(path)
            self.show_verdict()
        else:
            self.show_search()

    def turn(self, page):
        ui.clear(self.outer)
        self.outer.addWidget(page)

    # --- Which game? ---

    def show_search(self):
        self.field = QLineEdit(self.wanted, placeholderText="Name of the game", clearButtonEnabled=True)
        self.field.setAccessibleName("Name of the game")
        self.field.setMaxLength(100)
        self.field.textChanged.connect(self.show_hits)
        self.hits = QVBoxLayout()
        self.turn(ui.Opening("pad", "Does my game run?", "Most games do. Those that you play online depend on their anti-cheat, and Valcon knows "
                             f"{len(can_run.known()[0]):,} of them.", self.field, ui.page(self.hits)))
        self.show_hits(self.wanted)
        self.field.setFocus()

    def show_hits(self, text):
        self.wanted = text
        ui.clear(self.hits)
        if not text.strip():
            return
        rows = []
        for game in can_run.search(text):
            found = can_run.Found(game, game.name, game.guards)
            more = ui.button("More", partial(self.choose, found))
            more.setAccessibleName(f"More about {game.name}")
            word = {"runs": can_run.YES, "locked": can_run.LOCKED}.get(game.status, can_run.NO)
            rows.append(surface.Row(game.name, f"{SHORT[word]} on Linux. {can_run.listed(game.guards)}.", more, "device-gamepad-2"))
        self.hits.addWidget(surface.Rows(*rows or [surface.Row("Not on the list", "Games that you play alone usually run. For an online game, ask its maker.",
                                                               icon="search")]))

    def choose(self, found):
        self.found = found
        self.show_verdict()

    # --- The answer ---

    def show_verdict(self, problem=""):
        verdict = can_run.judge(self.found)
        if verdict.answer == can_run.NONE:
            verdict.title, verdict.text = "No strict anti-cheat found", "Nothing here stops this program from running on Linux."
        parts, main, there = [], None, set()
        for key, words in verdict.ways:
            button = self.button_for(key)
            if button and button.text() in there:
                button = None  # one button for it is enough
            if button:
                there.add(button.text())
            if button and not main:
                main = button
                button = None
                main.setDefault(True)
            parts.append(surface.Row(TITLES.get(key, words), self.note_for(key), button, ICONS[key]))
        if verdict.answer in (can_run.NO, can_run.UNKNOWN) and not any(key == "geforcenow" for key, _ in verdict.ways):
            parts.append(surface.Row("GeForce NOW", "It plays many games over the internet. NVIDIA's page shows if this one is there.",
                                     ui.button("Look it up", partial(browse, STREAMS)), "world"))
        rows = [surface.Group("Ways to play", *parts)] if parts else []
        if verdict.answer == can_run.LOCKED:
            rows.append(surface.Group("What it asks of this computer", *(
                surface.Row(name, text, icon="shield-check" if good else "alert-triangle") for name, good, text in
                [*anticheat.checks(), *((name, False, text) for name, text in verdict.doubts)])))
        if self.found.game and self.found.game.notes:
            rows.append(surface.Rows(surface.Row("What players say about it", " ".join(can_run.clean(note, 240).rstrip(".") + "." for note in
                                                 self.found.game.notes) + " Some of it may be old.", icon="users")))
        day = datetime.date.fromisoformat(can_run.known()[1])
        rows.append(surface.Rows(surface.Row("This can change with any update of the game", f"Players keep the list. This copy is from {day.day} {day:%B %Y}.",
                                             ui.button("See it online", partial(browse, LIST)), "refresh")))
        actions = [main] if main else []
        actions.append(ui.button("Try it anyway", lambda: QApplication.exit(ANYWAY)) if self.path else ui.button("Back", self.show_search))
        self.turn(ui.Opening("pad", verdict.title, problem or verdict.text, *rows, actions=actions))

    def note_for(self, key):
        if key in OF_ROOT and gaming.playing():
            return "Do this in your work account. The gaming account may not change how the computer starts."
        if key == "locked-start" and gaming.status() != "installed":
            return "The game runs in the gaming mode, an account of its own for games. Set that up first."
        if key == "heroic" and self.found.game and self.found.game.status == "locked":
            key = "heroic-strict"
        return NOTES[key]

    def button_for(self, key):
        """What leads there from this account, or None."""
        inside, added = gaming.playing(), gaming.status() == "installed"
        if key in OF_ROOT and inside:
            return None
        if key == "windows" or key == "locked-start" and added:
            return ui.button("Restart into Windows" if key == "windows" else "Restart for it", partial(self.prepare, key))
        if key == "steam":
            return ui.button("Open Steam", self.open_steam)
        if inside:
            return ui.button("Open it", partial(self.start, "play", key))
        return ui.button("Go to the gaming account", partial(self.start, "play")) if added else ui.button("Set up the gaming mode", self.set_up)

    def start(self, *command):
        QProcess.startDetached(TOOL, list(command))
        self.close()

    def open_steam(self):
        number = self.found.game.steam
        self.start("play" if gaming.playing() else "steam", f"steam://{'rungameid' if self.found.owned == 'steam' else 'store'}/{number}")

    def set_up(self):
        QProcess.startDetached("/usr/bin/python3", ["-I", gaming.WINDOW])
        self.close()

    def prepare(self, key):
        """Make the next start the right one. That needs an administrator."""
        self.key, self.said = key, ""
        self.job = Job(self, [AS_ROOT, TOOL, OF_ROOT[key]])
        self.job.said.connect(lambda line: setattr(self, "said", line))
        self.job.ended.connect(self.prepared)
        self.setEnabled(False)
        self.job.begin()

    def prepared(self, code):
        self.job = None
        self.setEnabled(True)
        if code:
            return self.show_verdict("Nothing was changed, because the password was not given." if code in REFUSED else
                                     ui.plain(self.said) or "The next start could not be prepared.")
        text = "The next start is Windows. After that, your computer starts as usual." if self.key == "windows" else \
            f"The next start is made for {self.found.name}. Log in as gaming there and play. Later, choose it in the start menu: tap F4 when " \
            "you switch the computer on."
        self.turn(ui.Opening("pad", "Restart", text, actions=[ui.button("Restart", lambda: leave("Reboot"), main=True), ui.button("Later", self.close)]))

    def closeEvent(self, event):
        if self.job:  # the start menu is being written
            event.ignore()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        super().keyPressEvent(event)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", default="")
    ui.start("valcon-gaming", "Does my game run?", partial(Window, parser.parse_args().path and os.path.abspath(sys.argv[-1])))
