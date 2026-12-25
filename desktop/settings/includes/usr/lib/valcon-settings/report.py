"""The problem report: one text file about this computer, for somebody who helps.

Nothing is sent. The file is made on this computer and opened, so that the user reads it first.
Names, addresses and the names of clients are taken out, because the report may end up on a
public page.
"""
import datetime
import json
import os
import pathlib
import pwd
import re
import shutil
import time

from PySide6.QtCore import QStandardPaths

from pages.about import FOUND, computer, first, release, system, works
from pages.timeline import may_read, programs, say
from system import Failed, as_root, has, run

READER = "/usr/lib/valcon-settings/trouble"
CLIENTS = pathlib.Path.home() / "engagements"
KEEP = {"localhost", "valcon", "debian", "root", "user", "home", "none", "wired", "ethernet"}     # taking these words out would hide nothing
# Everything that could be a control character, or turn the direction of the text around
UNSEEN = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]")
MARKS = (
    (re.compile(r"\b[\w.+-]+@[\w-]+(\.[\w-]+)+\b"), "[mail address]"),
    (re.compile(r"\b(?:https?|wss?|ftp|smb|ssh|sftp)://[^\s'\"<>)]+"), "[web address]"),
    (re.compile(r"\b[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5,}\b"), "[hardware address]"),
    (re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"), "[address]"),
    (re.compile(r"(?<![\w:])(?:[0-9A-Fa-f]{1,4}:){3,7}[0-9A-Fa-f]{0,4}(?![\w:])|(?<![\w:])(?:[0-9A-Fa-f]{1,4}:){1,6}(?::[0-9A-Fa-f]{1,4}){1,6}(?![\w:])"), "[address]"),
    (re.compile(r"\b[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\b"), "[id]"),
    (re.compile(r"(?i)\b(serial(?:number| number)?\s*[:=]?\s*)(?!console|port|bus|\[)\S+"), r"\1[removed]"),
    (re.compile(r"(/home/|/run/media/|/media/|/mnt/)[^\n'\"]*"), r"\1[removed]"),       # to the end: a file's name can have spaces
)


def private_words():
    """The words of this computer that a stranger should not read: its people, its name, its networks and its clients."""
    words = {first("/proc/sys/kernel/hostname"), first("/etc/hostname")}
    for person in pwd.getpwall():
        if 1000 <= person.pw_uid < 60000:
            words |= {person.pw_name, *re.split(r"[\s,]+", person.pw_gecos)}
    if CLIENTS.is_dir():
        words |= {folder.name for folder in CLIENTS.iterdir()}
    if has("nmcli"):
        words |= {line.replace("\\:", ":") for line in run("nmcli", "-t", "-f", "NAME", "connection", check=False).splitlines()}
    return {word for word in words if len(word) > 2 and word.lower() not in KEEP}


def cleaner(words):
    """A function that takes private things out of a text."""
    # The longest first, so that "acme" does not leave half of "acme-bank".
    names = re.compile("|".join(rf"(?<!\w){re.escape(word)}(?!\w)" for word in sorted(words, key=len, reverse=True)), re.I) if words else None

    def clean(text):
        text = UNSEEN.sub("", str(text))
        for pattern, mark in MARKS:
            text = pattern.sub(mark, text)
        return names.sub("[name]", text) if names else text
    return clean


def moment(when):
    return f"{datetime.datetime.fromtimestamp(when):%Y-%m-%d %H:%M}"


def part(title, lines):
    lines = [line for line in lines if line]
    return [title, "=" * len(title), *(lines or ["Nothing."]), ""]


def drivers():
    """The graphics cards and network adapters with the driver that each uses."""
    found, name = [], ""
    for line in run("lspci", "-k", check=False).splitlines():
        if not line.startswith("\t"):
            name = line.split(" ", 1)[-1] if re.search(r"VGA|3D|Display|Network|Ethernet|Audio", line) else ""
        elif name and "Kernel driver in use:" in line:
            found.append(f"{name}: {line.split(':', 1)[1].strip()}")
            name = ""
    return found


def disks():
    found = []
    for name, place in (("System", "/"), ("Start files", "/boot"), ("Home", str(pathlib.Path.home()))):
        if place == "/boot" and not os.path.ismount(place):
            continue
        use = shutil.disk_usage(place)
        found.append(f"{name}: {use.free / 1e9:.1f} GB free of {use.total / 1e9:.1f} GB")
    kinds = run("findmnt", "-no", "FSTYPE", "/", check=False)
    return [*found, f"System's file system: {kinds}" if kinds else ""]


def services():
    found = []
    for whose in ("--system", "--user"):
        for line in run("systemctl", whose, "--failed", "--no-legend", "--plain", check=False).splitlines():
            found.append(line.split()[0] + (" (of the desktop)" if whose == "--user" else ""))
    return found


def updates(log=pathlib.Path("/var/log/valcon/updates.log")):
    """What apt said when updates failed. Valcon Settings shows plain words instead and keeps apt's own here."""
    try:
        return log.read_text(errors="replace").splitlines()[-60:]
    except OSError:
        return []


def text():
    """The whole report."""
    clean = cleaner(private_words())
    try:
        trouble = json.loads(as_root(READER)) if may_read() else None
    except (Failed, ValueError):
        trouble = None
    now = time.time()
    lines = [f"Problem report of Valcon, {moment(now)}", "",
             "Made on this computer and sent to nobody. Read it before you share it.",
             "User names, the computer's name, addresses, files in home folders and the names of clients and",
             "networks were taken out. Look for anything else that should stay with you.", "",
             "What happened?", "==============", "(Write here what you did, what you expected, and what came instead.)", ""]
    facts = [("System", release().get("PRETTY_NAME", "")), *system(), *computer(), ("Drawing", os.environ.get("VALCON_GRAPHICS", "")),
             ("Session", os.environ.get("XDG_SESSION_TYPE", ""))]
    lines += part("This computer", [f"{name}: {clean(value)}".replace("\n", ", ") for name, value in facts if value])
    lines += part("What works", [f"{FOUND[state]}: {name}. {clean(note)}" for name, state, note in works()[1]])
    lines += part("Drivers in use", map(clean, drivers()))
    lines += part("Free space", map(clean, disks()))
    lines += part("Services that failed", map(clean, services()))
    if trouble is None:
        lines += part("Crashes and errors", ["They are left out, because only an administrator may read them."])
    else:
        def told(line):
            often = f" ({line['times']} times)" if line["times"] > 1 else ""
            return f"{moment(line['time'])}  {clean(line['who'])}: {clean(line['text'])}{often}"
        lines += part("Crashes in the last 7 days", map(told, trouble["crashes"]))
        lines += part("Errors in the last 7 days", map(told, trouble["errors"]))
        lines += part("Other programs that reported errors", [f"{clean(who)}: {times}" for who, times in trouble["others"].items()])
    lines += part("Updates that did not work", map(clean, updates()))
    changed = sorted(programs(now - 14 * 86400), key=lambda change: change["time"], reverse=True)[:40]
    lines += part("Programs that changed in the last 14 days", [f"{moment(c['time'])}  " + clean(", ".join(filter(None, say(c)))) for c in changed])
    return "\n".join(lines).rstrip() + "\n"


def write():
    """Make the report and return its path. Only the user can read the file."""
    words = text()
    folder = pathlib.Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or pathlib.Path.home())
    folder.mkdir(parents=True, exist_ok=True)
    name = f"Valcon report {datetime.datetime.now():%Y-%m-%d %H.%M.%S}"
    path = folder / f"{name}.txt"
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w") as file:
            file.write(words)
    except OSError as why:
        raise Failed(f"The report could not be saved in {folder}. {why.strerror}.") from None
    return path
