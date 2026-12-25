"""The Gaming window. In the user's own account it adds gaming and takes it away. In the gaming account it is
the place to start from: it gets Steam, Heroic, GeForce NOW and what runs Windows games, opens them, and sets the frames. /usr/bin/valcon-gaming does the work."""
import contextlib
import importlib.machinery
import importlib.util
import os
import pathlib
import shutil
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
import anticheat
import frames
import proton
import shooters
import steam
import windows
from flatpaks import GEFORCENOW, HEROIC
from proton_pages import ProtonPages
from valcon_apps import addon, single, ui
from valcon_apps.job import REFUSED
from valcon_apps.scene import AS_ROOT, HEIGHT, WIDTH, Field, Link, Main, Pick, Stage, Strip, Switch, Words
from valcon_graphics import cards, drivers
from valcon_graphics.window import approval, leave


NVIDIA = "https://www.nvidia.com/en-us/geforce-now/"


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
    picture = "pad"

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
        self.fill(Words(ui.names.name("gaming"), "giant"), 10, Words("Adds Steam and the right driver for your graphics card. Epic, GOG and "
                  "Amazon games work too. All run in an account of their own, away from your client work.", "lead"), 26, button, 12,
                  Link("What it changes", self.show_changes), Link("Fortnite and Call of Duty", self.show_refused), 2, Words(note, "note", accent=True),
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
        first, second = (Field(name, secret=True) for name in ("Password", "The same again"))
        hint, go = Words("", "note", accent=True), Main("Add gaming", lambda: self.add(first.text()))

        def check():
            go.setEnabled(bool(first.text()) and first.text() == second.text())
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
        self.fill(Words("Ready", "giant"), 10, Words(text, "lead"), 26, button, 12,
                  Link("Fortnite and Call of Duty", self.show_refused), Link("Good to know", self.show_warnings),
                  Link("Remove gaming", self.ask_removal),
                  strip=Strip(card_fact(), fact("Account", "gaming", "It can't open your home folder"),
                              fact("Client work", "Close it first", "Games can see which programs run"),
                              fact("When you finish", "Log out", "Until then, Steam keeps running")))

    def show_warnings(self):
        self.open_sheet("Good to know", [("", text) for text in gaming.WARNINGS] + [Link("Read Valve's terms", partial(browse, gaming.TERMS))])

    def show_refused(self, problem=""):
        """The ways to play games whose anti-cheat refuses Linux."""
        beside, added = windows.entry(), gaming.status() == "installed"
        text = "Fortnite and Call of Duty refuse most Linux computers. GeForce NOW plays both over the internet" + \
               (", in the gaming account." if added else ". Add gaming first, then find it in the gaming account.")
        if beside:
            text += " Or play them in your Windows."
        button = Main("Restart into Windows", self.start_windows) if beside else \
            Main("Go to the gaming account", lambda: QProcess.startDetached(TOOL, ["play"])) if added else None
        fits = all(good for _name, good, _text in anticheat.checks())
        qualifies = "This computer may not qualify" if anticheat.reported() else "This computer qualifies"
        self.fill(Words("Ways to play", "title"), 12, Words(problem or text, "lead", accent=bool(problem)),
                  *([26, button] if button else []), 12, *([Link("Fortnite's beta for Linux", self.show_anticheat)] if added else []),
                  Link("About GeForce NOW", partial(browse, NVIDIA)), Link("Back", self.show_state),
                  strip=Strip(fact("GeForce NOW", "Both games", "Over the internet, from NVIDIA"),
                              fact("Windows", "Both games" if beside else "Not found", "On this computer" if beside else "Not on this computer"),
                              fact("Fortnite on Linux", "Beta", qualifies if fits else "This computer doesn't qualify yet"),
                              fact("Call of Duty on Linux", "Refused", "By its makers, on every Linux")))

    def start_windows(self):
        self.work([AS_ROOT, TOOL, "windows"], [("Preparing the start", "Windows", 1)], self.windows_ready)

    def windows_ready(self, code, text):
        if code in REFUSED:
            self.show_refused("Nothing was changed, because the password was not given.")
        elif code:
            self.failed(text, self.show_refused)
        else:
            self.fill(Words("Restart", "giant"), 10, Words("The next start is Windows. After that, your computer starts as usual.", "lead"), 26,
                      Main("Restart", partial(leave, "Reboot")), 12, Link("Back", self.show_state), strip=self.strip)
            leave("Reboot")

    def show_anticheat(self, problem=""):
        found = anticheat.checks()
        missing = [(name, text) for name, good, text in found if not good]
        doubts = anticheat.reported()      # what players report besides. It is said, and stops nothing
        if anticheat.strict() and anticheat.served():
            text, button = "This start is made for them. Go to the gaming account and play.", None
        elif missing:
            text, button = missing[0][1], None
        else:
            text = "Some games only run when they can check the whole start of the computer. Yours qualifies. Valcon also gets Epic's anti-cheat " \
                   "service from Epic. It is closed source, has all rights, and runs only while such a game does."
            button = Main("Restart for them", self.start_strict)
        if doubts and not missing:
            text = f"This computer meets Epic's conditions. {doubts[0][1]}"
        self.fill(Words("Strict anti-cheat", "title"), 12, Words(problem or text, "lead", accent=bool(problem or missing or doubts)),
                  *([26, button] if button else []), 12, Link("Epic's conditions", partial(browse, anticheat.EPIC)),
                  Link("Back", self.show_refused),
                  strip=Strip(*(fact(name, "Yes" if good else "Not yet", "" if good and text in ("On", "Found") else text)
                                for name, good, text in found), *(fact(name, "Unsure", "Players report more") for name, _text in doubts[:1])))

    def start_strict(self):
        self.work([AS_ROOT, TOOL, "anticheat"], [("Preparing the start", "Start menu", 1)], self.strict_ready)

    def strict_ready(self, code, text):
        if code in REFUSED:
            self.show_anticheat("Nothing was changed, because the password was not given.")
        elif code:
            self.failed(text, self.show_anticheat)
        else:
            self.fill(Words("Restart", "giant"), 10, Words("The next start is made for games with strict anti-cheat. Later, choose it "
                      "in the start menu: tap F4 when you switch the computer on.", "lead"), 26, Main("Restart", partial(leave, "Reboot")), 12,
                      Link("Back", self.show_state), strip=self.strip)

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


class Home(ProtonPages, Stage):
    """The gaming account opens this when it logs in."""
    picture = "pad"

    def __init__(self):
        super().__init__()
        self.setWindowState(Qt.WindowState.WindowFullScreen)
        self.monitor, self.opening, self.damaged, self.watch, self.launcher, self.game = None, False, False, None, steam, None
        self.head.addWidget(Words(ui.names.name("gaming"), "plain"))
        self.head.addStretch(1)
        self.head.addWidget(Link("Show the desktop", lambda: self.showMinimized() if self.job else self.close()))
        self.head.addWidget(Link("Log out", partial(leave, "Logout")))
        self.screens = QProcess(self)
        self.screens.stateChanged.connect(self.know_monitor)
        self.asking = QTimer(self, singleShot=True, interval=15000)
        self.asking.timeout.connect(self.screens.kill)
        self.looking = QTimer(self, interval=1000)
        self.looking.timeout.connect(self.look_for_window)
        self.ask_monitor()
        self.come_to(single.page())

    def come(self, page="", token=""):
        self.come_to(page)
        super().come(page, token)

    def come_to(self, page):
        if not self.job:
            key, _, how = page.partition("-")
            self.launcher = gaming.LAUNCHERS.get(key, steam)
            self.game = None
            text = {"stopped": "stopped right after it started.", "failed": "ended with an error.",
                    "missing": "could not start, because a file (DLL) that it needs is missing.",
                    "memory": "ended. The computer ran out of memory. Close other programs before you try again.",
                    "full": "could not start, because the disk is full. Make room, then try again.",
                    "rights": "could not start, because some files in its folder belong to another account or are protected.",
                    "container": "could not start. What runs Windows games is damaged. Get it again below.",
                    "network": "could not start, because a VPN or a firewall closes the network. Connect it or switch it off, then try again.",
                    "windows": "could not start, because its small Windows is damaged. Before you remove it, copy your saves from its folder.",
                    "graphics": "ended, and games can't use the graphics card. Look in the app Graphics if it needs a driver."}.get(how)
            self.damaged = how == "container"
            if text and how in ("stopped", "failed") and shutil.disk_usage(proton.HOME).free < 10**9:
                text += " The disk is almost full. Make room, then try again."
            self.show_state(f"{self.opens()} {text}" if text else "")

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
        name, streams, number = self.launcher.NAME, self.launcher is GEFORCENOW, self.launcher.running()
        if number and not self.watch:
            with contextlib.suppress(ProcessLookupError):  # it has ended since
                self.watch = QSocketNotifier(os.pidfd_open(number), QSocketNotifier.Type.Read, self)
                self.watch.activated.connect(self.launcher_ended)
        if self.launcher is proton:
            return self.show_windows_games(problem, bool(number))
        if number:
            text = f"{name} is open." + " What you change below works in a running game at once." * (not streams)
            button = Main(f"Go to {name}", self.play)
        elif streams and (card := cards.fastest()) and card.virtual:
            text, button = "GeForce NOW needs a real graphics card. It doesn't open in a virtual machine.", None
        elif self.launcher.ready():
            text = {steam: "Your games are in Steam. Most Windows games start there too.",
                    HEROIC: "Your games from Epic, GOG and Amazon are in Heroic.",
                    GEFORCENOW: "Games run on NVIDIA's computers, and you play them here. Games that cost money, you buy as usual."}[self.launcher]
            button = Main(f"Open {name}", self.play)
        else:
            text = {steam: "Steam comes straight from Valve and keeps itself up to date. The first time, it is a 1 GB download.",
                    HEROIC: "Heroic opens your games from Epic, GOG and Amazon. It is free and open source, and its makers publish it "
                    "on Flathub. The first time, it is a 1.6 GB download.",
                    GEFORCENOW: "Games run on NVIDIA's computers, and you play them here. The first time, it is a 1.1 GB download."}[self.launcher]
            button = Main("Try again" if problem else f"Get {name}", self.fetch)
        others = {steam: "Steam", proton: "Windows games from files, and Battle.net", HEROIC: "Epic, GOG and Amazon games", GEFORCENOW: "Fortnite and Call of Duty"}
        links = [Link(title, partial(self.turn_to, launcher)) for launcher, title in others.items() if launcher is not self.launcher]
        here = button is None or not button.text().startswith(("Get", "Try"))  # what to know before getting it is no news then
        links += {steam: [Link("Does my game work?", self.show_what_works) if here else Link("Valve's terms", partial(browse, gaming.TERMS))],
                  HEROIC: [Link("Does my game work?", self.show_what_works) if here
                           else Link("About Heroic", partial(browse, "https://heroicgameslauncher.com/"))],
                  GEFORCENOW: [Link("Plans and countries", partial(browse, NVIDIA + "partners/")),
                               Link("NVIDIA's terms", partial(browse, NVIDIA + "terms-of-use/"))]}[self.launcher]
        self.offer(problem or text, button, links, accent=bool(problem))

    def offer(self, text, button, links, accent=False):
        note = "Security mode is on. A controller that you plug in now stays off, and some games may not start. " \
               "You can turn it off in your work account." if security_mode() else ""
        self.button = button
        full = len(links) > 3  # then the space between the parts goes to them
        self.fill(Words("Play", "title" if note else "giant"), 10, Words(text, "lead", accent=accent),
                  *([16 if full else 26, button] if button else []), 4 if full else 12, *links,
                  *([2, Words(note, "note", accent=True)] if note else []), strip=self.controls())

    def show_what_works(self):
        parts = []
        for name, number, how in shooters.RUN:
            parts += [Link(name, partial(self.open_in_steam, shooters.page(number), "Then open the game's page from here again.")), ("", how)]
        anticheat_list, all_games = shooters.LISTS
        self.open_sheet("Does my game work?", [
            ("", "Most Windows games that you play alone do. Online shooters depend on their anti-cheat, and an update can change it."),
            Link("Look up a game's anti-cheat", partial(QProcess.startDetached, TOOL, ["can-run"])), Link("How well any game runs", partial(browse, all_games)), Link("News about anti-cheat", partial(browse, anticheat_list)),
            "Online shooters that run on Linux", ("", "Choose one to see it in Steam."), *parts,
            "Online shooters that don't run on Linux", ("", ", ".join(shooters.REFUSE) + ". No setting changes that, and tricks get accounts banned."),
            Link("Ways to play Fortnite and Call of Duty", partial(self.turn_to, GEFORCENOW))])

    def open_in_steam(self, link, then):
        """then says what to do once Steam is here."""
        self.turn_to(steam)
        if steam.ready():
            self.play(link)
        else:
            self.show_state(f"Get Steam first. {then}")

    def turn_to(self, launcher):
        self.forget()
        self.launcher, self.game = launcher, None
        self.show_state()

    def fetch(self, what="", steps=()):
        name = self.launcher.NAME
        self.work([TOOL, "--progress", "fetch", what or self.launcher.KEY], steps or [(f"Getting {name}", name, 1)], self.fetched,
                  note="Starting", strip=self.strip)

    def fetched(self, code, text):
        if code:
            self.show_state(text.strip().rpartition("\n")[2] or f"{self.launcher.NAME} could not be downloaded.")
        else:
            self.game = None
            self.show_state()
            if self.launcher is not proton or self.game and self.game.setup and not self.game.start:
                self.play()

    def play(self, *more):
        """Open the launcher, or the chosen Windows game. This window goes when the launcher's one has come, and comes back when it ends."""
        which = [] if self.launcher is steam else [self.launcher.KEY]
        if self.game:
            which.append(self.game.key)
        QProcess.startDetached(TOOL, ["play", *which, *more])
        self.opening, self.shown, self.waited = True, 0, 0
        self.looking.start()
        self.setFocus()
        self.button.setText(f"Opening {self.opens()}")
        self.button.setEnabled(False)

    def forget(self):
        if self.watch:
            self.watch.setEnabled(False)
            os.close(self.watch.socket())
            self.watch = None

    def launcher_ended(self):
        self.forget()
        self.show_state()

    def look_for_window(self):
        self.waited += 1
        self.shown += self.launcher.showing()
        if self.shown > 6:
            self.close()  # KDE did not give the keyboard to the new window, so it may be behind this one
        elif self.waited > 90:
            self.show_state("" if self.launcher.running() else f"{self.opens()} did not open.")

    def controls(self):
        """The strip. Every change in it works at once."""
        if self.launcher is GEFORCENOW:  # MangoHud has no part in it
            return Strip(card_fact(), self.monitor_fact(), fact("Connection", "25 Mbit/s", "For 1080p at 60 frames a second"),
                         fact("Plans", "By country", "Not every country has a free one"))
        limit, shown = frames.hud()
        limits = [n for n in frames.limits([self.monitor] if self.monitor else [], limit) if n]
        if len(limits) > 3 and limit != 30:
            limits.remove(30)  # there is no room for more
        picks = [Pick("None", "No limit", not limit, partial(self.set_frames, 0))]
        picks += [Pick(str(n), f"{n} frames a second", n == limit, partial(self.set_frames, n)) for n in limits]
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
            more = Switch("Wait for each frame", monitor.follows, lambda on: monitor.follow(on) and self.ask_monitor())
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
    ui.start("valcon-gaming", ui.names.name("gaming"), Home if gaming.playing() else Offer, single=True)
