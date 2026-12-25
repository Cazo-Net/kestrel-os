"""What the setup accepts. The window checks it for the person, apply checks it again as root."""
import re
import unicodedata
import zoneinfo
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYMBOLS = Path("/usr/share/X11/xkb/symbols")
RULES = Path("/usr/share/X11/xkb/rules/evdev.lst")
# Layouts whose letters are not Latin. User names, passwords and commands need Latin ones,
# so these come second, after the US layout, and Alt+Shift changes between the two.
OTHER_SCRIPTS = set("af am ara bd bg brai bt by eg et ge gn gr il in iq ir kg kh kr kz la lk ma mk mm mn mv my np pk rs ru sy th tj tz ua uz".split())
SWITCH = "grp:alt_shift_toggle"
# The countries that print on Letter, as glibc lists them. All others use A4.
LETTER = set("BO CA CL CO CR GT MX NI PA PH PR SV US VE".split())


def languages():
    """[(locale, name, layout, zone)]"""
    lines = (HERE / "languages.tsv").read_text().splitlines()
    return [tuple(line.split("\t")) for line in lines if line and line[0] != "#"]


def layouts():
    """The keyboard layouts X11 knows, as (name, code), sorted by name."""
    section = re.search(r"(?ms)^! layout\n(.*?)^!", RULES.read_text())[1]
    pairs = (line.split(None, 1) for line in section.splitlines() if line.strip())
    return sorted((name, code) for code, name in pairs if code != "custom")


def keyboard(layout):
    """(layouts, options) for a choice."""
    return (f"us,{layout}", SWITCH) if layout in OTHER_SCRIPTS else (layout, "")


def zones():
    names = {line.split("\t")[2] for line in Path("/usr/share/zoneinfo/zone.tab").read_text().splitlines()
             if not line.startswith("#")}
    return ["UTC", *sorted(names & zoneinfo.available_timezones())]


def paper(language, zone):
    """{setting: locale} for paper and units, where the country of the time zone has others than the country of the language.
    Many people outside the United States choose English (United States), and their printer holds A4."""
    lines = (line.split("\t") for line in Path("/usr/share/zoneinfo/zone.tab").read_text().splitlines() if not line.startswith("#"))
    country = {line[2]: line[0] for line in lines}.get(zone)
    if not country or (country in LETTER) == (language[-2:] in LETTER):
        return {}
    if country in LETTER:
        return {"LC_PAPER": "en_US"}
    return {"LC_PAPER": "en_DK", "LC_MEASUREMENT": "en_DK"}   # English with A4, meters and Celsius


def user_name_from(name):
    """A user name to suggest for a person's name."""
    plain = unicodedata.normalize("NFKD", name.split()[0] if name.split() else "")
    return re.sub("[^a-z0-9]", "", plain.encode("ascii", "ignore").decode().lower()).lstrip("0123456789")[:30]


def region_problem(answers):
    if answers["language"] not in {l[0] for l in languages()}:
        return "Choose a language from the list."
    if not re.fullmatch("[a-z_]+", answers["layout"]) or not (SYMBOLS / answers["layout"]).is_file():
        return "Choose a keyboard from the list."
    if answers["zone"] not in zoneinfo.available_timezones():
        return "Choose a time zone from the list."
    return ""


def name_problem(name):
    # The system keeps the name in a file whose fields end with a colon.
    if not name.strip():
        return "Type your name."
    if len(name) > 60 or not name.isprintable() or set(name) & set(':,="\\'):
        return "Use a name without : , = \" or \\, up to 60 characters."
    return ""


def taken_names():
    """The names of the system's accounts and groups. An owner's account can only be there when an
    earlier try was cut off, and that one is made again."""
    return {name for file in ("/etc/passwd", "/etc/group") for name, _, number, *_ in
            (line.split(":") for line in Path(file).read_text().splitlines()) if not 1000 <= int(number) < 60000}


def user_problem(user, taken):
    if not re.fullmatch("[a-z][a-z0-9_-]{0,30}", user):
        return "A user name has small letters and numbers, and starts with a letter."
    if user in taken:
        return "The system uses that name itself. Choose another one."
    return ""


def password_problem(password):
    """The owner is free to choose. Only what could not be typed or stored is refused."""
    if not password:
        return "Type a password."
    if len(password.encode()) > 500 or not password.isprintable():
        return "The password has a character that can't be used."
    return ""


def disk_password_problem(password):
    if not password.isascii():
        return "The disk opens before your keyboard is fully set up. Use only a to z, numbers and common symbols."
    return password_problem(password)
