"""Windows games without Steam: from a file, or through Battle.net. This is for the gaming account.

GE-Proton runs them. It is Valve's Proton with more fixes for single games. umu-launcher starts it in the same
container from Valve that Steam uses. Each game gets a folder in ~/Games with a small Windows of its own, so what one
game needs can't break another. Nothing here changes a game or its anti-cheat.
"""
import contextlib
import csv
import errno
import hashlib
import json
import os
import pathlib
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import unicodedata

import bridges
from games import look_after, wine_servers
from valcon_apps.addon import Problem, download, say, span, tell
from valcon_apps.launch import fastest

KEY, NAME = "proton", "Windows games"
HOME = pathlib.Path.home()
GAMES = HOME / "Games"
PLACE = HOME / ".local/share/valcon-proton"
MENU = HOME / ".local/share/applications"
UMU = PLACE / "umu-run"
CONTAINER = ".local/share/umu/*/.installed.ok"  # umu leaves this mark in Valve's container when it has got and checked one
# Tried together. New versions can bring new mistakes, so change them only after trying some games.
VERSION = "GE-Proton11-19-x86_64"
PROTON = (f"https://github.com/GloriousEggroll/proton-ge-custom/releases/download/GE-Proton11-19/{VERSION}.tar.gz",
          "84f8a906b3bf0597489050ddc709f205ba13668debeb412e26c921675b877f9f")
STARTER = ("https://github.com/Open-Wine-Components/umu-launcher/releases/download/1.4.4/umu-launcher-1.4.4-zipapp.tar",
           "eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851")
FREE_GB = 5  # what the download, the unpacked files and the first small Windows take together, with some room
BATTLENET = "Battle.net"
# Blizzard's own address. The file changes with each version, so there is no checksum to compare it with.
BATTLENET_SETUP = "https://downloader.battle.net/download/getInstallerForGame?os=win&gameProgram=BATTLENET_APP&version=Live"
# Under these stores, GE-Proton turns on what their launchers need. By the name that people give the launcher, see plain().
STORES = {"battlenet": "battlenet", "eaapp": "ea", "ubisoftconnect": "ubisoft"}
# Programs that come with games but don't start them.
HELPERS = re.compile(r"unins|setup|install|redist|dxsetup|directx|dotnet|crash|report|update|helper|service|readme|manual|"
                     r"support|website|web site|license|eula|folder|app recovery", re.I)
# Folders inside a game's own folder that hold its programs. Their names don't say which game it is.
INSIDE = re.compile(r"bin(?:aries)?(?:32|64)?|win(?:dows|32|64|gdk)?(?:no ?editor|client)?|windows - (?:standalone|64|x64)|x64|x86(?:_64)?|"
                    r"release|retail", re.I)
# How games end that crash, as umu tells it: the last two digits of Windows' own number, such as 0xC0000005 for a wrong use of memory.
CRASHED = {3, 5, 9, 29, 148}
MISSING = 53  # the same for 0xC0000135: a part of Windows that the game needs isn't there
OWN = {"common files", "internet explorer", "windows media player", "windows nt"}  # what every Windows folder has


def media(*codes):
    """Kinds of video as Windows writes them down: "vids", then the four letters in an address that is the same for all."""
    same = bytes.fromhex("00001000800000aa00389b71")
    return "hex:" + b"".join(b"vids" + same + code + same for code in codes).hex(",")


