"""The Graphics window. /usr/bin/valcon-graphics does the work; this only calls it."""
import re
from functools import partial

from PySide6.QtCore import QProcess, QUrl
from PySide6.QtDBus import QDBusConnection, QDBusMessage
from PySide6.QtGui import QDesktopServices

from valcon_apps import addon
from valcon_apps.job import REFUSED
from valcon_apps.scene import AS_ROOT, HEIGHT, WIDTH, Link, Main, Stage, Strip, Words
from valcon_graphics import blender, cards, drivers
from valcon_graphics.drivers import AMD, HARDWARE

TOOL = "/usr/bin/valcon-graphics"


def leave(how):
    """Let KDE ask before it ends the session. how is "Reboot" or "Logout"."""
    call = QDBusMessage.createMethodCall("org.kde.LogoutPrompt", "/LogoutPrompt", "org.kde.LogoutPrompt", f"prompt{how}")
    QDBusConnection.sessionBus().send(call)


def name_of(driver):
    return driver.short[0].upper() + driver.short[1:]


def approval(stage, text, done):
    """If a job said in its text that Secure Boot has to accept the driver, show how, and return True."""
    code = re.search(r"^Code: (\d+)$", text, re.M)
    if code:
        number = Words(code[1], "giant")
        number.setAccessibleName(f"Code: {code[1]}")
        stage.fill(Words("One more step", "title"), 8, Words("This computer only starts drivers that it knows. Let it accept "
                   "NVIDIA's driver once, with this code:", "lead"), 8, number, 14, Main("Restart now", partial(leave, "Reboot")), 8,
                   Link("Later", done), strip=Strip(*((f"Step {n}", Words(name, "value"), Words(how, "note"))
                                                      for n, (name, how) in enumerate(drivers.STEPS, 1))))
    return bool(code)


