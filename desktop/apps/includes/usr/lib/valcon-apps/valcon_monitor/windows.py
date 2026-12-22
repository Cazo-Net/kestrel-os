"""Hears from KWin which processes have a window."""
from pathlib import Path

from PySide6.QtCore import ClassInfo, QObject, Slot
from PySide6.QtDBus import QDBus, QDBusConnection, QDBusMessage

SCRIPT = Path(__file__).with_name("windows.js")
NAME = "valcon-monitor"


@ClassInfo({"D-Bus Interface": "com.cazonet.valcon.Windows"})
class Windows(QObject):
    """pids is None until KWin has answered, and where it can't."""

    def __init__(self, changed):
        super().__init__()
        self.pids, self.changed, self.on, self.bus = None, changed, False, QDBusConnection.sessionBus()

    @Slot(str)
    def Tell(self, pids):
        """Called by KWin. Another program could call this too, so it changes nothing but a mark in the list."""
        if self.on:
            self.pids = {int(p) for p in pids[:100_000].split() if p.isdecimal()}
            self.changed()

    def ask(self, method, *arguments, wait=False):
        message = QDBusMessage.createMethodCall("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", method)
        message.setArguments(arguments)
        message.setAutoStartService(False)
        self.bus.call(message, QDBus.CallMode.Block if wait else QDBus.CallMode.NoBlock, 500)

    def start(self):
        if not self.on:
            self.on = self.bus.registerObject("/Windows", self, QDBusConnection.RegisterOption.ExportAllSlots)
            self.ask("unloadScript", NAME)   # from a monitor that could not clean up
            self.ask("loadScript", str(SCRIPT), NAME)
            self.ask("start")

    def stop(self):
        if self.on:
            self.on, self.pids = False, None
            self.ask("unloadScript", NAME, wait=True)
            self.bus.unregisterObject("/Windows")
