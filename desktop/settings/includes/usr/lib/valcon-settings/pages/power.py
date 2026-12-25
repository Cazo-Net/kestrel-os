"""Battery, power mode, and when the screen and the computer go to sleep. Plasma's power service does the work."""
import json
import os
import pathlib
import time

from system import Failed, as_root, call, get_all, read, read_int, run, write
from widgets import Choice, Page, Row, Switch

SERVICE = ("org.kde.Solid.PowerManagement", "/org/kde/Solid/PowerManagement", "org.kde.Solid.PowerManagement")
UPOWER = "org.freedesktop.UPower"
MODES = {"power-saver": "Save power", "balanced": "Balanced", "performance": "Full power"}
STATES = {1: "charging", 2: "on battery", 3: "empty", 4: "full", 5: "plugged in", 6: "on battery"}
# Plasma's own defaults, in seconds, for a setting nobody has changed.
DEFAULTS = {"AC": {"dim": 300, "off": 600, "sleep": 900}, "Battery": {"dim": 120, "off": 300, "sleep": 600}}
TIMES = ((0, "Never"), (60, "1 minute"), (120, "2 minutes"), (300, "5 minutes"), (600, "10 minutes"), (900, "15 minutes"),
         (1800, "30 minutes"), (3600, "1 hour"), (7200, "2 hours"))
NOTHING, SLEEP, HIBERNATE, SHUT_DOWN, ASK, LOCK, SCREEN = 0, 1, 2, 8, 16, 32, 64
ACTIONS = ((NOTHING, "Do nothing"), (SLEEP, "Sleep"), (HIBERNATE, "Hibernate"), (LOCK, "Lock the screen"),
           (SCREEN, "Turn off the screen"), (SHUT_DOWN, "Shut down"), (ASK, "Ask what to do"))


def words_for(seconds):
    return f"{seconds // 60} minutes" if seconds >= 60 else f"{seconds} seconds"


def can(what):
    return call("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager", f"Can{what}", system=True) in ("yes", "challenge")


HIBERNATE_TOOL = "/usr/lib/valcon-settings/hibernate"
HIBERNATE_ON = pathlib.Path("/etc/systemd/sleep.conf.d/valcon-hibernate.conf")
# Written at the start in a virtual machine whose disk can't sleep.
NO_SLEEP = pathlib.Path("/run/systemd/sleep.conf.d/valcon-no-sleep.conf")
# How Plasma puts the computer to sleep: only sleep, or sleep and hibernate before the battery is empty.
ONLY_SLEEP, THEN_HIBERNATE = 1, 3


def hibernation():
    """(is on, why it can't be, the disk is encrypted), or None if the installer left no place for it."""
    disk = run("findmnt", "-nvt", "btrfs", "-o", "SOURCE", "/swap", check=False)
    if not disk:
        return None
    why = "" if "disk" in pathlib.Path("/sys/power/state").read_text().split() else "Not possible while Secure Boot is on."
    if NO_SLEEP.exists():
        why = "Not possible with this virtual machine's kind of disk. Use VMware's own Suspend."
    return HIBERNATE_ON.exists(), why, "crypt" in run("lsblk", "-snro", "TYPE", disk).split()


def set_hibernation(on):
    as_root(HIBERNATE_TOOL, "on" if on else "off")
    if not on:
        for when in ("AC", "Battery"):
            for key in ("LidAction", "PowerButtonAction"):
                if read("powerdevilrc", when, "SuspendAndShutdown", key) == str(HIBERNATE):
                    write("powerdevilrc", when, "SuspendAndShutdown", key, SLEEP if can("Suspend") else NOTHING)
        write("powerdevilrc", "Battery", "SuspendAndShutdown", "SleepMode", ONLY_SLEEP)
    reload()


def set_deep(on):
    write("powerdevilrc", "Battery", "SuspendAndShutdown", "SleepMode", THEN_HIBERNATE if on else ONLY_SLEEP)
    reload()


CARD_TOOL = "/usr/lib/valcon-settings/card-power"
_cards = {"at": None, "found": []}


def cards():
    """The graphics cards whose power can be limited. Asking keeps a card awake, so not at every look."""
    if _cards["at"] is None or time.monotonic() - _cards["at"] > 60:
        _cards.update(found=json.loads(run(CARD_TOOL, "list", check=False) or "[]"), at=time.monotonic())
    return _cards["found"]


def set_card(card, watts):
    _cards["at"] = None
    as_root(CARD_TOOL, "set", card["card"], watts)


