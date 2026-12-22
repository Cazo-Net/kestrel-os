"""Battery, power mode, and when the screen and the computer go to sleep. Plasma's power service does the work."""
from system import Failed, call, get_all, read, run, write
from widgets import Choice, Page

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
    return int(read("powerdevilrc", when, group, key, default=str(DEFAULTS[when][which])))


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
    whole = get_all(UPOWER, "/org/freedesktop/UPower/devices/DisplayDevice", f"{UPOWER}.Device", system=True)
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
    name, title, icon = "power", "Power and battery", "battery-profile-powersave-symbolic"
    also = ("battery", "sleep")
    note = "Battery, power mode and when the computer goes to sleep."
    words = "battery energy suspend hibernate sleep lid laptop charge performance"
    more = (("kcm_powerdevilprofilesconfig", "Every power option, with charge limit"), ("kcm_smserver", "Session after a restart"))

    def build(self):
        card = self.card()
        self.level = card.row("Battery", "", words="charge percent health")
        self.mode = card.row("Power mode", "", Choice(), words="performance balanced saver speed fan")
        self.mode.control.chosen.connect(lambda v: self.do(lambda: run("powerprofilesctl", "set", v)))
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

    def load(self):
        now, modes = mode()
        allowed = [(value, words) for value, words in ACTIONS if (value != SLEEP or can("Suspend")) and (value != HIBERNATE or can("Hibernate"))]
        lid = get_all(UPOWER, "/org/freedesktop/UPower", UPOWER, system=True).get("LidIsPresent")
        return {"battery": battery(), "mode": now, "modes": modes, "lid": lid, "actions": allowed, "sleep": can("Suspend"),
                "times": {(a, b): timer(a, b) for a, b in self.times},
                "chosen": {(a, b): int(read("powerdevilrc", a, "SuspendAndShutdown", b,
                                            default=str((SLEEP if can("Suspend") else SCREEN) if b == "LidAction" else ASK)))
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
        for key, seconds in state["times"].items():
            self.times[key].control.show_value(seconds, words_for(seconds))
            self.times[key].set_available(key[1] != "sleep" or state["sleep"])
        for key, action in state["chosen"].items():
            self.actions[key].control.set_options(state["actions"])
            self.actions[key].control.show_value(action, "Another action")
            self.actions[key].set_available(key[1] != "LidAction" or state["lid"])