# What this version of Proton leaves out or sets badly, each tried with it. Look at them again when VERSION changes.
SETTINGS = {
    # It shows Windows' usual font as Times, and has nothing for the one of terminals.
    r"HKEY_CURRENT_USER\Software\Wine\Fonts\Replacements": {**dict.fromkeys(("Segoe UI", "Segoe UI Semibold"), '"Arial"'), "Consolas": '"Lucida Console"'},
    # Java draws its text without any contrast if there is no number for that.
    r"HKEY_CURRENT_USER\Control Panel\Desktop": {"FontSmoothingGamma": "dword:00000578"},
    # Its decoder for MPEG-4 knows these names, but doesn't tell. Without them, intros in XviD or DivX end in an error.
    **{rf"HKEY_LOCAL_MACHINE\Software\Classes\{part}MediaFoundation\Transforms\2d709e52-123f-49b5-9cbc-9af5cde28fb9": {
        "InputTypes": media(b"M4S2", b"MP4S", b"MP4V", b"mp4v", b"XVID", b"DIVX", b"DX50", b"FMP4")} for part in ("", "Wow6432Node\\")},
}
# At each start, umu and Proton ask the internet for news before the game comes, and wait up to a minute if nothing answers. This makes them
# give up soon. Proton asks for a list of DLSS, FSR and XeSS files that it uses only when told to, so it doesn't have to ask at all. It sets
# the last two itself when it has asked.
QUICK = {"UMU_HTTP_TIMEOUT": "2", "UMU_HTTP_RETRIES": "0", "PROTONFIXES_DISABLE_UPSCALERS": "1", "FSR4_UPGRADE": "0", "MLFG_UPGRADE": "0"}
MONTH = 30 * 24 * 60 * 60
since = None  # when a program of the game that runs was first seen
trouble = None  # why the last game could not start, see why()
served = False  # if Wine has run for the game at all: its server stays for some seconds after the last program


def versions():
    """The complete versions of Proton that are here, the one that was tried with this Valcon first."""
    found = [folder for folder in PLACE.glob("GE-Proton*") if (folder / "proton").exists()]
    return sorted(found, key=lambda folder: (folder.name != VERSION, -folder.stat().st_mtime))


def ready():
    """True if games can start. An older version is enough, so that they do without the internet."""
    return UMU.exists() and bool(versions())


def current():
    return ready() and versions()[0].name == VERSION


def quick():
    """What makes a start quick. A game waits for a newer container from Valve, 175 MB, only when the one that is here is a month old. It
    has to get newer at times, because it brings many of the parts that a game's files and its network go through."""
    marks = [mark.stat().st_mtime for mark in HOME.glob(CONTAINER)]
    return {**QUICK, **({"UMU_RUNTIME_UPDATE": "0"} if marks and time.time() - max(marks) < MONTH else {})}


def environment(folder, number="umu-default", store="none", also=None):
    return {**(quick() if also is None else also), **bridges.environment(), **os.environ, "WINEPREFIX": str(folder), "PROTONPATH": str(versions()[0]), "GAMEID": number, "STORE": store}


def fetch():
    say(f"\n== Getting {NAME}")
    PLACE.mkdir(parents=True, exist_ok=True)
    for left in PLACE.glob("new-*"):  # after a power cut, up to 3 GB
        shutil.rmtree(left, ignore_errors=True)
    if shutil.disk_usage(PLACE).free < FREE_GB * 10**9:
        raise Problem(f"At least {FREE_GB} GB of free disk space is needed, before any games.")
    with tempfile.TemporaryDirectory(dir=PLACE, prefix="new-") as new:
        new = pathlib.Path(new)
        with span(0, .02):
            download(*STARTER, new / "umu.tar")
        unpack(new / "umu.tar", new)
        # After a start that Proton may have kept from happening, all of it comes again: nothing says which of its 25,000 files is the
        # damaged one. The old one stays until the new one is unpacked, because it may be whole, and the download can fail.
        if (PLACE / "damaged").exists() or not (PLACE / VERSION / "proton").exists():
            with span(.02, .7):
                download(*PROTON, new / "proton.tar.gz")
            tell(.7, "Unpacking")
            unpack(new / "proton.tar.gz", new)
            shutil.rmtree(PLACE / VERSION, ignore_errors=True)
            (new / VERSION).rename(PLACE / VERSION)
        # umu gets Valve's container the first time it starts, and checks it. Without its mark it checks one that is here too, and gets it
        # again if it is damaged.
        tell(.8, "Getting Valve's container")
        for mark in HOME.glob(CONTAINER):
            mark.unlink(missing_ok=True)
        failed = subprocess.run([new / "umu/umu-run", "wineboot"], env=environment(new / "windows", also={}), stdin=subprocess.DEVNULL).returncode
        # umu ends with 0 also when it got nothing. Only Proton makes this file, and it runs in the container.
        if failed or not (new / "windows/system.reg").exists():
            raise Problem("Valve's container did not arrive. Check your connection and try again.")
        (new / "umu/umu-run").replace(UMU)
    (PLACE / "damaged").unlink(missing_ok=True)
    for folder in versions()[1:]:
        shutil.rmtree(folder)
    say(f"\n{NAME} are ready.")


