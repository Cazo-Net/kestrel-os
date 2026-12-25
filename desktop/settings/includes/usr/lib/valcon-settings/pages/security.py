"""Firewall, screen lock and what the computer remembers."""
import json

from PySide6.QtWidgets import QHBoxLayout, QSpinBox, QWidget

from system import Failed, as_admin, call, has, open_app, owner_agrees, read_bool, read_int, run, write
from widgets import Choice, Page, Row, Switch, button, in_background

LOCK_TIMES = ((1, "1 minute"), (2, "2 minutes"), (5, "5 minutes"), (10, "10 minutes"), (15, "15 minutes"), (30, "30 minutes"), (0, "Never"))


def firewall():
    return run("systemctl", "is-active", "firewalld.service", check=False) == "active"


def ports():
    """Ports that other computers may reach. firewall-cmd would ask for the password only to show them."""
    wall = "org.fedoraproject.FirewallD1"
    try:
        zone = call(wall, "/org/fedoraproject/FirewallD1", wall, "getDefaultZone", system=True)
        return ["/".join(port) for port in call(wall, "/org/fedoraproject/FirewallD1", f"{wall}.zone", "getPorts", "s", zone, system=True)]
    except Failed:
        return []


def strict():
    """What security mode reports, or None when it is not installed."""
    if not has("valcon-security"):
        return None
    try:
        return json.loads(run("pkexec", "/usr/bin/valcon-security", "check", "--json"))
    except (Failed, ValueError):
        return {}


def lock_after():
    return read_int("kscreenlockerrc", "Daemon", "Timeout", default=5) if read_bool("kscreenlockerrc", "Daemon", "Autolock", default=True) else 0


def set_lock(minutes):
    if minutes == 0:
        owner_agrees()
    write("kscreenlockerrc", "Daemon", "Autolock", minutes > 0)
    if minutes:
        write("kscreenlockerrc", "Daemon", "Timeout", minutes)
    reload_lock()


def set_wake_lock(on):
    if not on:
        owner_agrees()
    write("kscreenlockerrc", "Daemon", "LockOnResume", on)
    reload_lock()


def reload_lock():
    run("busctl", "--user", "call", "org.freedesktop.ScreenSaver", "/ScreenSaver", "org.kde.screensaver", "configure")


