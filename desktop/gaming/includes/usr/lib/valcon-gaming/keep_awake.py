"""Get the screen ready for a game, keep it on until the process with this number ends, and say once that game mode is on.
If the game was closed because memory ran out, say that too.

KDE counts a controller as someone at the computer only from version 6.6 on. Before that, the
screen would go dark and lock in the middle of a game.
"""
import contextlib
import os
import pathlib
import subprocess
import sys

sys.path[:0] = ["/usr/lib/valcon-apps", "/usr/lib/valcon-gaming"]

import frames
import games
from valcon_apps.awake import SCREEN, Awake

with contextlib.suppress(ProcessLookupError, FileNotFoundError):  # the game has ended already
    game = os.pidfd_open(int(sys.argv[1]))
    unit = next((part for part in reversed(pathlib.Path(f"/proc/{sys.argv[1]}/cgroup").read_text().strip().split("/"))
                 if part.endswith((".scope", ".service"))), "")
    turn = games.tell()
    frames.follow_games()  # not every game comes from Valcon's own windows
    Awake("Valcon Gaming", SCREEN).keep("A game is running", until=game)
    subprocess.run(["/usr/bin/valcon-rescue", "game", unit])
