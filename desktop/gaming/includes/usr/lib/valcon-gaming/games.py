"""Game mode: each running game has the computer to itself. It starts and ends with the game."""
import contextlib
import os
import pathlib
import subprocess

from valcon_apps.launch import start_unit

OFF = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "valcon/game-mode-off"


def game_mode():
    """True unless the user switched it off."""
    return not OFF.exists()


def set_game_mode(on):
    if on:
        OFF.unlink(missing_ok=True)
    else:
        OFF.parent.mkdir(parents=True, exist_ok=True)
        OFF.touch()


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
            return process.wait(3)