class Security(Page):
    name, title, icon, again = "security", "Protection", "lock-symbolic", 30
    also = ("firewall", "privacy", "lock")
    note = "Firewall, screen lock and what this computer remembers. Changes that make it less safe ask for your password."
    words = "firewall lock privacy password protection port safe defender antivirus virus"
    more = (("kcm_firewall", "Every firewall rule"), ("kcm_screenlocker", "Look of the lock screen"), ("kcm_recentFiles", "What the desktop remembers"),
            ("kcm_feedback", "Reports to KDE"), ("kcm_baloofile", "File search index"), ("kcm_kded", "Background services"))

    def build(self):
        card = self.card()
        self.strict = card.row("Security mode", "Turns on every protection at once.",
                               button("Open", lambda: self.do(lambda: open_app("valcon-security", "window"))), words="lockdown hardening")
        self.private = card.row("Privacy", "VPN, private browsing and blocking traffic outside the VPN.",
                                button("Open", lambda: self.do(lambda: open_app("valcon-privacy", "window"))), words="vpn tor anonymous")
        card = self.card("Firewall")
        self.wall = card.row("Firewall", "", Switch(), words="block incoming firewalld")
        self.wall.control.chosen.connect(self.turn_wall)
        self.open_ports = self.card()
        entry = QWidget()
        line = QHBoxLayout(entry)
        line.setContentsMargins(0, 0, 0, 0)
        self.number = QSpinBox()
        self.number.setRange(1, 65535)
        self.number.setValue(4444)
        self.number.setAccessibleName("Port number")
        self.kind = Choice((("tcp", "TCP"), ("udp", "UDP")))
        self.kind.setMinimumWidth(80)
        self.kind.setAccessibleDescription("TCP or UDP")
        for part in (self.number, self.kind, button("Allow", self.allow)):
            line.addWidget(part)
        card = self.card()
        self.add = card.row("Open a port", "Needed when another computer connects to yours, such as a listener in a test or a web server.",
                            entry, words="listener reverse shell metasploit server allow incoming", advanced=True)
        card = self.card()
        self.lock = card.row("Lock the screen after", "", Choice(LOCK_TIMES), words="idle timeout password screen saver screensaver")
        self.lock.control.chosen.connect(self.set_lock)
        self.wake = card.row("Ask for the password after sleep", "", Switch(), words="resume wake lock", advanced=True)
        self.wake.control.chosen.connect(self.set_wake)
        card = self.card("What this computer remembers")
        self.recent = card.row("Recent files", "The launcher and the file manager show them.", Switch(), words="history activity", advanced=True)
        self.recent.control.chosen.connect(lambda on: self.do(lambda: self.set_recent(on)))
        self.clips = card.row("Clipboard after a restart", "Keeps what you copied, passwords too.", Switch(), words="copy paste klipper history", advanced=True)
        self.clips.control.chosen.connect(lambda on: self.do(lambda: write("klipperrc", "General", "KeepClipboardContents", on)))
        self.shown = self.mode = None
        self.asking = self.held = False
        self.strict.set_available(has("valcon-security"))

    def set_recent(self, on):
        write("kactivitymanagerdrc", "Plugins", "org.kde.ActivityManager.ResourceScoringEnabled", on)
        run("systemctl", "--user", "restart", "plasma-kactivitymanagerd.service")

    def load(self):
        return {"privacy": has("valcon-privacy"), "wall": firewall(), "ports": ports(), "lock": lock_after(),
                "wake": read_bool("kscreenlockerrc", "Daemon", "LockOnResume", default=True),
                "recent": read_bool("kactivitymanagerdrc", "Plugins", "org.kde.ActivityManager.ResourceScoringEnabled", default=True),
                "clips": read_bool("klipperrc", "General", "KeepClipboardContents", default=True)}

    def show_state(self, state):
        self.held = self.mode == "on"
        if not self.asking:
            self.asking = True
            in_background(strict, self.show_strict)     # it looks at every protection, so nothing waits for it
        self.private.set_available(state["privacy"])
        self.wall.control.show_value(state["wall"])
        self.wall.set_note("On. Other computers can't connect to this one, except to the ports below." if state["wall"] else
                           "Off. Other computers can reach every program that listens on this one.")
        self.add.set_available(state["wall"])
        self.open_ports.set_available(state["wall"])
        unknown = self.strict.available and self.mode is None
        if (state["ports"], self.held, unknown) != self.shown:
            self.shown = state["ports"], self.held, unknown
            note = "Closed while security mode is on" if self.held else "" if unknown else "Open to other computers"
            self.open_ports.replace_rows([Row(f"Port {port.replace('/', ', ').upper()}", note, button(
                "Close", lambda p=port: self.do(lambda: as_admin("port", "remove", p))), icon="network") for port in state["ports"]])
        self.lock.control.show_value(state["lock"], f"{state['lock']} minutes")
        self.lock.control.setEnabled(not self.held)
        self.lock.set_note("Set by security mode" if self.held else "")
        self.wake.control.show_value(state["wake"])
        self.recent.control.show_value(state["recent"])
        self.clips.control.show_value(state["clips"])

    def show_strict(self, found, _error):
        self.asking = False
        self.strict.set_available(found is not None)
        mode = (found or {}).get("mode", "unknown")
        self.strict.set_note({"on": "On", "off": "Off", "paused": "Paused"}.get(mode, "Unknown") + ". Turns on every protection at once.")
        if mode != self.mode:
            self.mode = mode
            self.refresh()

    def turn_wall(self, on):
        if on or self.sure("Turn the firewall off?", "Every program on this computer that listens for connections can then be reached "
                           "from the network you are on. To let one program through, open its port instead.", "Turn off"):
            self.do(lambda: as_admin("firewall", "on" if on else "off"))
        else:
            self.refresh()

    def allow(self):
        self.do(lambda: as_admin("port", "allow", f"{self.number.value()}/{self.kind.value()}"))

    def set_lock(self, minutes):
        if minutes or self.sure("Never lock the screen by itself?", "Anyone who finds this computer unattended can use it and read your files.", "Never lock"):
            self.do(lambda: set_lock(minutes))
        else:
            self.refresh()

    def set_wake(self, on):
        if on or self.sure("Wake without a password?", "Anyone who opens this computer can use it and read your files.", "Don't ask"):
            self.do(lambda: set_wake_lock(on))
        else:
            self.refresh()
