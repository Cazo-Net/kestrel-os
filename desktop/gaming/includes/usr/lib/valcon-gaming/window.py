"""The Valcon Gaming window. In the user's own account it adds gaming and takes it away. In the gaming account it is
the place to start from: it gets Steam, opens it, and sets the frames. /usr/bin/valcon-gaming does the work."""
import importlib.machinery
import importlib.util
import os
import pathlib
import sys
from functools import partial

from PySide6.QtCore import QEvent, QProcess, QSocketNotifier, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIntValidator

TOOL = "/usr/bin/valcon-gaming"
NEW_USB = pathlib.Path("/sys/module/usbcore/parameters/authorized_default")  # 0 while security mode is on
sys.dont_write_bytecode = True
_loader = importlib.machinery.SourceFileLoader("valcon_gaming", TOOL)
gaming = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_gaming", _loader))
_loader.exec_module(gaming)

# The line above adds the folders that these are in.
import frames
import steam
from valcon_apps import addon, single, ui
from valcon_apps.job import REFUSED
from valcon_apps.scene import AS_ROOT, HEIGHT, WIDTH, Field, Link, Main, Pick, Stage, Strip, Switch, Words
from valcon_graphics import cards, drivers
from valcon_graphics.window import approval, leave


def browse(address):
    QDesktopServices.openUrl(QUrl(address))


def security_mode():
    try:
        return NEW_USB.read_text().strip() == "0"
    except OSError:
        return False


def fact(name, value, note):
    return name, Words(value, "value"), Words(note, "note")


def card_fact(note=None):
    """The card that games use, and what drives it."""
    card = cards.fastest()
    if not card:
        return fact("Graphics card", "None found", "")
    return fact("Graphics card", card.model, (note and note(card)) or drivers.brief(card))


