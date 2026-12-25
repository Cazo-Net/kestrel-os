"""The Game Engines window. /usr/bin/valcon-engines does the work; this only calls it."""
from functools import partial

from PySide6.QtCore import QProcess, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog

from valcon_apps import addon
from valcon_apps.job import REFUSED
from valcon_apps.scene import HEIGHT, WIDTH, Link, Main, Stage, Strip, Words
from valcon_engines import unity, unreal

TOOL = "/usr/bin/valcon-engines"
STORE = "/usr/bin/valcon-store"


class Window(Stage):
    picture = "chip"

    def __init__(self):
        super().__init__()
        screen = self.screen().availableSize()
        self.resize(min(WIDTH, round(screen.width() * .9)), min(HEIGHT, round(screen.height() * .86)))
        self.overview()

    def overview(self, note=""):
        hub, engine = unity.version(), unreal.version()
        choices = [("Open Unity Hub", partial(self.start, "unity")) if hub else ("Get Unity Hub", self.offer_unity),
                   ("Open Unreal Engine", partial(self.start, "unreal")) if engine else ("Get Unreal Engine", self.offer_unreal)]
        choices.sort(key=lambda choice: not choice[0].startswith("Open"))  # what is here comes first
        first, second = Main(*choices[0]), Link(*choices[1])
        self.fill(Words("Game Engines", "giant"), 10, Words("Unity and Unreal Engine come from their makers, who want you to sign in and accept "
                  "their terms yourself. Valcon puts them in place, with what they need to run fast.", "lead"), 26, first, 12, second, 2,
                  Words(note, "note", accent=True), strip=Strip(*self.facts(hub, engine)))

    def facts(self, hub, engine):
        if hub:
            yield "Unity Hub", Words(hub, "value"), Link("Remove", self.ask_unity_removal, "Remove Unity Hub")
        else:
            yield "Unity Hub", Words("Not here", "value"), Link("Get it", self.offer_unity, "Get Unity Hub")
        if engine:
            spare = [Link("Delete the zip file", partial(self.ask_zip, path), "Delete Epic's zip file")
                     for path in [zip[2] for zip in unreal.zips()[0]][:1]]
            yield "Unreal Engine", Words(engine, "value"), (Link("Newer one", self.offer_unreal, "Add a newer Unreal Engine"),
                                                            Link("Remove", self.ask_unreal_removal, "Remove Unreal Engine"), *spare)
        else:
            yield "Unreal Engine", Words("Not here", "value"), Link("Get it", self.offer_unreal, "Get Unreal Engine")
        for name in ("Godot", "Blender"):
            yield name, Words("In Valcon Store", "value"), Link("Show it", partial(QProcess.startDetached, STORE, [f"--find={name}"]), f"Show {name} in Valcon Store")

    def start(self, name):
        QProcess.startDetached(TOOL, ["start", name])
        self.overview("Opening. The first start can take a while.")

    def offer_unity(self):
        if addon.is_live():
            button = Words("Install Valcon on this computer first. It runs from its live image now, which forgets everything "
                           "at shutdown.", "lead", accent=True)
        else:
            button = Main("Get Unity Hub", lambda: self.work([TOOL, "--progress", "install", "unity"], unity.STEPS, self.finished))
        self.fill(Words("Unity Hub", "giant"), 10, Words("From Unity's own package source, so its updates come with your others. It is not "
                  "open source. In the Hub you sign in, accept Unity's terms, and add an editor, which takes 10 GB or more.", "lead"),
                  24, button, 12, Link("Back", self.overview), strip=self.strip)

    def offer_unreal(self):
        found, coming = unreal.zips()
        if found:
            button = Main("Add Unreal Engine", partial(self.get_unreal, None))
            text = f"Found in Downloads: {max(found)[2].name}. Unpacking takes a few minutes, and about three times the size of the zip file on your disk."
        else:
            button = Main("Open Epic's page", lambda: QDesktopServices.openUrl(QUrl(unreal.PAGE)))
            text = ("Your browser is still downloading it. Come back when it has finished." if coming else
                    "Epic Games gives Unreal Engine only to people who signed in and accepted its license. Sign in on Epic's page, "
                    "download the newest Linux_Unreal_Engine zip file into Downloads, and come back here.")
        self.fill(Words("Unreal Engine", "giant"), 10, Words(text, "lead"), 24, button, 12, Link("Choose the zip file", self.choose_zip),
                  Link("Look again", self.offer_unreal), Link("Back", self.overview), strip=self.strip)

    def choose_zip(self):
        path, _ = QFileDialog.getOpenFileName(self, "Epic's zip file", "", "Zip files (*.zip)")
        if path:
            self.get_unreal(path)

    def get_unreal(self, path):
        self.work([TOOL, "--progress", "install", "unreal", *([path] if path else [])], unreal.STEPS, self.finished)

    def ask_zip(self, path):
        def delete():
            path.unlink(missing_ok=True)
            self.overview("The zip file was deleted.")
        self.fill(Words("Delete the zip file", "title"), 14, Words(f"Unreal Engine no longer needs {path.name}, which takes "
                  f"{path.stat().st_size / 10**9:.0f} GB. You can get it from Epic Games again.", "lead"), 24, Main("Delete", delete), 12,
                  Link("Back", self.overview), strip=self.strip)

    def ask_unity_removal(self):
        self.ask_removal("Unity Hub", "unity", "Your projects stay, and so do the editors that the Hub added.")

    def ask_unreal_removal(self):
        self.ask_removal("Unreal Engine", "unreal", "Your projects stay.")

    def ask_removal(self, title, name, text):
        self.fill(Words(f"Remove {title}", "title"), 14, Words(text, "lead"), 24,
                  Main("Remove", lambda: self.do(f"Removing {title}", TOOL, "remove", name)), 12, Link("Back", self.overview), strip=self.strip)

    def do(self, title, *command):
        self.strip.setEnabled(False)
        self.work(command, [(title, "", 1)], self.finished, strip=self.strip)

    def finished(self, code, text):
        if code in REFUSED or "the password was not given" in text:
            self.overview("Nothing was changed, because the password was not given.")
        elif code:
            self.failed(text, self.overview)
        else:
            self.overview("Done.")
