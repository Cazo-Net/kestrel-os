"""Keep the screen on until the process with this number ends, which is a game.

KDE counts a controller as someone at the computer only from version 6.6 on. Before that, the
screen would go dark and lock in the middle of a game.
"""
import os
import select
import sys

sys.path.insert(0, "/usr/lib/valcon-apps")
from valcon_apps.awake import SCREEN, Awake

Awake("Steam", SCREEN).hold("A game is running")
try:
    select.select([os.pidfd_open(int(sys.argv[1]))], [], [])
except ProcessLookupError:
    pass  # the game has ended already
