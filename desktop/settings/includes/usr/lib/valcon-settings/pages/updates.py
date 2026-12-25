"""Updates of the system and its programs, through Debian's package manager."""
import datetime
import json
import pathlib
import re
import time

from PySide6.QtWidgets import QInputDialog

from package_titles import titled
from system import as_admin, as_root, has, open_app, run
from widgets import Page, Row, Switch, button

LISTS = pathlib.Path("/var/lib/apt/lists")
STATUS = pathlib.Path("/var/lib/dpkg/status")
RESTART = pathlib.Path("/run/reboot-required")
INFO = pathlib.Path("/var/lib/dpkg/info")
SHARED = "libc6", "libssl3t64", "libgnutls30t64", "libglib2.0-0t64", "libsystemd0"     # nearly every program holds one of them open
UNDO = "/usr/bin/valcon-undo"
LOCKS = pathlib.Path("/var/lib/dpkg/lock-frontend"), LISTS / "lock", pathlib.Path("/var/cache/apt/archives/lock")
OTHER = "Another program is installing something, for example the automatic security updates. Valcon waits until it is done, then "


_known = {}


def waiting():
    """[(what the package is called, new version, is a security update)]. Asks apt again only when its lists or the installed packages changed."""
    now = tuple(path.stat().st_mtime for path in (LISTS, STATUS) if path.exists())
    if now not in _known:
        found = _ask_apt()
        _known.clear()
        _known[now] = found
    return _known[now]


def _ask_apt():
    found = []
    for line in run("apt", "list", "--upgradable", check=False).splitlines():
        if match := re.match(r"([^/\s]+)/(\S+) (\S+) ", line):
            found.append((match[1], match[3], "security" in match[2]))
    # A person reads this list: a tool by others has its own name in it, not the name of our package.
    return [(title, version, security) for title, (_package, version, security) in titled(found, lambda one: one[0])]


def checked():
    """When the lists were last fetched."""
    times = [path.stat().st_mtime for path in (LISTS / "partial", *LISTS.glob("*InRelease")) if path.exists()]
    fetched = [path for path in LISTS.glob("*Packages*")]
    return datetime.datetime.fromtimestamp(max(times)) if times and fetched else None


def in_use(table=pathlib.Path("/proc/locks")):
    """Does another program install something? Only root may open apt's locks, but the kernel's table names their files."""
    held = set(re.findall(r"^\d+: POSIX +ADVISORY +WRITE +-?\d+ \S+:(\d+) ", table.read_text(), re.M))
    return any(str(path.stat().st_ino) in held for path in LOCKS if path.exists())


def restart():
    """Does an update wait for a restart? Linux says so itself. The libraries don't, but running programs keep the old ones."""
    now = time.time()
    started = now - float(pathlib.Path("/proc/uptime").read_text().split()[0])
    lists = (INFO / f"{name}:amd64.list" for name in SHARED)     # dpkg writes these when it installs a package
    return RESTART.exists() or any(started < path.stat().st_mtime <= now for path in lists if path.exists())   # later than now: the clock was wrong


def by_itself():
    return 'Unattended-Upgrade "1"' in run("apt-config", "dump", "APT::Periodic::Unattended-Upgrade", check=False)


def live():
    return pathlib.Path("/run/live/medium").is_dir()


def earlier():
    """The states that this computer can go back to, or None where valcon-undo is missing or cannot work."""
    if not has(UNDO):
        return None
    found = json.loads(run(UNDO, "list", "--json", check=False) or "{}")
    return found if found.get("available") else None


def day(when):
    """'22 December, 15:04' from a number of seconds or an ISO date."""
    when = datetime.datetime.fromtimestamp(when) if isinstance(when, (int, float)) else datetime.datetime.fromisoformat(when)
    return f"{when.astimezone():%-d %B, %H:%M}"