def unpack(archive, target):
    if subprocess.run(["tar", "--extract", "--no-same-owner", "--file", archive, "--directory", target]).returncode:
        raise Problem("The download could not be unpacked. Is the disk full?")


def strict(tricks):
    """For some games, Proton gets parts of Windows with winetricks, and tells it not to ask. Then it also takes a file with a wrong checksum.
    Some come over a connection that anyone on the way can change, so for those a wrong checksum has to be the end. Files from Microsoft's
    own protected addresses change now and then, and stay as they are."""
    with contextlib.suppress(OSError):
        old, asks = tricks.read_text(), '            w_askpermission "SHA256 mismatch!'
        ends = '            case "${_W_url}" in https://*) ;; *) w_die "SHA256 mismatch! ${_W_url}" ;; esac\n'
        if ends not in old:
            tricks.write_text(old.replace(asks, ends + asks))


def plainly(game, file):
    """The way to a game's file in letters that every Windows program understands. Many older games stop when a folder has a name such as
    ألعاب or 游戏, so they get a link to the nearest such folder."""
    file = pathlib.Path(file)
    odd = next((folder for folder in file.parents if not folder.name.isascii()), None)
    if not odd or file.is_relative_to(game.folder):
        return file
    # Games also look for files above their program. If its own folder has such a name and lies in another one, as in Игра/Бин, that one
    # may belong to the game too. Then the link leads there, so that the way up stays, even if it doesn't help a game that reads no such names.
    if odd == next((folder for folder in file.parents if not INSIDE.fullmatch(folder.name)), None):
        while not odd.parent.name.isascii():
            odd = odd.parent
    link = game.folder / "link"
    with contextlib.suppress(OSError):  # the disk is full, or can't have links
        link.unlink(missing_ok=True)
        link.symlink_to(odd)
        return link / file.relative_to(odd)
    return file


def fetch_battlenet():
    if not current():
        fetch()
    say(f"\n== Getting {BATTLENET}")
    with tempfile.TemporaryDirectory(dir=PLACE, prefix="new-") as new:
        setup = pathlib.Path(new) / "Battle.net-Setup.exe"
        download(BATTLENET_SETUP, None, setup)
        game = next((game for game in games() if game.name == BATTLENET), None) or add(BATTLENET, setup, True)
        shutil.move(setup, game.folder / setup.name)
    game.save(setup=str(game.folder / setup.name), played=time.time())


def plain(name):
    """A name without what people write differently: marks, spaces, and large or small letters."""
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", name.replace("™", "")).casefold())  # it would become "tm"


def fixes(name):
    """The number and the store under which this version of Proton knows fixes for the game with this name."""
    place, wanted, known = versions()[0] / "protonfixes", plain(name), ("umu-default", STORES.get(plain(name), "none"))
    if not wanted:
        return known
    with contextlib.suppress(OSError, csv.Error), open(place / "umu-database.csv", newline="", encoding="utf-8") as file:
        for row in csv.reader(file):
            if len(row) > 3 and plain(row[0]) == wanted and re.fullmatch(r"umu-[\w-]+", row[3]):
                known = row[3], row[1]
                if (place / f"gamefixes-{'umu' if row[1] == 'none' else row[1]}/{row[3]}.py").exists():
                    return known
                if (place / f"gamefixes-umu/{row[3]}.py").exists():
                    return row[3], "none"
    return known


def made_by_an_installer(file):
    """True if one of the usual tools for making installers has left its name near the start of this file."""
    try:
        with open(file, "rb") as opened:
            start = opened.read(4 << 20)
    except OSError:
        return False
    return any(maker in start for maker in (b"Nullsoft.NSIS", b"Inno Setup", b"InstallShield"))


