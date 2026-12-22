"""Keep the screen on until the process with this number ends, which is a game.

KDE counts a controller as someone at the computer only from version 6.6 on. Before that, the
screen would go dark and lock in the middle of a game.
"""
import os
import select
import sys

from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SESSION)
bus.call_sync("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver", "Inhibit",
              GLib.Variant("(ss)", ("Steam", "A game is running")), None, Gio.DBusCallFlags.NONE, -1)
try:
    select.select([os.pidfd_open(int(sys.argv[1]))], [], [])  # KDE takes it back when this program ends
except ProcessLookupError:
    pass  # the game has ended already