def card_choices(card):
    """Watts to choose from: the most, the maker's own value, and steps below it."""
    usual, least, most = card["usual"], card["least"], card["most"]
    choices = [(most, f"Most power, {most} W")] if most > usual * 1.02 else []
    choices.append((usual, f"Standard, {usual} W"))
    below = [round(usual * share / 100) for share in range(90, 0, -10)]
    return choices + [(watts, f"Cooler, {watts} W") for watts in below if watts > least * 1.04] + ([(least, f"Coolest, {least} W")] if least < usual else [])


def virtual():
    return run("systemd-detect-virt", "--vm", check=False) not in ("", "none")


def timer(when, which):
    """Seconds until the screen dims, turns off, or the computer sleeps; 0 for never."""
    group, switch, key = {"dim": ("Display", "DimDisplayWhenIdle", "DimDisplayIdleTimeoutSec"),
                          "off": ("Display", "TurnOffDisplayWhenIdle", "TurnOffDisplayIdleTimeoutSec"),
                          "sleep": ("SuspendAndShutdown", "AutoSuspendAction", "AutoSuspendIdleTimeoutSec")}[which]
    on = read("powerdevilrc", when, group, switch)
    if on in ("false", "0") or (on == "" and which == "sleep" and (virtual() or not can("Suspend"))):
        return 0
    return read_int("powerdevilrc", when, group, key, default=DEFAULTS[when][which])


def set_timer(when, which, seconds):
    if which == "sleep":
        write("powerdevilrc", when, "SuspendAndShutdown", "AutoSuspendAction", SLEEP if seconds else NOTHING)
    else:
        write("powerdevilrc", when, "Display", {"dim": "DimDisplayWhenIdle", "off": "TurnOffDisplayWhenIdle"}[which], bool(seconds))
    if seconds:
        key = {"dim": ("Display", "DimDisplayIdleTimeoutSec"), "off": ("Display", "TurnOffDisplayIdleTimeoutSec"),
               "sleep": ("SuspendAndShutdown", "AutoSuspendIdleTimeoutSec")}[which]
        write("powerdevilrc", when, *key, seconds)
    reload()


def set_action(when, key, action):
    write("powerdevilrc", when, "SuspendAndShutdown", key, action)
    reload()


def reload():
    call(*SERVICE, "reparseConfiguration")
    call(*SERVICE, "refreshStatus")


def battery():
    """The battery as (percent, state, seconds left, health), or None."""
    try:
        whole = get_all(UPOWER, "/org/freedesktop/UPower/devices/DisplayDevice", f"{UPOWER}.Device", system=True)
    except Failed:      # its service is not there, and the rest of the page does not need it
        return None
    if not whole.get("IsPresent") or whole.get("Type") != 2:
        return None
    health = 0
    for path in call(UPOWER, "/org/freedesktop/UPower", UPOWER, "EnumerateDevices", system=True):
        part = get_all(UPOWER, path, f"{UPOWER}.Device", system=True)
        if part.get("Type") == 2 and part.get("PowerSupply"):
            health = part.get("Capacity") or 0
    return round(whole["Percentage"]), whole["State"], whole.get("TimeToEmpty") or whole.get("TimeToFull") or 0, round(health)


def mode():
    """(current power mode, [available ones]); the service is missing on some computers."""
    try:
        found = get_all("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles", "net.hadess.PowerProfiles", system=True)
    except Failed:
        return None, []
    return found["ActiveProfile"], [profile["Profile"] for profile in found["Profiles"]]