class Updates(Page):
    name, title, icon, again = "updates", "Updates", "view-refresh-symbolic", 0
    also = ("update",)
    note = "New versions of the system and its programs."
    words = "upgrade security patch version software undo go back rollback system restore"

    def build(self):
        card = self.card()
        self.state = card.row("Updates", "", button("Check now", self.check), words="search refresh")
        self.install = card.row("Install", "", button("Install all", self.go, main=True))
        card.row("Apps from Matjon", "They have updates of their own, which are not installed here.",
                 button("Show", lambda: self.do(lambda: open_app("valcon-store", "--updates"))), words="flatpak flathub")
        self.restart = card.row("Restart needed", "An update takes effect after a restart.",
                                button("Restart", self.ask_restart))
        self.auto = card.row("Install security updates by themselves", "Fixes for known holes arrive within a day, and wait while you use a limited data plan. Nothing restarts by itself.",
                             Switch(), words="automatic unattended")
        self.auto.control.chosen.connect(self.set_auto)
        self.past = self.card("Undo an update")
        self.keep = self.card().row("Keep today's state", "A point you can go back to, for example before you try something.", button("Keep", self.save), words="snapshot", advanced=True)
        self.list = self.card("Waiting")

    def load(self):
        return {"waiting": waiting(), "checked": checked(), "auto": by_itself() if has("unattended-upgrade") else None, "restart": restart(), "live": live(), "past": earlier()}

    def show_state(self, state):
        found, when = state["waiting"], state["checked"]
        safety = sum(security for _name, _version, security in found)
        words = f"{len(found)} to install, {safety} for security" if found else "The system is up to date" if when else "Not checked yet"
        self.state.set_note(words + (f". Last checked {when:%-d %B, %H:%M}." if when else "."))
        self.install.set_available(found)
        self.install.set_note("Valcon runs from a stick, so updates are gone after a restart. Install Valcon first." if state["live"] else
                              "Keep the computer on and plugged in.")
        self.restart.set_available(state["restart"])
        self.auto.set_available(state["auto"] is not None)
        self.auto.control.show_value(state["auto"])
        self.list.replace_rows([Row(name, version + (", security" if security else ""), icon="shield-check" if security else "download") for name, version, security in sorted(found, key=lambda p: (not p[2], p[0]))[:200]])

        self.show_past(state["past"])

    def show_past(self, past):
        self.keep.set_available(past)
        self.past.set_available(past)
        if not past:
            return
        rows = []
        points, blocked = past.get("points", []), past.get("blocked", [])
        planned = next((point for point in points if point["id"] == past.get("planned")), None)
        if planned:
            rows.append(Row("Goes back at the next restart", self.title_of(planned), button("Restart now", self.ask_restart, main=True)))
            rows.append(Row("Stay as it is now", "", button("Cancel going back", lambda: self.do(lambda: as_root(UNDO, "cancel")))))
        if blocked:
            rows.append(Row("Held back after you went back", f"{', '.join(title for title, _ in titled(blocked[:12]))}{' and more' if len(blocked) > 12 else ''}. A security fix can be among them.",
                            button("Allow again", lambda: self.do(lambda: as_root(UNDO, "allow")))))
        for point in points:
            changed = [(title, old, new) for title, (_package, old, new) in titled(point.get("packages", []), lambda one: one[0])]
            note = ", ".join(f"{name} {old} to {new}" if "-" not in (old or "-", new or "-") else name for name, old, new in changed[:3])
            note += f" and {len(changed) - 3} more" if len(changed) > 3 else ""
            rows.append(Row(self.title_of(point), note, button("Go back", lambda point=point: self.back(point)), icon="history"))
            rows.append(Row(f"Remove the state of {day(point['time'])}", "Frees its space on the disk.",
                            button("Remove", lambda point=point: self.forget(point)), advanced=True, icon="trash"))
        self.past.replace_rows(rows or [Row("None yet", "Valcon keeps the state before each update.", icon="history")])

    def title_of(self, point):
        return point.get("title") or f"{ {'update': 'Before an update', 'undo': 'Before going back'}.get(point.get('kind'), 'Kept by you')} ({day(point['time'])})"

    def ask_restart(self):
        self.do(lambda: run("qdbus6", "org.kde.LogoutPrompt", "/LogoutPrompt", "org.kde.LogoutPrompt.promptReboot"))

    def back(self, point):
        if self.sure(f"Go back to {day(point['time'])}?",
                     "At the next restart, programs and system settings return to how they were then. Your files, accounts, passwords, Wi-Fi and VPN "
                     "connections stay. Valcon keeps today's state too, so you can undo this.", "Go back"):
            self.do(lambda: as_root(UNDO, "back", point["id"]))

    def forget(self, point):
        if self.sure(f"Remove the state of {day(point['time'])}?", "You can't go back to it afterwards.", "Remove"):
            self.do(lambda: as_root(UNDO, "delete", point["id"]))

    def save(self):
        note, agreed = QInputDialog.getText(self, "Keep today's state", "Name")
        if agreed and note.strip():
            self.do(lambda: as_root(UNDO, "save", note.strip()))

    def check(self):
        self.say(OTHER + "looks for updates." if in_use() else "Looking for updates…")
        self.do(lambda: as_admin("updates", "check"))

    def go(self):
        self.say(OTHER + "installs your updates. You can keep working." if in_use() else
                 "Installing updates. This can take a while; you can keep working.")
        self.do(lambda: as_admin("updates", "install"))

    def set_auto(self, on):
        if on or self.sure("Stop automatic security updates?", "Known holes stay open until you install the updates yourself.", "Stop"):
            self.do(lambda: as_admin("auto-updates", "on" if on else "off"))
        else:
            self.refresh()
