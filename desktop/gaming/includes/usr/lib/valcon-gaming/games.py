"""Give each running game the computer to itself. This is for the gaming account."""
import contextlib
import os
import subprocess

from valcon_apps.launch import start_unit


def wine_servers():
    """The numbers of Wine's servers, one for each set of Windows folders that is in use."""
    found = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "wineserver"], capture_output=True, text=True).stdout
    return set(found.split())


def look_after(process, games):
    """Wait until this process ends. games says which processes need the whole computer meanwhile."""
    helped = set()
    while True:
        now = games()
        for game in now - helped:
            start_unit("valcon-game", game)
        helped = now
        with contextlib.suppress(subprocess.TimeoutExpired):
            return process.wait(3)