class Power(Page):
    name, title, icon = "power", "Power and battery", "battery-good-symbolic"
    also = ("battery", "sleep")
    note = "Battery, power mode and when the computer goes to sleep."
    words = "battery energy suspend hibernate sleep lid laptop charge performance options plan low"
    more = (("kcm_powerdevilprofilesconfig", "Every power option, with charge limit"), ("kcm_smserver", "Session after a restart"))

    def build(self):
        card = self.card()
        self.level = card.row("Battery", "", words="charge percent health")
        self.mode = card.row("Power mode", "", Choice(), words="performance balanced saver speed fan")
        self.mode.control.chosen.connect(lambda v: self.do(lambda: run("powerprofilesctl", "set", v)))
        self.cards_card, self.kept = self.card(), None
        self.times, self.actions = {}, {}
        for when, title in (("AC", "When plugged in"), ("Battery", "On battery")):
            card = self.card(title)
            for which, words, advanced in (("dim", "Dim the screen after", True), ("off", "Turn off the screen after", False),
                                           ("sleep", "Sleep after", False)):
                row = card.row(words, "", Choice(TIMES), words="idle timeout suspend", advanced=advanced)
                row.control.chosen.connect(lambda v, a=when, b=which: self.do(lambda: set_timer(a, b, v)))
                self.times[when, which] = row
            for key, words in (("LidAction", "When the lid closes"), ("PowerButtonAction", "When the power button is pressed")):
                row = card.row(words, "", Choice(), advanced=True)
                row.control.chosen.connect(lambda v, a=when, b=key: self.do(lambda: set_action(a, b, v)))
                self.actions[when, key] = row
            if when == "Battery":
                self.on_battery = card
                self.deep = card.row("Hibernate before the battery is empty", "While the computer sleeps, so that nothing open is lost.",
                                     Switch(), words="suspend then", advanced=True)
                self.deep.control.chosen.connect(lambda on: self.do(lambda: set_deep(on)))
        self.hibernate = self.card().row("Hibernate", "", Switch(), words="suspend to disk swap", advanced=True)
        self.hibernate.control.chosen.connect(lambda on: self.do(lambda: set_hibernation(on)))

    def card_rows(self, found):
        for card in found:
            choice = Choice(card_choices(card))
            choice.show_value(card["now"], f"{card['now']} W")
            choice.chosen.connect(lambda watts, c=card: self.do(lambda: set_card(c, watts)))
            note = "Less keeps the card cooler and its fans quieter, and games a little slower."
            yield Row("Graphics card power", f"{card['name']}. {note}" if len(found) > 1 else note, choice,
                      words="gpu nvidia amd radeon geforce limit watt tdp fan quiet cool hot overclock undervolt")

    def load(self):
        now, modes = mode()
        allowed = [(value, words) for value, words in ACTIONS if (value != SLEEP or can("Suspend")) and (value != HIBERNATE or can("Hibernate"))]
        try:
            lid = get_all(UPOWER, "/org/freedesktop/UPower", UPOWER, system=True).get("LidIsPresent")
        except Failed:
            lid = None
        return {"battery": battery(), "mode": now, "modes": modes, "lid": lid, "actions": allowed, "sleep": can("Suspend"),
                "hibernation": hibernation(), "cards": cards(), "deep": can("SuspendThenHibernate"),
                "deep_on": read("powerdevilrc", "Battery", "SuspendAndShutdown", "SleepMode") == str(THEN_HIBERNATE),
                "times": {(a, b): timer(a, b) for a, b in self.times},
                "chosen": {(a, b): read_int("powerdevilrc", a, "SuspendAndShutdown", b,
                                            default=(SLEEP if can("Suspend") else SCREEN) if b == "LidAction" else ASK)
                           for a, b in self.actions}}

    def show_state(self, state):
        level = state["battery"]
        self.level.set_available(level)
        self.on_battery.set_available(level)
        if level:
            percent, status, left, health = level
            parts = [f"{percent} %", STATES.get(status, "")]
            if left:
                parts.append(f"{left // 3600} h {left % 3600 // 60} min " + ("left" if status == 2 else "until full"))
            if health:
                parts.append(f"holds {health} % of its original charge")
            self.level.set_note(", ".join(part for part in parts if part))
        self.mode.set_available(len(state["modes"]) > 1)
        self.mode.control.set_options((m, MODES.get(m, m)) for m in state["modes"])
        self.mode.control.show_value(state["mode"])
        # Also after a change that the card refused: then the list shows what isn't so.
        if state["cards"] != self.kept or [row.control.value() for row in self.cards_card.rows] != [c["now"] for c in self.kept]:
            self.kept = state["cards"]
            self.cards_card.replace_rows(self.card_rows(self.kept))
        for key, seconds in state["times"].items():
            self.times[key].control.show_value(seconds, words_for(seconds))
            self.times[key].set_available(key[1] != "sleep" or state["sleep"])
        self.deep.set_available(state["deep"])
        self.deep.control.show_value(state["deep_on"])
        self.hibernate.set_available(state["hibernation"])
        if state["hibernation"]:
            on, why, encrypted = state["hibernation"]
            size = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // (1 << 30) + 3
            self.hibernate.control.show_value(on)
            self.hibernate.control.setEnabled(on or not why)
            self.hibernate.set_note(why or "Turns the computer off and keeps everything open for the next start. "
                                    f"Takes {size} GB of the disk." + ("" if encrypted else " This disk isn't encrypted, so whoever "
                                                                       "has it could read what was open."))
        for key, action in state["chosen"].items():
            self.actions[key].control.set_options(state["actions"])
            self.actions[key].control.show_value(action, "Another action")
            self.actions[key].set_available(key[1] != "LidAction" or state["lid"])
