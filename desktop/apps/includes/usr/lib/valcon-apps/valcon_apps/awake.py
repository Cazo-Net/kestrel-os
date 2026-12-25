"""Keep the computer awake for work that goes on without the user.

After 15 minutes without keyboard and mouse, KDE puts a computer to sleep, but never a virtual
machine. This holds off only that: pressing Sleep or closing a laptop still works. With two people
logged in, KDE goes by the one whose desktop is in front.

    python3 awake.py WHO WHY    # until it is stopped
"""
import functools
import sys

SLEEP, SCREEN = "org.freedesktop.PowerManagement.Inhibit", "org.freedesktop.ScreenSaver"
PLACES = {SLEEP: "/org/freedesktop/PowerManagement/Inhibit", SCREEN: "/ScreenSaver"}


def gio():
    """Only when it is needed: loading it takes 40 ms, and most apps start without holding anything."""
    from gi.repository import Gio, GLib
    return Gio, GLib


@functools.cache
def bus():
    """One connection for the whole program, because KDE takes everything back when it closes."""
    Gio, _ = gio()
    return Gio.bus_get_sync(Gio.BusType.SESSION)


class Awake:
    """who is the name in KDE's list of what keeps the computer awake. With SCREEN, the screen stays on too."""

    def __init__(self, who, what=SLEEP):
        self.who, self.what, self.number = who, what, None

    def hold(self, why):
        if self.number is None:
            self.number = self.ask("Inhibit", "(ss)", self.who, why)

    def let_go(self):
        if self.number is not None:
            self.ask("UnInhibit", "(u)", self.number)
            self.number = None

    def keep(self, why, until=None):
        """Hold until this file can be read or, without one, until the program is stopped. KDE's power service forgets
        who asked when it starts again, for example after a crash, so this asks it again then."""
        Gio, GLib = gio()

        def again(*_):
            self.number = None
            self.hold(why)

        loop = GLib.MainLoop()
        Gio.bus_watch_name_on_connection(bus(), SLEEP, Gio.BusNameWatcherFlags.NONE, again, None)
        if until is not None:
            GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, until, GLib.IOCondition.IN, lambda *_: loop.quit())
        loop.run()

    def ask(self, method, types, *values):
        Gio, GLib = gio()
        try:
            answer = bus().call_sync(self.what, PLACES[self.what], self.what, method, GLib.Variant(types, values), None,
                                     Gio.DBusCallFlags.NONE, 5000, None)
            return answer.unpack()[0] if method == "Inhibit" else None
        except GLib.Error as error:  # such as on a desktop without KDE's power service
            print(f"The computer may go to sleep: {error.message}", file=sys.stderr)


if __name__ == "__main__":
    Awake(sys.argv[1]).keep(sys.argv[2])