def guess(file):
    """What the game in this file is probably called, and if the file installs it."""
    file = pathlib.Path(file)
    word = r"(?:setup|installer|install)"
    installs = file.suffix.lower() == ".msi" or bool(re.search(word, file.stem, re.I)) or made_by_an_installer(file)
    folder = next((folder for folder in file.parents if not INSIDE.fullmatch(folder.name)), file.parent)
    # A game that is installed already lies in a folder with its name, but not in one where downloads end up.
    own = installs or folder in (HOME, HOME / "Downloads", HOME / "Desktop")
    name = re.sub(rf"^{word}[ _.-]*|[ _.-]*{word}$", "", file.stem, flags=re.I) if own else folder.name
    name = re.sub(r"\(.*?\)|[ _-]v?\d+(?:\.\d+)+.*$", "", name)
    name = re.sub(r"[ _-](?:win(?:dows)?[ _-]?(?:x?64|x86(?:_64)?|32)|x64|x86(?:_64)?)$", "", name, flags=re.I)  # which Windows it is for
    name = re.sub(r"[ _]+", " ", name).strip(" -.")
    name = name or folder.name
    return name.title() if name.islower() else name, installs


class Game:
    """A folder in ~/Games: a small Windows, and a file that says what to start."""

    def __init__(self, folder):
        self.folder, self.note = folder, folder / "valcon-game.json"
        told = json.loads(self.note.read_text())
        self.name, self.setup, self.start = str(told["name"]), told.get("setup"), told.get("start")
        self.played, self.settings = float(told.get("played", 0)), told.get("settings")

    @property
    def key(self):
        return self.folder.name

    def save(self, **changes):
        vars(self).update(changes)
        new = self.note.with_suffix(".new")
        new.write_text(json.dumps({name: getattr(self, name) for name in ("name", "setup", "start", "played", "settings")}, indent=2) + "\n")
        new.replace(self.note)

    def helper(self, name):
        """True if this program doesn't start the game. The game's own name says nothing, such as Crash Bandicoot's."""
        signs = [re.escape(sign) for sign in self.name if sign.isalnum()]
        own = r"[\W_]*".join(signs)  # files often leave out the spaces
        return bool(HELPERS.search(re.sub(own, "", name, flags=re.I) if len(signs) > 2 else name))  # N++ would hide the n in unins000

    def programs(self):
        """What the game's installer has put there to start, as names with their files."""
        drive = self.folder / "drive_c"
        found = {}
        for menu in ("users/*/Desktop", "users/*/AppData/Roaming/Microsoft/Windows/Start Menu", "ProgramData/Microsoft/Windows/Start Menu"):
            for file in sorted(place for folder in drive.glob(menu) for place in folder.rglob("*.lnk")):
                if not self.helper(file.stem):
                    found.setdefault(file.stem, file)
        if not found:
            files = [file for folder in drive.glob("*") if folder.name not in ("windows", "users", "ProgramData")
                     for file in folder.rglob("*") if file.suffix.lower() == ".exe" and not self.helper(file.stem)
                     and file.is_file() and not OWN.intersection(part.lower() for part in file.relative_to(drive).parts)
                     and not any(part.startswith(".") for part in file.relative_to(drive).parts)]  # half unpacked by Battle.net's installer
            for file in sorted(files, key=lambda file: -file.stat().st_size)[:8]:
                found.setdefault(file.stem, file)
        return found

    def remove(self):
        (MENU / f"valcon-game-{self.key}.desktop").unlink(missing_ok=True)
        shutil.rmtree(self.folder)


def games():
    """The games that were added, the last one played first."""
    found = []
    for note in GAMES.glob("*/valcon-game.json"):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError):  # someone has changed the file
            found.append(Game(note.parent))
    return sorted(found, key=lambda game: (-game.played, game.name.casefold()))


def add(name, file, installs):
    """Make a folder for a game. file is the game itself, or it installs the game."""
    name = " ".join(name.split()) or "Game"
    key = first = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()).strip("-")[:60] or "game"
    number = 1
    while (GAMES / key).exists():
        number += 1
        key = f"{first}-{number}"
    (GAMES / key).mkdir(parents=True)
    (GAMES / key / "valcon-game.json").write_text(json.dumps({"name": name}))
    game = Game(GAMES / key)
    game.save(**{"setup" if installs else "start": str(file)}, played=time.time())
    MENU.mkdir(parents=True, exist_ok=True)
    # In these files a backslash starts a special sign.
    (MENU / f"valcon-game-{key}.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName={}\nComment=Play this Windows game\nExec=valcon-gaming play {} {}\n"
        "Icon=valcon-gaming\nCategories=Game;\n".format(name.replace("\\", "\\\\"), KEY, key))
    return game


