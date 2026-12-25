"""Valve's parts for Linux of Easy Anti-Cheat and BattlEye. A Windows game with one of these reaches the anti-cheat's own
service for Linux through them, if the game's maker allows it. This is for games without Steam, in the gaming account.

In Steam, Proton finds them by itself. Without Steam it has to be told where they are, and umu-launcher doesn't do that.
They are free, and Steam gets them and keeps them up to date, so Valcon brings no copy of its own and only looks where
they are. Nothing here changes a game, or what its anti-cheat sees.
"""
import collections
import os
import pathlib
import re
import time
from dataclasses import dataclass

import can_run
import steam

HOME = pathlib.Path.home()
FOLDERS, DEEP, SECONDS = 4000, 7, .5  # how far to look in a game's folder, because the window waits for it


@dataclass(frozen=True)
class Bridge:
    guard: str  # the anti-cheat, as in can_run.GUARDS
    variable: str  # how Proton is told
    number: str  # in Steam
    inside: str  # a folder in it that Proton looks into


# The names and folders are from Proton's own code: set_dll_path() in dlls/ntdll/unix/loader.c, and lsteamclient/unixlib.cpp
BRIDGES = [Bridge("Easy Anti-Cheat", "PROTON_EAC_RUNTIME", "1826330", "v2/lib64"),
           Bridge("BattlEye", "PROTON_BATTLEYE_RUNTIME", "1161040", "v1/lib64")]


def libraries():
    """The folders where Steam keeps its games, also those on other disks."""
    told = can_run.small(steam.STEAM / "steamapps/libraryfolders.vdf")
    others = [pathlib.Path(path.replace("\\\\", "\\")) for path in re.findall(r'"path"\s+"([^"\n]+)"', told)]
    return list(dict.fromkeys(folder / "steamapps" for folder in [steam.STEAM, *others] if folder.is_absolute()))


def place(bridge):
    """The folder that this part is in, or None if Steam doesn't have it, or not all of it yet."""
    for library in libraries():
        note = can_run.small(library / f"appmanifest_{bridge.number}.acf")
        state, folder = (re.search(rf'"{word}"\s+"([^"\n]+)"', note) for word in ("StateFlags", "installdir"))
        # The third bit says that it is complete. The folder is one name, so it can't lead out of the library.
        if state and folder and state[1].isdigit() and int(state[1]) & 4 and "/" not in folder[1] and folder[1] != "..":
            if (found := library / "common" / folder[1] / bridge.inside).is_dir():
                return library / "common" / folder[1]
    return None


def environment():
    """What Proton has to know to find the parts that are here. It uses them only for games that ask for them."""
    found = {bridge.variable: str(folder) for bridge in BRIDGES if (folder := place(bridge))}
    # Valve's container shows a game the user's home, but not each other disk.
    if outside := [folder for folder in found.values() if not pathlib.Path(folder).is_relative_to(HOME)]:
        found["PRESSURE_VESSEL_FILESYSTEMS_RO"] = ":".join(filter(None, [os.environ.get("PRESSURE_VESSEL_FILESYSTEMS_RO"), *outside]))
    return found


def used_by(folder, start=None):
    """Which of the two lie in a game's folder, or beside the program that starts it. A launcher and its game can be far apart."""
    files = {name: names for name, names in can_run.GUARDS if name in {bridge.guard for bridge in BRIDGES}}
    found = set(can_run.look(start).guards) & set(files) if start and pathlib.Path(start).is_file() else set()
    waiting, seen, late = collections.deque([(pathlib.Path(folder) / "drive_c", 0)]), 0, time.monotonic() + SECONDS
    while waiting and len(found) < len(files) and seen < FOLDERS and time.monotonic() < late:
        here, deep = waiting.popleft()
        seen += 1
        try:
            with os.scandir(here) as entries:
                for entry in entries:
                    found.update(name for name, names in files.items() if names.match(entry.name))
                    # Windows itself has none, and links can lead anywhere.
                    if deep < DEEP and entry.is_dir(follow_symlinks=False) and (deep or entry.name.lower() != "windows"):
                        waiting.append((pathlib.Path(entry.path), deep + 1))
        except OSError:
            continue
    return [bridge for bridge in BRIDGES if bridge.guard in found]


def missing(folder, start=None):
    """The parts that this game needs and that are not here."""
    return [bridge for bridge in used_by(folder, start) if not place(bridge)]


def page(bridge):
    """Steam's own way to install it."""
    return f"steam://install/{bridge.number}"