class Window(Stage):
    def __init__(self):
        super().__init__()
        screen = self.screen().availableSize()
        self.resize(min(WIDTH, round(screen.width() * .9)), min(HEIGHT, round(screen.height() * .86)))
        self.found, self.drawn_by = cards.cards(), cards.renderer()
        self.overview()

    def overview(self, note=""):
        card, nvidia = cards.fastest(), drivers.nvidia_here()
        if cards.by_processor(self.drawn_by):
            text = "The processor draws 3D here, so games and 3D programs are slow. " + drivers.too_slow(self.found)
        else:
            text = drivers.advice(card) if card else "No graphics card was found."
        restart = not drivers.waiting() and drivers.other_core()
        if restart:
            text = f"Restart the computer to change to Linux {drivers.next_core().partition('+')[0]}."
        wanted = [driver for driver in drivers.for_games() if not (card and card.virtual)]
        if drivers.waiting():
            button = (Main("Let Secure Boot accept it", self.approve) if drivers.blocked() else
                      Main("Restart", partial(leave, "Reboot")))
        elif restart:
            button = Main("Restart", partial(leave, "Reboot"))
        elif any(drivers.too_new(card) for card in self.found):
            button = Main(f"Get {HARDWARE.short}", partial(self.offer, HARDWARE))
        elif wanted and not (nvidia and wanted[-1].nvidia):
            button = Main(f"Get {wanted[-1].short}", partial(self.offer, wanted[-1]))
        elif blender.version():
            button = Main("Open Blender", partial(QProcess.startDetached, TOOL, ["blender"]))
        else:
            button = Main("Get Blender", self.offer_blender)
        self.fill(Words("Graphics", "giant"), 10, Words(text, "lead"), 26, button, 12, Link("About your card" + "s" * (len(self.found) > 1), self.show_cards), 2,
                  Words(note, "note", accent=True), strip=Strip(*self.facts()))

    def facts(self):
        """The strip: the card that games use, each driver that is added or that this computer can use, and Blender."""
        if card := cards.fastest():
            yield "Graphics card", Words(card.model, "value"), Words(drivers.brief(card), "note")
        useful = drivers.for_games() + [AMD] * cards.amd_renders() + [HARDWARE]
        for driver in drivers.DRIVERS.values():
            if state := driver.record():
                yield (name_of(driver), Words("Installed" if state["finished"] else "Not finished", "value"),
                       Link("Remove", partial(self.ask_removal, driver), f"Remove {driver.short}"))
            elif driver in useful:
                yield name_of(driver), Words("Not here", "value"), Link("Get it", partial(self.offer, driver), f"Get {driver.short}")
        if version := blender.version():
            yield "Blender", Words(version, "value"), (Link("Update", self.get_blender, "Update Blender"),
                                                       Link("Remove", self.ask_blender_removal, "Remove Blender"))
        else:
            yield "Blender", Words("Not here", "value"), Link("Get it", self.offer_blender, "Get Blender")

    def show_cards(self):
        texts = [(card.name, drivers.advice(card)) for card in self.found]
        if self.drawn_by:
            texts.append(("This desktop", f"3D is drawn by {self.drawn_by}."))
        self.open_sheet("Your graphics card" + "s" * (len(self.found) > 1), texts)

    def offer(self, driver):
        if addon.is_live():
            button = Words("Install Valcon on this computer first. It runs from its live image now, which forgets everything "
                           "at shutdown.", "lead", accent=True)
        else:
            button = Main("Get it", lambda: self.do(f"Getting {driver.short}", AS_ROOT, TOOL, "--progress", "install", driver.name))
        self.fill(Words(name_of(driver), "title"), 14, Words(driver.about, "lead"), 24, button, 12,
                  Link("What it changes", partial(self.show_changes, driver)), Link("Back", self.overview), strip=self.strip)

    def show_changes(self, driver):
        links = [Link("Read NVIDIA's terms", lambda: QDesktopServices.openUrl(QUrl(driver.terms)))] if driver.terms else []
        self.open_sheet("What it changes", ["What it adds", *drivers.changes(driver), "Before you choose",
                                            *(("", text) for text in driver.warnings), *links])

    def approve(self):
        self.do("Asking Secure Boot", AS_ROOT, TOOL, "approve")

    def ask_removal(self, driver):
        self.fill(Words(f"Remove {driver.short}", "title"), 14, Words("Valcon goes back to what it used before. Restart the "
                  "computer afterwards.", "lead"), 24,
                  Main("Remove", lambda: self.do(f"Removing {driver.short}", AS_ROOT, TOOL, "--progress", "remove", driver.name)), 12,
                  Link("Back", self.overview), strip=self.strip)

    def offer_blender(self):
        self.fill(Words("Blender", "giant"), 10, Words("3D modeling, animation and rendering. It comes from its makers, because "
                  "Debian's own version can't render on the graphics card. The download is 384 MB, and it takes 1.2 GB on your "
                  "disk.", "lead"), 24, Main("Get Blender", self.get_blender), 12, Link("Back", self.overview), strip=self.strip)

    def get_blender(self):
        self.work([TOOL, "--progress", "install", "blender"], blender.STEPS, self.finished)

    def ask_blender_removal(self):
        self.fill(Words("Remove Blender", "title"), 14, Words("Your files and your Blender settings stay.", "lead"), 24,
                  Main("Remove", lambda: self.do("Removing Blender", TOOL, "remove", "blender")), 12,
                  Link("Back", self.overview), strip=self.strip)

    def do(self, title, *command):
        """Run a command of one step. The facts stay in the strip, but nothing in it can be chosen."""
        self.strip.setEnabled(False)
        self.work(command, [(title, "", 1)], self.finished, strip=self.strip)

    def finished(self, code, text):
        if code in REFUSED:
            self.overview("Nothing was changed, because the password was not given.")
        elif code:
            self.failed(text, self.overview)
        elif not approval(self, text, self.overview):
            self.overview("Done.")