def running():
    """The number of the process that ends when the game and all that it started have ended, or None."""
    told = subprocess.run(["pgrep", "-o", "-u", str(os.getuid()), "-f", rf"python3\S* {re.escape(str(UMU))}"], capture_output=True, text=True).stdout
    return int(told) if told.strip() else None


def said(number, what):
    """What Linux says about a process, in parts. It is empty if the process has ended or belongs to someone else."""
    try:
        return pathlib.Path(f"/proc/{number}/{what}").read_bytes().decode(errors="replace").split("\0")
    except OSError:
        return []


def servers():
    """The numbers of Wine's servers for games from here, so not for those of Steam or Heroic."""
    return {number for number in wine_servers()
            if any(line.startswith(f"WINEPREFIX={GAMES}/") for line in said(number, "environ"))}


def showing():
    """True when a program runs that is not a part of Windows or Proton itself."""
    for entry in os.scandir("/proc"):
        if entry.name.isdigit() and (first := said(entry.name, "cmdline")[:1]):
            name = first[0].lower()  # a game that was started from its menu entry may have no drive in its name
            if name.endswith(".exe") and not re.search(r"^c:\\windows\\(?!.*msiexec)|xalia\.exe$", name) and any(
                    line.startswith(f"WINEPREFIX={GAMES}/") for line in said(entry.name, "environ")):
                return True
    return False


def below(number):
    """The numbers of all processes that this one has started, and those that these have started."""
    told = subprocess.run(["ps", "-e", "-o", "pid=,ppid="], capture_output=True, text=True).stdout
    parents, found = [tuple(map(int, line.split())) for line in told.splitlines()], {number}
    while more := {child for child, parent in parents if parent in found} - found:
        found |= more
    return found - {number}


def began():
    return bool(servers())


def look():
    global since, served
    served = served or began()
    if since is None and showing():
        since = time.monotonic()


def close():
    """End the game that runs, also when it hangs."""
    with contextlib.suppress(OSError):
        (PLACE / "closed").touch()  # so the way it ends says nothing about the game
    for server in servers():  # it writes down what the game changed in its Windows, and takes most programs with it
        with contextlib.suppress(ProcessLookupError):
            os.kill(int(server), signal.SIGTERM)
    for _ in range(20):
        if servers():
            time.sleep(.1)
    if umu := running():
        for number in below(umu):  # some programs outlive the server
            with contextlib.suppress(ProcessLookupError):
                os.kill(number, signal.SIGKILL)


def forget_unfinished(folder):
    """An installer that was stopped can leave a note that Windows goes on with it at the next start. Then the old one and the new
    one run at once, and both fail. The EA app's does this, like others that are made with WiX."""
    note = folder / "system.reg"
    with contextlib.suppress(FileNotFoundError):
        old = note.read_bytes()
        if (new := re.sub(rb'(?m)^"[^"\n]*"="[^\n]*/burn\.runonce"\r?\n', b"", old)) != old:
            changed = note.with_suffix(".new")
            changed.write_bytes(new)
            changed.replace(note)


def set_up(game):
    """Put SETTINGS into the game's Windows, which Proton makes now if it isn't there yet. A new version of Proton sets some of them back."""
    lines = [line for key, values in SETTINGS.items() for line in ("", f"[{key}]", *(f'"{name}"={value}' for name, value in values.items()))]
    text = "\r\n".join(["REGEDIT4", *lines, ""])
    done = f"{versions()[0].name} {hashlib.sha256(text.encode()).hexdigest()[:12]}"
    if game.settings == done:
        return
    with contextlib.suppress(OSError):  # the disk is full. The game may start all the same
        file = game.folder / "valcon-settings.reg"
        file.write_text(text, newline="")
        code = subprocess.run([str(UMU), "regedit", "/S", str(file)], env=environment(game.folder), stdin=subprocess.DEVNULL).returncode
        file.unlink()
        if not code and (game.folder / "user.reg").exists():  # umu ends with 0 also when nothing has started
            game.save(settings=done)


