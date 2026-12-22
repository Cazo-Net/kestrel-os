"""What the setup accepts. The window checks it for the person, apply checks it again as root."""
import ctypes
import re
import unicodedata
import zoneinfo
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYMBOLS = Path("/usr/share/X11/xkb/symbols")
RULES = Path("/usr/share/X11/xkb/rules/evdev.lst")
# Layouts whose letters are not Latin. User names, passwords and commands need Latin ones,
# so these come second, after the US layout, and Alt+Shift changes between the two.
OTHER_SCRIPTS = set("af am ara bd bg bt by et ge gr il in iq ir kg kh kr kz la lk ma mk mm mn mv np pk rs ru sy th tj ua".split())
SWITCH = "grp:alt_shift_toggle"
DISK_BITS = 40        # someone with a copy of the disk can guess without end
EASY = ("valcon", "password", "qwerty", "letmein", "welcome")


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


def password_problem(password, user=""):
    low = password.lower()
    if len(password) < 8:
        return "The password needs at least 8 characters."
    if len(password.encode()) > 500 or not password.isprintable():
        return "The password has a character that can't be used."
    if user and user in low or any(word in low for word in EASY):
        return "That password is too easy to guess."
    # As in the installer: no character four times in a row, no run such as 12345.
    steps = [ord(b) - ord(a) for a, b in zip(low, low[1:])]
    if re.search(r"(.)\1{3}", low) or any(set(steps[i:i + 4]) in ({1}, {-1}) for i in range(len(steps) - 3)):
        return "That password is too easy to guess."
    return ""


def bits(password, *known):
    """How many guesses find the password, as a power of two. The words are what a guesser knows."""
    guesses = ctypes.CDLL("libzxcvbn.so.0").ZxcvbnMatch
    guesses.argtypes, guesses.restype = (ctypes.c_char_p, ctypes.POINTER(ctypes.c_char_p), ctypes.c_void_p), ctypes.c_double
    words = [w.encode() for w in known if w]
    return guesses(password[:200].encode(), (ctypes.c_char_p * (len(words) + 1))(*words), None)


def disk_password_problem(password, user=""):
    if not password.isascii():
        return "The disk opens before your keyboard is fully set up. Use only a to z, numbers and common symbols."
    if len(password) < 12:
        return "The disk's password needs at least 12 characters. Four unrelated words work well."
    if problem := password_problem(password, user):
        return problem
    if bits(password, user, "valcon") < DISK_BITS:
        return "That password is too easy to guess for the disk. Four unrelated words work well."
    return ""