class Offer(Stage):
    """Adds gaming to this computer, and removes it."""

    def __init__(self):
        super().__init__()
        screen = self.screen().availableSize()
        self.resize(min(WIDTH, round(screen.width() * .9)), min(HEIGHT, round(screen.height() * .86)))
        self.show_state()

    def show_state(self, note=""):
        state = gaming.status()
        if state == "installed":
            self.installed()
        elif state.startswith("not installed"):
            self.offer(note or ("Your games from last time are still here and come back." if "games kept" in state else ""))
        else:
            deleted = gaming.load().get("finished")
            what = "The gaming account was deleted" if deleted else "The last change was cut short"
            self.fill(Words("Not finished", "title"), 14, Words(f"{what}. Clean up what is left, then you can add gaming again.",
                      "lead"), 26, Main("Clean up", lambda: self.remove(gaming.load()["new_account"], not deleted)))

    def offer(self, note):
        if addon.is_live():
            button = Words("Install Valcon on this computer first. It runs from its live image now, which forgets everything "
                           "at shutdown.", "lead", accent=True)
        else:
            button = Main("Add gaming", self.ask_password)
        self.fill(Words("Gaming", "giant"), 10, Words("Adds Steam and the right driver for your graphics card. Games run in an "
                  "account of their own, away from your client work.", "lead"), 26, button, 12,
                  Link("What it changes", self.show_changes), 2, Words(note, "note", accent=True),
                  strip=Strip(card_fact(lambda card: next((f"Gets {d.short}" for d in drivers.for_games() if d.nvidia == card.nvidia
                                                           and not card.virtual), None)),
                              fact("Steam", "From Valve", "Closed source, on Valve's terms"),
                              fact("Your home folder", "Closed to games", "They run in another account"),
                              fact("Changed your mind?", "Remove it here", "Your games can stay or go")))

    def show_changes(self):
        found = list(gaming.graphics())
        self.open_sheet("What it changes", [
            *(["Your graphics card" + "s" * (len(found) > 1), *found] if found else []),
            "What it adds", *gaming.changes(), "Before you choose", *(("", text) for text in gaming.warnings()),
            *(Link(f"Read {name}", partial(browse, address)) for name, address in gaming.terms())])

    def ask_password(self):
        if problem := gaming.no_room(drivers.for_games()):
            return self.show_state(problem)
        first, second = (Field(name, secret=True) for name in ("At least 8 characters", "The same again"))
        hint, go = Words("", "note", accent=True), Main("Add gaming", lambda: self.add(first.text()))

        def check():
            long, same = len(first.text()) >= 8, first.text() == second.text()
            go.setEnabled(long and same)
            hint.say("The two are not the same." if second.text() and not first.text().startswith(second.text()) else "", accent=True)
        for field in (first, second):
            field.textChanged.connect(check)
        first.returnPressed.connect(second.setFocus)
        second.returnPressed.connect(go.click)
        check()
        self.fill(Words("Choose a password", "title"), 12, Words("You log in with it when you want to play. Don't use your work "
                  "password.", "lead"), 20, first, 10, second, 4, hint, 10, go, 8, Link("Back", self.show_state), strip=self.strip)

    def add(self, password):
        self.work([AS_ROOT, TOOL, "--progress", "install"], gaming.steps(drivers.for_games()), self.finished, password + "\n")

    def finished(self, code, text):
        if code in REFUSED:
            self.show_state("Nothing was changed, because the password was not given.")
        elif code:
            self.failed(text, self.show_state)
        elif not approval(self, text, self.show_state):
            self.show_state("Gaming was removed.")

    def installed(self):
        if drivers.waiting():
            text = "Restart the computer first, so that its new graphics driver starts. Then log in as gaming."
            button = Main("Restart", partial(leave, "Reboot"))
        else:
            text = "Your screen locks, and the login screen opens. Log in there as gaming, with the password you chose for it."
            button = Main("Go to the gaming account", lambda: QProcess.startDetached(TOOL, ["play"]))
        self.fill(Words("Ready", "giant"), 10, Words(text, "lead"), 26, button, 12, Link("Good to know", self.show_warnings),
                  Link("Remove gaming", self.ask_removal),
                  strip=Strip(card_fact(), fact("Account", "gaming", "It can't open your home folder"),
                              fact("Client work", "Close it first", "Games can see which programs run"),
                              fact("When you finish", "Log out", "Until then, Steam keeps running")))

    def show_warnings(self):
        self.open_sheet("Good to know", [("", text) for text in gaming.WARNINGS] + [Link("Read Valve's terms", partial(browse, gaming.TERMS))])

    def ask_removal(self):
        delete, driver = Switch("Delete the games and saves too"), Switch("Remove its graphics driver too")
        warning = Words("", "note", accent=True)
        delete.toggled.connect(lambda on: warning.say("Everything in the gaming account is deleted for good." if on else "", accent=True))
        brought = any(drivers.DRIVERS[name].record() for name in gaming.load().get("drivers", []))
        self.fill(Words("Remove gaming", "title"), 12, Words("Steam, the libraries added for it and its package source go. The "
                  "gaming account closes if it is open.", "lead"), 20, delete, *([4, driver] if brought else []), 4, warning, 10,
                  Main("Remove gaming", lambda: self.remove(delete.isChecked(), driver.isChecked())), 8,
                  Link("Back", self.show_state), strip=self.strip)

    def remove(self, delete, driver):
        command = [AS_ROOT, TOOL, "--progress", "remove", *["--delete-games"] * delete, *["--with-drivers"] * driver]
        self.work(command, gaming.removal(delete, driver), self.finished)


