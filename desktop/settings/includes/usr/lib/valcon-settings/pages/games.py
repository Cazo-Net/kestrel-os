"""Game mode, how games draw, and all games in one list. Gaming does the work."""
import sys

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QWidget

from system import Failed, later, open_app
from widgets import Choice, Page, Row, Segments, Switch, button

sys.path += [folder for folder in ("/usr/lib/valcon-apps", "/usr/lib/valcon-gaming") if folder not in sys.path]
can_run, frames, games, library, sandboxed = map(later, ("can_run", "frames", "games", "library", "sandboxed"))

TOOL = "/usr/bin/valcon-gaming"


def added(path):
    try:
        library.add(path)
    except library.Problem as problem:
        raise Failed(str(problem)) from None


class Games(Page):
    name, title, icon = "games", "Games", "input-gaming"
    also = ("gaming", "game-mode", "steam")
    note = "Valcon notices a game by itself. All of it can be changed here."
    words = "gaming play steam proton epic fps frames game mode"

    def build(self):
        self.monitors = []
        card = self.card("While you play")
        self.mode = card.row("Game mode", "", Switch(), words="automatic detect full power performance screen on backups wait")
        self.mode.control.chosen.connect(lambda on: self.do(lambda: games.set_game_mode(on)))
        self.notice = card.row("Say when it starts", "A small message that goes away by itself.", Switch(), words="notification popup show")
        self.notice.control.chosen.connect(lambda on: self.do(lambda: games.set_message(on)))
        self.limit = card.row("Frame limit", "", Segments([], room=22),
                              words="fps hz steam frames a second")
        self.limit.control.chosen.connect(lambda n: self.do(lambda: frames.set_hud(n, frames.hud()[1])))
        self.counter = card.row("Frame counter", "For games in Steam. Right Shift + F12 shows and hides it.", Switch(), words="fps mangohud")
        self.counter.control.chosen.connect(lambda on: self.do(lambda: frames.set_hud(frames.hud()[0], on)))
        self.games = self.card("Your games", icon="device-gamepad-2")
        card = self.card("Add a game")
        self.other = card.row("An app that you have", "Game mode then starts with it.", Choice(), words="mark detect")
        self.other.control.chosen.connect(lambda app: app and self.do(lambda: library.choose(app, True)))
        card.row("A file", "It can open your files, like any program that you start.", button("Choose", self.add), words="add appimage program")
        card = self.card("Steam and more")
        card.row("Does my game run?", "Look up a game that you play online. Its anti-cheat decides.",
                 button("Look up", lambda: self.do(lambda: open_app(TOOL, "can-run"))), words="anti-cheat easy battleye fortnite valorant refuse linux")
        self.steam = card.row("Steam", "", button("", lambda: self.do(lambda: open_app(TOOL, "steam"))), words="valve store")
        card.row("Epic, GOG, Battle.net and GeForce NOW", "They run in an account of their own.",
                 button("Open", lambda: self.do(lambda: open_app(TOOL, "window"))), words="heroic nvidia separate account")
        card.row("Graphics driver", "Which one this computer uses for games.", button("Open", lambda: self.do(lambda: open_app("/usr/bin/valcon-graphics", "window"))),
                 words="nvidia amd intel card")

    def add(self):
        path, _kind = QFileDialog.getOpenFileName(self, "The file that starts the game", str(library.HOME))
        if path:
            self.do(lambda: added(path))

    def load(self):
        mine, others = library.games()
        limit, counter = frames.hud()
        trouble = {game.key: words for game in mine if game.kind == "steam" and (words := can_run.in_a_word(game.key))}
        self.monitors = frames.ask() or self.monitors  # KDE doesn't answer when it is busy
        return {"mode": games.game_mode(), "message": games.message(), "active": games.active(), "limit": limit, "limits": frames.limits(self.monitors, limit),
                "waits": max((m.speed for m in self.monitors if m.will_follow()), default=0), "counter": counter,
                "games": mine, "trouble": trouble, "others": others, "steam": sandboxed.STEAM.ready()}

    def row_of(self, game, trouble):
        where = {"steam": f"In Steam. {trouble}." if trouble else "In Steam", "own": "You added it", "menu": ""}[game.kind]
        both = QWidget()
        line = QHBoxLayout(both)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        if game.kind != "steam":  # Steam removes its own
            words = "Remove" if game.kind == "own" else "Not a game"
            line.addWidget(button(words, lambda: self.do(lambda: library.remove(game))))
        play = button("Play", lambda: self.do(lambda: open_app(*library.play(game))), main=True)
        play.setAccessibleName(f"Play {game.name}")
        line.addWidget(play)
        return Row(game.name, where, both, icon="device-gamepad-2")

    def show_state(self, state):
        self.mode.control.show_value(state["mode"])
        self.mode.set_note("On now, and off again when the game ends." if state["active"] else
                           "Starts and ends with each game: full power, the screen stays on, and backups wait.")
        self.notice.control.show_value(state["message"])
        self.notice.set_available(state["mode"])
        self.limit.control.set_options([(n, str(n) if n else "None") for n in state["limits"]])
        self.limit.control.show_value(state["limit"])
        self.limit.set_note("In frames a second, for games in Steam. " + (
            f"Your screen can wait for each frame, but only below {state['waits']:.0f} Hz." if state["waits"] else "It works at once."))
        self.counter.control.show_value(state["counter"])
        self.steam.set_note("Opens like any app." if state["steam"] else "It comes straight from Valve, a 2 GB download.")
        self.steam.control.setText("Open" if state["steam"] else "Get Steam")
        others = sorted(state["others"].items(), key=lambda other: other[1].lower())
        self.other.control.set_options([("", "Choose"), *others])
        self.other.control.show_value("")
        if state["games"] != getattr(self, "shown", None):  # a button that is being pressed stays where it is
            self.shown = state["games"]
            self.games.replace_rows([self.row_of(game, state["trouble"].get(game.key)) for game in self.shown] or
                                    [Row("No games yet", "What you install in Steam or in Matjon, the store, shows up here.", icon="device-gamepad-2")])
