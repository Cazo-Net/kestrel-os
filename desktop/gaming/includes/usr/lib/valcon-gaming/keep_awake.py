"""Keep the screen on until the process with this number ends, which is a game, and say once that game mode is on.

KDE counts a controller as someone at the computer only from version 6.6 on. Before that, the
screen would go dark and lock in the middle of a game.
"""
import contextlib
import os
import sys

sys.path[:0] = ["/usr/lib/valcon-apps", "/usr/lib/valcon-gaming"]

import games
from valcon_apps.awake import SCREEN, Awake

with contextlib.suppress(ProcessLookupError):  # the game has ended already
    game = os.pidfd_open(int(sys.argv[1]))
    turn = games.tell()
    Awake("Valcon Gaming", SCREEN).keep("A game is running", until=game)