class Home(Stage):
    """The gaming account opens this when it logs in."""

    def __init__(self):
        super().__init__()
        self.setWindowState(Qt.WindowState.WindowFullScreen)
        self.monitor, self.opening, self.watch = None, False, None
        self.head.addWidget(Words("Valcon Gaming", "plain"))
        self.head.addStretch(1)
        self.head.addWidget(Link("Show the desktop", lambda: self.showMinimized() if self.job else self.close()))
        self.head.addWidget(Link("Log out", partial(leave, "Logout")))
        self.screens = QProcess(self)
        self.screens.stateChanged.connect(self.know_monitor)
        self.asking = QTimer(self, singleShot=True, interval=15000)
        self.asking.timeout.connect(self.screens.kill)
        self.looking = QTimer(self, interval=1000)
        self.looking.timeout.connect(self.look_for_steam)
        self.ask_monitor()
        self.come_to(single.page())

    def come(self, page="", token=""):
        self.come_to(page)
        super().come(page, token)

    def come_to(self, page):
        if not self.job:
            self.show_state("Steam stopped right after it started." if page == "steam-stopped" else "")

    def ask_monitor(self):
        self.asking.start()
        self.screens.start(*frames.ASK)

    def know_monitor(self, state):
        if state == QProcess.ProcessState.NotRunning:
            self.monitor = next(iter(frames.monitors(bytes(self.screens.readAllStandardOutput()).decode(errors="replace"))), None)
            self.set_strip(self.controls())

    def show_state(self, problem=""):
        self.opening = False
        self.looking.stop()
        if number := steam.running():
            text, button = "Steam is open. What you change below works in a running game at once.", Main("Go to Steam", self.play)
            if not self.watch:
                self.watch = QSocketNotifier(os.pidfd_open(number), QSocketNotifier.Type.Read, self)
                self.watch.activated.connect(self.steam_ended)
        elif steam.ready():
            text, button = "Your games are in Steam. Most Windows games start there too.", Main("Open Steam", self.play)
        else:
            text = "Steam comes straight from Valve and keeps itself up to date. The first time, it is a 1 GB download."
            button = Main("Try again" if problem else "Get Steam", self.fetch)
        self.button = button
        links = (("Does my game work?", "https://www.protondb.com/"), ("Valve's terms", gaming.TERMS))
        note = "Security mode is on. A controller that you plug in now stays off, and some games may not start. " \
               "You can turn it off in your work account." if security_mode() else ""
        self.fill(Words("Play", "giant"), 10, Words(problem or text, "lead", accent=bool(problem)), 26, button, 12,
                  *(Link(name, partial(browse, address)) for name, address in links), 2, Words(note, "note", accent=True),
                  strip=self.controls())

    def fetch(self):
        self.work([TOOL, "--progress", "fetch"], [("Getting Steam", "Steam", 1)], self.fetched, note="Starting", strip=self.strip)

    def fetched(self, code, text):
        if code:
            self.show_state(text.strip().rpartition("\n")[2] or "Steam could not be downloaded.")
        else:
            self.show_state()
            self.play()

    def play(self):
        """Open Steam. This window goes when Steam's one has come, and comes back when Steam ends."""
        QProcess.startDetached(TOOL, ["play"])
        self.opening, self.shown, self.waited = True, 0, 0
        self.looking.start()
        self.setFocus()
        self.button.setText("Opening Steam")
        self.button.setEnabled(False)

    def steam_ended(self):
        self.watch.setEnabled(False)
        os.close(self.watch.socket())
        self.watch = None
        self.show_state()

    def look_for_steam(self):
        self.waited += 1
        self.shown += steam.showing()
        if self.shown > 6:
            self.close()  # KDE did not give the keyboard to Steam's window, so it may be behind this one
        elif self.waited > 90:
            self.show_state("" if steam.running() else "Steam did not open.")

    def controls(self):
        """The strip. Every change in it works at once."""
        limit, shown = frames.hud()
        speed = round(self.monitor.speed) if self.monitor else 60
        usual = {number for number in (30, 60, 120, speed) if number <= speed and (number > 30 or speed <= 75)}
        picks = [Pick("None", "No limit", not limit, partial(self.set_frames, 0))]
        picks += [Pick(str(n), f"{n} frames a second", n == limit, partial(self.set_frames, n)) for n in sorted(usual | {limit} - {0})]
        other = Field("90", size=(54, 28))
        other.setAccessibleName("Another limit, in frames a second")
        other.setValidator(QIntValidator(10, 1000, other))
        other.returnPressed.connect(lambda: (self.set_frames(int(other.text())), self.set_strip(self.controls())))
        counter = Switch("Show it in games", shown, lambda on: frames.set_hud(frames.hud()[0], on))
        return Strip(card_fact(), self.monitor_fact(),
                     ("Frame limit", tuple(picks), (Words("or", "note"), other, Words("a second", "note"))),
                     ("Frame counter", counter, Words("Right Shift + F12 while you play", "note")))

    def set_frames(self, limit):
        frames.set_hud(limit, frames.hud()[1])

    def monitor_fact(self):
        monitor = self.monitor
        if not monitor:
            return fact("Monitor", "…" if self.screens.state() != QProcess.ProcessState.NotRunning else "Not known", "")
        size = Words(f"{monitor.width} × {monitor.height}", "note")
        if round(monitor.fastest) > round(monitor.speed):
            more = Link(f"Use {monitor.fastest:.0f} Hz", lambda: monitor.use_fastest() and self.ask_monitor())
        elif monitor.follows is not None:
            more = Switch("Wait for each frame", monitor.follows, monitor.follow)
            more.setToolTip("Variable refresh: the monitor shows each frame of a full-screen game when it is ready.")
        else:
            more = Words("Its highest speed", "note")
        return "Monitor", (Words(f"{monitor.speed:.0f} Hz", "value"), size), more

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ActivationChange and self.opening and not self.isActiveWindow():
            self.close()
        super().changeEvent(event)

    def closeEvent(self, event):
        """Unlike an installation, the download can stop. It goes on from there the next time."""
        if self.job:
            self.job.terminate()
            self.job.waitForFinished(5000)


if __name__ == "__main__":
    ui.start("valcon-gaming", "Valcon Gaming", Home if gaming.playing() else Offer, single=True)
