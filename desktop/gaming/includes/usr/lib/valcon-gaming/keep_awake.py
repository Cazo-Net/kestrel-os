"""Keep the screen on until the process with this number ends, which is a game.

KDE counts a controller as someone at the computer only from version 6.6 on. Before that, the
screen would go dark and lock in the middle of a game.
"""
import contextlib
import os
import sys

sys.path.insert(0, "/usr/lib/valcon-apps")
from valcon_apps.awake import SCREEN, Awake

with contextlib.suppress(ProcessLookupError):  # the game has ended already
    Awake("Steam", SCREEN).keep("A game is running", until=os.pidfd_open(int(sys.argv[1])))
