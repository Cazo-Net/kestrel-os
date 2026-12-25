"""Lets an app have one window: a second start shows the one that is open. They meet on the session bus."""
import sys

from PySide6.QtCore import ClassInfo, QObject, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface, QDBusMessage

INTERFACE = "com.cazonet.valcon.App"


def page():
    """The page that the command line asks for, as in --traffic."""
    return next((a[2:] for a in sys.argv[1:] if a.startswith("--")), "")


@ClassInfo({"D-Bus Interface": INTERFACE})
class Door(QObject):
    """Where other starts of the app knock. Every program of the user can do that, so it only shows a page."""

    def __init__(self):
        super().__init__()
        self.window, self.knock = None, None
        self.bus = QDBusConnection.sessionBus()
        self.bus.registerObject("/", self, QDBusConnection.RegisterOption.ExportAllSlots)

    def shown_by_another(self, name, token=""):
        """Take the app's name on the bus. If another window has it, ask that one to show itself."""
        service = "com.cazonet." + name.replace("-", ".")
        if not self.bus.isConnected() or self.bus.registerService(service):
            return False
        other = QDBusInterface(service, "/", INTERFACE, self.bus)
        other.setTimeout(10_000)
        return other.call("Open", page(), token).type() == QDBusMessage.MessageType.ReplyMessage

    def leave(self, name):
        """Give the name back, so that another window can take it."""
        self.bus.unregisterService("com.cazonet." + name.replace("-", "."))

    def lead_to(self, window):
        """From now on there is a window. Someone may have knocked while it was made."""
        self.window = window
        if self.knock:
            window.come(*self.knock)

    @Slot(str, str)
    def Open(self, page, token):
        self.knock = page, token[:200]
        if self.window:
            self.window.come(*self.knock)
