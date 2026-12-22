"""Updates of the system and its programs, through Debian's package manager."""
import datetime
import pathlib
import re

from system import as_admin, has, run
from widgets import Page, Row, Switch, button

LISTS = pathlib.Path("/var/lib/apt/lists")
RESTART = pathlib.Path("/run/reboot-required")


def waiting():
    """[(package, new version, is a security update)]"""
    found = []
    for line in run("apt", "list", "--upgradable", check=False).splitlines():
        if match := re.match(r"([^/\s]+)/(\S+) (\S+) ", line):
            found.append((match[1], match[3], "security" in match[2]))
    return found


def checked():
    """When the lists were last fetched."""
    times = [path.stat().st_mtime for path in (LISTS / "partial", *LISTS.glob("*InRelease")) if path.exists()]
    fetched = [path for path in LISTS.glob("*Packages*")]
    return datetime.datetime.fromtimestamp(max(times)) if times and fetched else None


def by_itself():
    return 'Unattended-Upgrade "1"' in run("apt-config", "dump", "APT::Periodic::Unattended-Upgrade", check=False)


def live():
    return pathlib.Path("/run/live/medium").is_dir()


class Updates(Page):
    name, title, icon, again = "updates", "Updates", "view-refresh-symbolic", 0
    also = ("update",)
    note = "New versions of the system and its programs."
    words = "upgrade security patch version software"

    def build(self):
        card = self.card()
        self.state = card.row("Updates", "", button("Check now", self.check), words="search refresh")
        self.install = card.row("Install", "", button("Install all", self.go, main=True))
        self.restart = card.row("Restart needed", "An update takes effect after a restart.",
                                button("Restart", lambda: self.do(lambda: run("qdbus6", "org.kde.LogoutPrompt", "/LogoutPrompt", "org.kde.LogoutPrompt.promptReboot"))))
        self.auto = card.row("Install security updates by themselves", "Fixes for known holes arrive within a day. Nothing restarts by itself.",
                             Switch(), words="automatic unattended")
        self.auto.control.chosen.connect(self.set_auto)
        self.list = self.card("Waiting")

    def load(self):
        return {"waiting": waiting(), "checked": checked(), "auto": by_itself() if has("unattended-upgrade") else None, "restart": RESTART.exists(), "live": live()}

    def show_state(self, state):
        found, when = state["waiting"], state["checked"]
        safety = sum(security for _name, _version, security in found)
        words = f"{len(found)} to install, {safety} for security" if found else "Everything is up to date" if when else "Not checked yet"
        self.state.set_note(words + (f". Last checked {when:%-d %B, %H:%M}." if when else "."))
        self.install.set_available(found)
        self.install.set_note("Valcon runs from a stick, so updates are gone after a restart. Install Valcon first." if state["live"] else
                              "Keep the computer on and plugged in.")
        self.restart.set_available(state["restart"])
        self.auto.set_available(state["auto"] is not None)
        self.auto.control.show_value(state["auto"])
        self.list.replace_rows([Row(name, version + (", security" if security else "")) for name, version, security in sorted(found, key=lambda p: (not p[2], p[0]))[:200]])

    def check(self):
        self.say("Looking for updates…")
        self.do(lambda: as_admin("updates", "check"))

    def go(self):
        self.say("Installing updates. This can take a while; you can keep working.")
        self.do(lambda: as_admin("updates", "install"))

    def set_auto(self, on):
        if on or self.sure("Stop automatic security updates?", "Known holes stay open until you install the updates yourself.", "Stop"):
            self.do(lambda: as_admin("auto-updates", "on" if on else "off"))
        else:
            self.refresh()
