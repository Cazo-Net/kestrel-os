"""The part of the gaming account's window that is about Windows games from files, and about Battle.net."""
import pathlib
from functools import partial

from PySide6.QtWidgets import QFileDialog

import bridges
import can_run
import proton
import steam
from valcon_apps.scene import Field, Link, Main, Switch, Words

HOME = pathlib.Path.home()
PROGRAMS = "Windows programs (*.exe *.msi *.EXE *.MSI);;All files (*)"


class ProtonPages:
    """Home shows these when the user turns to Windows games. self.game is the one that the page is about."""

    def opens(self):
        """The name of what the page can open."""
        if self.launcher is proton and (game := self.game or next(iter(proton.games()), None)):
            return game.name
        return self.launcher.NAME

    def show_windows_games(self, problem, runs):
        games = proton.games()
        # Read again, because installing it changed what is known.
        self.game = game = next((g for g in games if self.game and g.key == self.game.key), None) or next(iter(games), None)
        links = [Link("Steam and other stores", partial(self.turn_to, steam))]
        if runs:
            self.game = next(iter(games), None)
            text = f"{self.opens()} is open. Alt + Tab goes to it. If there is nothing to see of it, close it here."
            return self.offer(problem or text, Main("Close it", self.close_game), links, accent=bool(problem))
        if not proton.ready():
            text = "Play Windows games that you have as files, and Blizzard's games through Battle.net, without Steam. The first time, " \
                   "it is a 0.8 GB download."
            return self.offer(problem or text, Main("Try again" if problem else "Get it", self.fetch), links, accent=bool(problem))
        if not proton.current():
            links.insert(0, Link("Get the newer version of what runs them", self.fetch))
        elif problem and self.damaged:
            links.insert(0, Link("Get what runs them again", self.fetch))
        if not game:
            text = "Add a game from its installer or from its folder, or get Battle.net."
            return self.offer(problem or text, Main("Add a game", self.ask_file), links, accent=bool(problem))
        links[:0] = [Link("Add a game", self.ask_file), *([Link("Your games", self.show_games)] if len(games) > 1 else []),
                     Link(f"Change {game.name}", self.show_game)]
        file = game.start or game.setup
        if not game.start and game.programs():
            text, button = f"Choose what starts {game.name}. If its installer was stopped, run it again.", Main("Choose", self.show_programs)
        elif not file or not pathlib.Path(file).exists():
            text, button = f"{game.name} is not where it was.", Main("Find it", self.find_program)
        elif game.start:
            text, button = f"{game.name} is ready.", Main("Play", self.play)
            listed = can_run.by_name(game.name)
            if listed and listed.status in ("refuses", "fails"):  # no part for Linux helps then
                text += f" {can_run.short(listed)}. What you play alone may still work."
            elif missing := bridges.missing(game.folder, file):
                guard = missing[0].guard
                text = f"{game.name} uses {guard}. Its part for Linux is free and comes from Valve, through Steam. When Steam has it, come back here."
                button = Main("Get it in Steam", partial(self.open_in_steam, bridges.page(missing[0]), f"It brings {guard}'s part for Linux."))
                links.insert(0, Link("Play without it", self.play))
        else:
            text = f"{game.name} is not installed yet. When its installer asks where, keep what it says."
            button = Main("Install", self.play)
        self.offer(problem or text, button, links, accent=bool(problem))

    def close_game(self):
        self.button.setEnabled(False)
        self.button.setText("Closing")
        proton.close()  # the window sees when it has ended

    def turn_to_game(self, game):
        self.game = game
        self.show_state()

    def show_games(self):
        self.open_sheet("Your games", [Link(game.name, partial(self.turn_to_game, game)) for game in sorted(
            proton.games(), key=lambda game: game.name.casefold())])

    def choose_file(self, title, folder):
        return QFileDialog.getOpenFileName(self, title, str(folder), PROGRAMS)[0]

    def ask_file(self):
        has_battlenet = any(game.name == proton.BATTLENET for game in proton.games())
        self.fill(Words("Add a game", "title"), 12, Words("Choose the game's installer. If the game needs none, choose the program that "
                  "starts it.", "lead"), 26, Main("Choose a file", self.ask_name), 12,
                  *([] if has_battlenet else [Link("Get Battle.net, for World of Warcraft and Diablo", self.fetch_battlenet)]),
                  Link("Back", self.show_state), strip=self.strip)

    def ask_name(self):
        downloads = HOME / "Downloads"
        if not (file := self.choose_file("Choose the game or its installer", downloads if downloads.is_dir() else HOME)):
            return
        name, installs = proton.guess(file)
        field, kind = Field("Name of the game"), Switch("This file installs the game", installs)
        go = Main("Add it", lambda: self.turn_to_game(proton.add(field.text(), file, kind.isChecked())))
        field.textChanged.connect(lambda text: go.setEnabled(bool(text.strip())))
        field.setText(name)
        go.setEnabled(bool(name))
        field.returnPressed.connect(go.click)
        self.fill(Words("Its name", "title"), 12, Words("Write it as its maker does. Some games need fixes to run well, and they are "
                  "found by this name.", "lead"), 20, field, 10, kind, 14, go, 8, Link("Back", self.ask_file), strip=self.strip)

    def fetch_battlenet(self):
        steps = [] if proton.current() else [(f"Getting {proton.NAME}", proton.NAME, 200)]
        self.fetch("battlenet", [*steps, (f"Getting {proton.BATTLENET}", proton.BATTLENET, 1)])

    def show_programs(self):
        """What the game's installer left to choose from."""
        self.open_sheet("What starts the game?", [
            *(Link(name, partial(self.set_program, file)) for name, file in self.game.programs().items()),
            Link("Another program", self.find_program), *self.again()])

    def again(self):
        game = self.game
        possible = game.setup and (game.start or game.programs()) and pathlib.Path(game.setup).exists()  # else the page offers it
        return [Link("Run its installer again", self.install_again)] if possible else []

    def set_program(self, file):
        self.game.save(start=str(file))
        self.show_state()

    def find_program(self):
        drive = self.game.folder / "drive_c"
        if file := self.choose_file(f"Choose what starts {self.game.name}", drive if drive.is_dir() else HOME):
            self.set_program(file)

    def show_game(self):
        game = self.game
        self.fill(Words(game.name, "title"), 12, Words(f"It lives in {str(game.folder).replace(str(HOME), '~')}.", "lead"), 20,
                  Link("Choose what starts it", self.show_programs if game.programs() else self.find_program),
                  *self.again(),
                  Link("Remove it", self.ask_to_remove), 12, Link("Back", self.show_state), strip=self.strip)

    def install_again(self):
        self.show_state()
        self.play("again")

    def ask_to_remove(self):
        self.fill(Words(f"Remove {self.game.name}?", "title"), 12, Words("Its small Windows is deleted for good, with the saves and all "
                  "that was installed in it. The file that you added stays.", "lead", accent=True), 26,
                  Main("Remove it", self.remove_game), 12, Link("Back", self.show_game), strip=self.strip)

    def remove_game(self):
        self.game.remove()
        self.game = None
        self.show_state()
