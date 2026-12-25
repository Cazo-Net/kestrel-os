"""What changed on this computer, and when: programs, devices, accounts, wrong passwords, starts."""
import datetime
import grp
import gzip
import json
import os
import pathlib
import re
import time

from PySide6.QtGui import QIcon

from pages.permissions import PLACES
from pages.apps import entry
from pages.updates import earlier
from system import Failed, as_root, has
from widgets import Choice, Page, Row, button

APT = pathlib.Path("/var/log/apt")
READER = "/usr/lib/valcon-settings/history"
DAYS = 30
STEP = 40
KINDS = ((None, "Everything"), ("program", "Programs"), ("device", "Devices"), ("safety", "Passwords, accounts and administrator"), ("start", "Starts"))
CHANGES = (("Install", "Installed"), ("Upgrade", "Updated"), ("Remove", "Removed"), ("Purge", "Removed"), ("Downgrade", "Went back to an older"), ("Reinstall", "Reinstalled"))
PLACE = {"kde": "at the lock screen", "kde-fingerprint": "at the lock screen", "sddm": "at the login screen", "login": "at the login screen",
         "sudo": "in a terminal", "su": "in a terminal", "polkit-1": "in a password prompt", "sshd": "over the network"}
ICONS = {"Install": "list-add-symbolic", "Upgrade": "view-refresh-symbolic", "Remove": "list-remove-symbolic", "device": "drive-removable-media-usb-symbolic",
         "password": "dialog-warning-symbolic", "account": "system-users-symbolic", "admin": "utilities-terminal-symbolic", "start": "system-shutdown-symbolic"}


def named(names, most=3):
    if len(names) <= most:
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" and {names[-1]}"
    return f"{', '.join(names[:most])} and {len(names) - most} more"


def packages(text):
    """[{time, change, names, others, by}] of apt's own record."""
    found = []
    for block in text.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "Start-Date" not in lines:
            continue
        when = datetime.datetime.strptime(" ".join(lines["Start-Date"].split()), "%Y-%m-%d %H:%M:%S").timestamp()
        done = {}
        for change, _said in CHANGES:
            for name, details in re.findall(r"([^\s,(]+):\w+ \(([^)]*)\)", lines.get(change, "")):
                done.setdefault(change, {}).setdefault(name, "automatic" in details)
        for change, items in done.items():
            wanted = sorted(name for name, by_itself in items.items() if not by_itself)
            if change == "Install" and not wanted and len(done) > 1:
                continue    # new parts of an update
            found.append({"time": when, "kind": "program", "change": "Remove" if change == "Purge" else change, "names": wanted or sorted(items),
                          "others": len(items) - len(wanted) if wanted else 0, "alone": "unattended" in lines.get("Commandline", ""),
                          "failed": "Error" in lines})
    return found


def programs(since):
    found = []
    for path in APT.glob("history.log*"):
        try:
            if path.stat().st_mtime > since:
                found += packages((gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()).decode(errors="replace"))
        except (OSError, ValueError, EOFError):
            continue
    return [change for change in found if change["time"] >= since]


def may_read():
    """An administrator reads the system's journal without a password. Nobody else is asked for one."""
    return os.access(READER, os.X_OK) and has("pkexec") and grp.getgrnam("sudo").gr_gid in os.getgroups()


def say(event):
    """The title and the line below it."""
    kind = event["kind"]
    if kind == "program" and "names" in event:
        said = dict(CHANGES)[event["change"]]
        note = [f"with {event['others']} parts that it needs" if event["others"] > 1 else "with one part that it needs"] if event["others"] else []
        return f"{said} {named(event['names'])}", ", ".join(note + ["by itself"] * event["alone"] + ["it did not finish"] * event["failed"])
    if kind == "program":
        name = next((n for place in PLACES if (n := entry(place / f"exports/share/applications/{event['name']}.desktop").get("Name"))), event["name"])
        return f"{dict(CHANGES)[event['change']]} {name}", "from Flathub"
    if kind == "device":
        note = ["not seen before in these 30 days"] * event["new"] + ["it works as a keyboard, so it can type"] * event["keyboard"]
        return f"Plugged in {event['name']}", ", ".join(note)
    if kind == "password":
        times = f"{event['times']} times, " if event["times"] > 1 else ""
        return f"Wrong password for {event['user']}", times + PLACE.get(event["place"], f"in {event['place']}")
    if kind == "account":
        return f"{'New' if event['new'] else 'Removed'} account {event['name']}", ""
    if kind == "admin":
        return f"{event['name']}, as administrator", f"by {event['user']}"
    return "Valcon started", ""


def moment(when):
    then, today = datetime.datetime.fromtimestamp(when), datetime.date.today()
    days = (today - then.date()).days
    return f"{'Today' if days == 0 else 'Yesterday' if days == 1 else f'{then:%A}' if days < 7 else f'{then:%-d %B}'}, {then:%H:%M}"


def before(points, event):
    """The state that Valcon keeps from just before this change of packages, or None."""
    return next((p["id"] for p in points if "names" in event and p.get("kind") == "update" and 0 <= event["time"] - p["time"] < 180), None)


class Timeline(Page):
    name, title, icon, again = "timeline", "Timeline", "view-history-symbolic", 0
    also = ("history", "changes")
    note = "What changed on this computer in the last 30 days."
    words = "history log changes installed updated removed plugged usb device when password failed event viewer"

    def build(self):
        self.filter = self.card().row("Show", "", Choice(KINDS))
        self.filter.control.show_value(None)
        self.filter.control.activated.connect(lambda _: self.start_over())
        self.list = self.card()
        self.list.row("Reading what happened…")
        self.events, self.points, self.most, self.whole = [], [], STEP, None

    def load(self):
        since = time.time() - DAYS * 86400
        events, whole = programs(since), may_read()
        if whole:
            try:
                events += json.loads(as_root(READER))
            except (Failed, ValueError):    # the programs can still be shown
                whole = False
        return {"events": sorted((e for e in events if e["time"] >= since), key=lambda e: e["time"], reverse=True),
                "points": (earlier() or {}).get("points", []), "whole": whole}

    def show_state(self, state):
        if (state["events"], state["points"], state["whole"]) != (self.events, self.points, self.whole):
            self.events, self.points, self.whole = state["events"], state["points"], state["whole"]
            self.show_list()

    def start_over(self):
        self.most = STEP
        self.show_list()

    def show_more(self):
        self.most += 5 * STEP
        self.show_list()

    def show_list(self):
        wanted = self.filter.control.value()
        kinds = ("password", "account", "admin") if wanted == "safety" else (wanted,)
        events = [e for e in self.events if wanted is None or e["kind"] in kinds]
        rows, offered = [], {None}
        for event in events[:self.most]:
            title, note = say(event)
            point = before(self.points, event)
            back = None if point in offered else button("Go back", lambda: self.window_.open("updates"))
            offered.add(point)
            icon = ICONS.get(event.get("change", event["kind"]), ICONS["Install"])
            rows.append(Row(title, moment(event["time"]) + (f", {note}" if note else ""), back, icon=icon if QIcon.hasThemeIcon(icon) else "dialog-information"))
        if len(events) > self.most:
            rows.append(Row(f"{len(events) - self.most} more", "", button("Show", self.show_more)))
        if not self.whole:
            rows.append(Row("Only programs are listed", "Devices, starts and passwords are shown to an administrator."))
        self.list.replace_rows(rows or [Row("Nothing in the last 30 days")])