def prepared(folder):
    """When Proton last made this Windows ready. It writes this file at every start, inside the container and just before the game."""
    with contextlib.suppress(OSError):
        return (folder / "version").stat().st_mtime_ns
    return None


def whole(folder):
    """True if this Windows has its registry and the part that every program needs."""
    try:
        with open(folder / "system.reg", "rb") as file:
            return file.read(13) == b"WINE REGISTRY" and (folder / "drive_c/windows/system32/kernel32.dll").exists()
    except OSError:
        return False


def why(folder, before, code):
    """What kept a game from starting, or None if nothing did. before is what prepared() said before, and code is how umu ended: with 0
    also when nothing has started."""
    if prepared(folder) == before:
        if min(shutil.disk_usage(place).free for place in (folder, HOME)) < 3 * 10**8:  # a new Windows takes this much
            return "full"
        mine = os.access(folder, os.R_OK | os.W_OK | os.X_OK) and all(
            os.access(place, os.W_OK) for place in folder.iterdir() if not place.is_symlink())
        if not mine:
            return "rights"
        try:  # umu does the same at first, and sends nothing. It gives up on any other answer than that there is no network
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as line:
                line.connect(("1.1.1.1", 53))
        except OSError as error:
            return "container" if error.errno == errno.ENETUNREACH else "network"
        return "container"
    if code and not whole(folder):
        return "windows"
    if code and not served:  # Proton made its Windows ready, but its Wine could not even begin: one of its own files is gone or broken
        return "container"
    if code:
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            if subprocess.run(["vulkaninfo", "--summary"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10).returncode:
                return "graphics"
    return None


def show(file, told):
    """Add to what Proton is told that Valve's container has to show the game all of its files, wherever they are. By itself it shows
    this account's home and the usual places for other disks. From elsewhere, such as /games, it shows only the folder of the program that
    starts, but many games keep the rest beside that folder."""
    file = pathlib.Path(file).resolve()
    if not file.is_relative_to(HOME.resolve()):
        others = told.get("PRESSURE_VESSEL_FILESYSTEMS_RW")
        told["PRESSURE_VESSEL_FILESYSTEMS_RW"] = ":".join(filter(None, [others, str(pathlib.Path(*file.parts[:2]))]))
    return told


def run(links):
    """Play a game, or install it if that was not done yet or is asked for "again", and wait until it ends."""
    global since, trouble, served
    since, trouble, served = None, None, False
    if running():
        return 0  # the window says so
    game = next((game for game in games() if game.key in links[:1]), None)
    if not game:
        return 0
    installs = "again" in links[1:] or not game.start
    file = game.setup if installs else game.start
    if not file or not pathlib.Path(file).exists():
        return 0  # the window asks for it
    with contextlib.suppress(OSError):  # the disk is full, and many games start all the same
        game.save(played=time.time())
    closed = PLACE / "closed"
    closed.unlink(missing_ok=True)
    if installs:
        forget_unfinished(game.folder)
    set_up(game)
    if closed.exists():
        return 0
    strict(versions()[0] / "protonfixes/winetricks")  # here, because Proton may have come before Valcon did this
    start, before = plainly(game, file), prepared(game.folder)
    code = look_after(subprocess.Popen(fastest(str(UMU), str(start)), cwd=start.parent,
                                       env=show(file, {**environment(game.folder, *fixes(game.name)), "PWD": str(start.parent)})), servers, look)
    trouble = None if closed.exists() else why(game.folder, before, code)
    with contextlib.suppress(OSError):
        # Proton or Valve's container may be the reason. Then fetch() gets both again
        (PLACE / "damaged").touch() if trouble == "container" else (PLACE / "damaged").unlink(missing_ok=True)
    if trouble and not (installs and trouble == "graphics"):
        return code or 1
    if installs:
        found = list(game.programs().values())
        # An installer makes its menu entries last. A program without one may be all that a stopped installer has left.
        if not game.start and len(found) == 1 and found[0].suffix == ".lnk":
            game.save(start=str(found[0]))
        return 0  # installers end with all kinds of numbers
    return 0 if closed.exists() else code
