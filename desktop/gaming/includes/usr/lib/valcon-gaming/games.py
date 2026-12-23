"""Game mode: each running game has the computer to itself. It starts and ends with the game."""
import contextlib
import fcntl
import os
import pathlib
import subprocess

from valcon_apps.launch import start_unit

SETTINGS = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "valcon"
# Each is on unless the user switched it off.
OFF = SETTINGS / "game-mode-off"
QUIET = SETTINGS / "game-message-off"


def switch(off, on):
    if on:
        off.unlink(missing_ok=True)
    else:
        off.parent.mkdir(parents=True, exist_ok=True)
        off.touch()


def game_mode():
    return not OFF.exists()


def set_game_mode(on):
    switch(OFF, on)


def message():
    return not QUIET.exists()


def set_message(on):
    switch(QUIET, on)


def active():
    """True while a game has the computer to itself."""
    return bool(subprocess.run(["systemctl", "--user", "list-units", "--state=active", "--plain", "--no-legend", "valcon-game@*.service"],
                               capture_output=True, text=True).stdout.strip())


def tell():
    """Say for a moment that game mode is on. A game can be several programs, so only the first one says it.
    Returns what has to stay open as long as this program runs."""
    turn = open(pathlib.Path(os.environ["XDG_RUNTIME_DIR"]) / "valcon-game", "w")
    try:
        fcntl.flock(turn, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return turn
    if message():
        # Plasma shows it like the volume: above a full-screen game, without taking the keyboard, and it goes by itself.
        subprocess.run(["busctl", "--user", "--timeout=5", "call", "org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService",
                        "showText", "ss", "input-gaming", "Game mode is on"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return turn


def wine_servers():
    """The numbers of Wine's servers, one for each set of Windows folders that is in use."""
    found = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "wineserver"], capture_output=True, text=True).stdout
    return set(found.split())


def look_after(process, games, also=lambda: None):
    """Wait until this process ends. games says which processes need the whole computer meanwhile. also is called every few seconds."""
    helped = set()
    while True:
        now = games() if game_mode() else set()
        for game in now - helped:
            start_unit("valcon-game", game)
        helped = now
        also()
        with contextlib.suppress(subprocess.TimeoutExpired):
            return process.wait(3 if helped else 1)  # soon there for a new game, and out of the way of one that runs
