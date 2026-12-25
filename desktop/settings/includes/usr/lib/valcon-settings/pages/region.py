"""Clock, time zone and language."""
import re

from PySide6.QtCore import QLocale

from system import Failed, read, run
from widgets import Choice, Page, Switch, button

from system import open_module

CLOCK = """for (const p of panels()) for (const w of p.widgets()) if (w.type == "com.cazonet.valcon.clock" || w.type == "org.kde.plasma.digitalclock") {
    w.currentConfigGroup = ["Appearance"]; %s }"""


def plasma(script):
    return run("qdbus6", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", script)


def place(zone):
    """'Buenos Aires (America, Argentina)' for America/Argentina/Buenos_Aires: typing the city finds it in the list."""
    *parts, city = zone.replace("_", " ").split("/")
    return f"{city} ({', '.join(parts)})" if parts else city


def tongue(code):
    """'English (United States)' for en_US.UTF-8"""
    locale = QLocale(code.split(".")[0].split("@")[0])
    if locale.language() == QLocale.Language.C:
        return code
    name = QLocale.languageToString(locale.language())
    return f"{name} ({QLocale.territoryToString(locale.territory())})" if "_" in code else name


def clock():
    return dict(line.split("=", 1) for line in run("timedatectl", "show").splitlines())


class Region(Page):
    name, title, icon = "region", "Time and language", "globe-symbolic"
    also = ("date", "time", "language", "clock")
    note = "Clock, time zone and the language of the desktop."
    words = "time clock timezone language locale format region date"
    more = (("kcm_clock", "Set the clock by hand"), ("kcm_regionandlang", "Numbers, money, paper size and units"))

    def build(self):
        card = self.card("Date and time")
        self.now = card.row("Now")
        self.zone = card.row("Time zone", "Type a city to jump to it.", Choice(), words="timezone city country")
        self.zone.control.chosen.connect(lambda v: self.do(lambda: run("timedatectl", "set-timezone", v, timeout=120)))
        self.auto = card.row("Set the clock from the internet", "", Switch(), words="ntp synchronize automatic")
        self.auto.control.chosen.connect(lambda on: self.do(lambda: run("timedatectl", "set-ntp", str(on).lower(), timeout=120)))
        self.style = card.row("Clock in the bar", "", Choice(((1, "As usual in my language"), (2, "24 hours"), (0, "12 hours"))), words="am pm 24h format")
        self.style.control.chosen.connect(lambda v: self.do(lambda: plasma(CLOCK % f'w.writeConfig("use24hFormat", {v}); w.reloadConfig();')))
        self.seconds = card.row("Show seconds", "", Switch(), advanced=True)
        self.seconds.control.chosen.connect(lambda on: self.do(lambda: plasma(CLOCK % f'w.writeConfig("showSeconds", {2 if on else 1}); w.reloadConfig();')))
        card = self.card("Language")
        self.language = card.row("Language", "", button("Change", lambda: self.do(lambda: open_module("kcm_regionandlang"))), words="translation english malay arabic")

    def load(self):
        try:
            shown = plasma(CLOCK % 'print(w.readConfig("use24hFormat", 1) + " " + w.readConfig("showSeconds", 1) + "\\n");').split() or ["1", "1"]
        except Failed:      # the bar is just starting again, and the rest of the page does not need it
            shown = ["1", "1"]
        language = read("plasma-localerc", "Translations", "LANGUAGE") or read("plasma-localerc", "Formats", "LANG")
        if not language:
            language = re.search(r"LANG=(\S+)", run("localectl", "status")) or ""
            language = language[1] if language else ""
        return {"clock": clock(), "zones": run("timedatectl", "list-timezones").split(), "now": run("date", "+%A %-d %B %Y, %H:%M"),
                "style": int(shown[0]), "seconds": shown[1] in ("2", "true"), "language": language}

    def show_state(self, state):
        now = state["clock"]
        self.now.set_note(state["now"] + (", checked with the internet" if now.get("NTPSynchronized") == "yes" else ""))
        if not self.zone.control.count():
            self.zone.control.set_options(sorted(((zone, place(zone)) for zone in state["zones"]), key=lambda each: each[1]))
        self.zone.control.show_value(now["Timezone"], place(now["Timezone"]))
        self.auto.set_available(now.get("CanNTP") == "yes")
        self.auto.control.show_value(now.get("NTP") == "yes")
        self.style.control.show_value(state["style"])
        self.seconds.control.show_value(state["seconds"])
        self.language.set_note(", ".join(tongue(code) for code in state["language"].split(":") if code))
