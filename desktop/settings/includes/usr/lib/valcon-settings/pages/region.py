"""Clock, time zone and language."""
import os
import pathlib
import re

from PySide6.QtCore import QLocale

from system import Cancelled, Failed, as_admin, read, run, write
from widgets import Choice, Page, Switch, button

LANGUAGES = pathlib.Path("/usr/lib/valcon-setup/languages.tsv")     # the same as in the first-start setup
TRANSLATIONS = pathlib.Path("/usr/share/locale")
FIREFOX = pathlib.Path("/usr/lib/firefox-esr/browser/extensions")
WAIT = "Getting it. This can take a few minutes."
FIREFOX_NOTE = "Firefox shows it from its second start on."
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


def languages():
    lines = LANGUAGES.read_text().splitlines() if LANGUAGES.exists() else []
    return [tuple(line.split("\t")[:2]) for line in lines if line and line[0] != "#"]


def set_language(code):
    """It counts from the next login. The formats follow, and can be changed on their own in KDE's settings."""
    try:
        as_admin("language", code)
        problem = ""
    except Cancelled:
        raise
    except Failed as error:   # without the internet, only the packages are missing
        if not re.search(f"^{code}\\.utf8$", run("locale", "-a"), re.M):
            raise
        problem = f"The language is set, but Firefox and the spelling are not there yet. {error}"
    write("plasma-localerc", "Formats", "LANG", code + ".UTF-8")
    write("plasma-localerc", "Translations", "LANGUAGE", code if (TRANSLATIONS / code).is_dir() else code.split("_")[0])
    if problem:
        raise Failed(problem)


def firefox_speaks(code):
    ends = code.replace("_", "-"), code.split("_")[0], f"{code[:2]}-{code[:2].upper()}"
    return code == "en_US" or any((FIREFOX / f"langpack-{end}@firefox-esr.mozilla.org.xpi").exists() for end in ends)


class Region(Page):
    name, title, icon = "region", "Time and language", "globe-symbolic"
    also = ("date", "time", "language", "clock")
    note = "Clock, time zone and the language of the desktop."
    words = "time clock timezone language locale format region date calendar week"
    more = (("kcm_clock", "Set the clock by hand"), ("kcm_regionandlang", "Other languages, numbers, money, paper size and units"))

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
        self.weeks = card.row("Week numbers in the calendar", "", Switch())
        self.weeks.control.chosen.connect(lambda on: self.do(lambda: plasma(CLOCK % f'w.writeConfig("showWeekNumbers", {str(on).lower()}); w.reloadConfig();')))
        card.row("Time in other places", "Right-click the clock in the bar and choose Configure, then Time Zones. The calendar shows them.", words="world clock timezone city")
        card = self.card("Language")
        self.language = card.row("Language", "", Choice(languages()), words="translation english malay arabic")
        self.language.control.chosen.connect(self.change_language)
        self.firefox = card.row("Firefox and spelling in your language", FIREFOX_NOTE,
                                button("Get", self.get_firefox), words="dictionary spell check browser translation")

    def load(self):
        try:
            shown = plasma(CLOCK % 'print(w.readConfig("use24hFormat", 1) + " " + w.readConfig("showSeconds", 1) + " " + w.readConfig("showWeekNumbers", false) + "\\n");').split() or ["1", "1", ""]
        except Failed:      # the bar is just starting again, and the rest of the page does not need it
            shown = ["1", "1", ""]
        language, words = read("plasma-localerc", "Formats", "LANG"), read("plasma-localerc", "Translations", "LANGUAGE").split(":")[0]
        if not language:
            language = re.search(r"LANG=(\S+)", run("localectl", "status"))
            language = language[1] if language else ""
        # A person can have the words of one language and the dates of another.
        language = language.split(".")[0] if language.startswith(words) else words
        if "_" not in language:   # KDE writes "ar" for Arabic
            language = next((code for code, _name in languages() if code.startswith(language + "_")), "en_US")
        return {"clock": clock(), "zones": run("timedatectl", "list-timezones").split(), "now": run("date", "+%A %-d %B %Y, %H:%M"),
                "style": int(shown[0]), "seconds": shown[1] in ("2", "true"), "weeks": shown[2] == "true", "language": language}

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
        self.weeks.control.show_value(state["weeks"])
        code = self.code = state["language"]
        self.language.control.show_value(code, tongue(code))
        now = os.environ.get("LANG", "").split(".")[0]
        self.language.set_note("Log out and in again to see it everywhere." if code != now and now not in ("", "C") else "")
        self.firefox.set_available(not firefox_speaks(code))
        self.firefox.set_note(FIREFOX_NOTE)

    def change_language(self, code):
        self.language.set_note(WAIT)
        self.do(lambda: set_language(code))

    def get_firefox(self):
        self.firefox.set_note(WAIT)
        self.do(lambda: as_admin("language", self.code))
