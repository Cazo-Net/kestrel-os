"""Say if a game's anti-cheat lets it run on this computer, and which ways there are to play it.

look() finds out which game a file belongs to and which anti-cheat lies beside it. judge() says what that means here.
Nothing is started, changed or sent. The files are hostile: only names are read, and a few small files that say
which game it is. The list of games comes from the players of https://areweanticheatyet.com (../../../../make-anticheat-list).
Valcon never hides from an anti-cheat, so there is no way here that a game's maker does not allow.
"""
import collections
import functools
import json
import os
import pathlib
import re
import signal
import stat
import unicodedata
from dataclasses import dataclass, field

LIST = pathlib.Path("/usr/share/valcon-gaming/anticheat-games.json")
HOME = pathlib.Path.home()
YES, LOCKED, NO, UNKNOWN, NONE = "yes", "locked-start", "no", "unknown", "none"
# How each anti-cheat's files are called. Most of it is from https://github.com/SteamDatabase/FileDetectionRuleSets
GUARDS = [(name, re.compile(rf"(?:{names})\Z", re.I)) for name, names in (
    ("Easy Anti-Cheat", r"easyanticheat|easyanticheat_(eos_)?setup(\.exe)?|easyanticheat(_x64)?\.(dll|so)|start_protected_game\.exe"),
    ("BattlEye", r"battleye|beservice(_x64)?\.exe|beclient(_x64)?\.(dll|so)"),
    ("Riot Vanguard", r"riot vanguard|vgk\.sys|vgc\.exe"),
    ("EA Anti-Cheat", r"eaanticheat\..+\.exe"),
    ("Ricochet", r"randgrid\.sys"),
    ("FACEIT", r"faceit\.sys|faceitservice\.exe|faceit ?(ac)? ?(installer|setup)(_64)?\.exe"),
    ("nProtect GameGuard", r"gameguard|gameguard\.des"),
    ("XIGNCODE3", r"xigncode|.+\.xem"),
    ("Anti-Cheat Expert", r"anticheatexpert|aceantibotclient|ace-base\.sys|ace-setup(32|64)?\.exe"),
    ("NEAC Protect", r"neacsafe64(_ex)?\.sys"),
    ("miHoYo Protect", r"mhyprot\d?\.sys|hoyokprotect\.sys"),
    ("TenProtect", r"tp3helper\.exe"),
    ("EQU8", r"equ8_conf\.json"),
    ("Fredaikis Anti-Cheat", r"fredaikisanticheat"),
)]
# With these two, a game's maker allows Linux by putting this file beside the one for Windows.
FOR_LINUX = re.compile(r"(easyanticheat|beclient)(_x64)?\.so\Z", re.I)
NOT_FROM_EPIC = re.compile(r"epic games store is broken", re.I)  # in a player's note
# These install only the anti-cheat. Games bring them along.
INSTALLER = re.compile(r"(easyanticheat|faceit|ace-).*(setup|installer)(32|_?64)?(\.exe)?\Z", re.I)
PROGRAM = re.compile(r"\.(exe|msi)\Z", re.I)
ENTRIES, FOLDERS, LOOSE, SECONDS = 400, 5, 6, .8
# Folders that hold many games or none, so what lies in them says nothing about one game.
SHARED = {"common", "program files", "program files (x86)", "games", "epic games", "ea games", "riot games", "gog games", "drive_c", "downloads", "desktop",
          "documents", "steamapps"}
# Words that a game's program has in its name beside the game's own.
ABOUT = re.compile(r"^(install|setup)[ _-]*|[ _-]*(win(32|64)|_64|x64|x86|shipping|launcher|client|installer|install|setup|bootstrapper|player|be|eac)$", re.I)
# Unreal gives this product name to the small program that starts a game, whichever game it is.
NO_NAMES = {"bootstrappackagedgame"}
# These are names of one word that stand for nothing else. Others of one word count only if something beside the file agrees.
OWN_NAMES = {"fortnite", "valorant", "roblox", "fivem", "2xko"}


@dataclass
class Game:
    name: str
    status: str  # "runs", "locked" (wants to check the whole start), "refuses", "fails" or "planned"
    guards: list
    steam: str = ""
    epic: str = ""
    notes: list = field(default_factory=list)  # what players have written about it, in their words


@dataclass
class Found:
    """What a file says about itself."""
    game: Game | None = None
    name: str = ""  # also when the list doesn't have it
    guards: list = field(default_factory=list)
    for_linux: bool = False
    owned: str = ""  # the store that this copy is from
    itself: bool = False  # the file installs the anti-cheat, and is no game


@dataclass
class Verdict:
    answer: str
    title: str = ""
    text: str = ""
    game: str = ""
    guard: list = field(default_factory=list)
    missing: list = field(default_factory=list)  # pairs: the name of a condition, and what to do
    ways: list = field(default_factory=list)  # pairs: a key, and words for a button
    doubts: list = field(default_factory=list)  # pairs like missing: what players report that it asks for besides, and this computer lacks


# --- The list ------------------------------------------------------------------------------------

def plain(name):
    """A name without what people write differently."""
    name = unicodedata.normalize("NFKD", re.sub("[™®©]", "", name)).casefold()
    return "".join(c for c in name if c.isalnum())


def clean(text, limit=80):
    """Text from outside on one line, without characters that hide or reorder it."""
    text = " ".join("".join(c if unicodedata.category(c)[0] != "C" else " " for c in str(text)).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


@functools.cache
def known():
    """The games on the list, and the day of its last change."""
    told = json.loads(LIST.read_text(encoding="utf-8"))
    return [Game(*game) for game in told["games"]], told["changed"]


@functools.cache
def index():
    """The games by their names, by their numbers in Steam and by their names at Epic."""
    names, steam, epic = {}, {}, {}
    for game in known()[0]:
        names.setdefault(plain(game.name), game)
        steam.setdefault(game.steam, game)
        epic.setdefault(game.epic, game)
    for game in known()[0]:  # "Lords of the Fallen (2023)" is also found without the year
        names.setdefault(plain(re.sub(r"\s*\([^)]*\)\s*$", "", game.name)), game)
    for table in (names, steam, epic):
        table.pop("", None)
    return names, steam, epic


def by_steam(number):
    return index()[1].get(str(number))


def search(text, limit=8):
    """Games whose name has this in it. Those that begin with it come first."""
    if not (wanted := plain(text)):
        return []
    hits = [(at, len(game.name), game) for game in known()[0] if (at := plain(game.name).find(wanted)) >= 0]
    return [game for _at, _length, game in sorted(hits, key=lambda hit: (hit[0] > 0, hit[1], hit[2].name))[:limit]]


def by_name(name):
    return index()[0].get(plain(name))


def in_a_word(number):
    """What the list says about a game in Steam, for a line beside its name. It is "" for a game that has no trouble."""
    return short(by_steam(number))


def short(game):
    return {"refuses": "Its maker doesn't allow Linux online", "fails": "Its anti-cheat stops it online", "locked": "Needs a special start",
            "planned": "Linux is planned"}.get(game.status, "") if game else ""


@functools.cache
def record():
    """How many games with each anti-cheat run on Linux, and how many there are."""
    runs, all_ = collections.Counter(), collections.Counter()
    for game in known()[0]:
        all_.update(game.guards)
        runs.update(game.guards if game.status == "runs" else [])
    return {guard: (runs[guard], all_[guard]) for guard in all_}


# --- What is this file? --------------------------------------------------------------------------

def names_in(folder):
    """The names in a folder, not more than ENTRIES. Links are left out: they can lead anywhere."""
    found = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if len(found) >= ENTRIES:
                    break
                if not entry.is_symlink():
                    found.append(entry.name)
    except OSError:
        pass
    return found


def small(path, limit=1 << 16):
    """The text of a small, usual file, or ""."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return ""
    with open(fd, "rb") as file:
        told = os.fstat(fd)
        return file.read(limit).decode("utf-8", "replace") if stat.S_ISREG(told.st_mode) and told.st_size <= limit else ""


def entry_of(text, name):
    """One word from a small file in JSON, whatever else it is."""
    try:
        told = json.loads(text)
        return str(told.get(name) or "") if isinstance(told, dict) else ""
    except (ValueError, RecursionError):
        return ""


@functools.cache
def desks():
    """The user's own folders for downloads and such, which have other names in other languages."""
    told = small(HOME / ".config/user-dirs.dirs")
    return {HOME / name for name in re.findall(r'^XDG_\w+_DIR="\$HOME/([^"\n]+)"', told, re.M)}


def shared(folder):
    return folder in (HOME, *HOME.parents) or folder in desks() or folder.name.lower() in SHARED or os.path.ismount(folder)


def folders_of(path):
    """The game's own folders, from the one that the file is in up to the game's top one. None if the file lies among others."""
    found = []
    for folder in list(path.parents)[:FOLDERS]:
        if shared(folder):
            break
        found.append(folder)
    return found


def from_steam(folders):
    """The number that Steam has for the game in these folders, or ""."""
    if not folders or (common := folders[-1].parent).name.lower() != "common" or common.parent.name.lower() != "steamapps":
        return ""
    for name in names_in(common.parent):
        if re.fullmatch(r"appmanifest_\d+\.acf", name):
            told = re.search(r'"installdir"\s+"([^"\n]+)"', small(common.parent / name))
            if told and told[1].casefold() == folders[-1].name.casefold():
                return re.sub(r"\D", "", name)
    return ""


def from_epic(folder, names):
    """What Epic calls the game in this folder, or "": from Epic's own note, or from that of its anti-cheat."""
    if ".egstore" in names:
        notes = [name for name in names_in(folder / ".egstore") if name.endswith(".mancpn")]
        for name in notes[:3]:
            if told := entry_of(small(folder / ".egstore" / name), "CatalogNamespace"):
                return told
    if guard := next((name for name in names if name.lower() == "easyanticheat"), None):
        return entry_of(small(folder / guard / "Settings.json"), "sandboxid")
    return ""


def product(path):
    from valcon_store.windows import product as read  # Valcon Store reads the same from an installer
    return clean(read(path))


def own_name(stem):
    """"FortniteClient-Win64-Shipping" is Fortnite."""
    stem = re.sub(r"\s*\(\d+\)$", "", stem)
    while (shorter := ABOUT.sub("", stem)) != stem and shorter:
        stem = shorter
    return stem


def unreal(folders):
    """The top folder of a game that is made with Unreal, or None. Its real program lies in GAME/PROJECT/Binaries/Win64."""
    for at, folder in enumerate(folders[:-3]):
        if folder.name.lower() in ("win64", "wingdk") and folder.parent.name.lower() == "binaries":
            return folders[at + 3]
    return None


def look(path):
    """What this file belongs to. The path is absolute."""
    path = pathlib.Path(os.path.realpath(path))
    if not stat.S_ISREG(os.stat(path).st_mode):
        return Found()
    games, in_steam, at_epic = index()
    title, stem = product(path) if PROGRAM.search(path.name) else "", own_name(path.stem)
    title = "" if plain(title) in NO_NAMES else title
    folders = folders_of(path)
    base = unreal(folders)
    number = from_steam(folders)
    guards = {name: None for name, files in GUARDS if files.match(path.name)}
    game, for_linux, store, inside = by_steam(number), False, "steam" if number else "", []
    top = folders[-1].name if number else ""  # the game's own folder: the highest one that shows whose it is
    for folder in folders:
        names = names_in(folder)
        if not number and sum(bool(PROGRAM.search(name)) for name in names) > LOOSE:
            break  # many programs beside each other are no game
        inside.append(folder.name)
        if not game and (namespace := from_epic(folder, names)):
            game = at_epic.get(namespace)
            store = "epic" if ".egstore" in names else store
        if not game and "steam_appid.txt" in names:
            game = in_steam.get(small(folder / "steam_appid.txt", 32).strip())
        before = game, len(guards), for_linux
        deeper = [name for name in names if name.lower() in ("easyanticheat", "battleye")]
        if folder == path.parent and "Engine" in names:  # this may be Unreal's starter, with the game itself further down
            deeper += [f"{name}/Binaries/Win64" for name in names if "." not in name and name != "Engine"][:LOOSE]
        if folder == base:
            inside += [own_name(folder.name), *(own_name(name[:-4]) for name in names if PROGRAM.search(name))]
        for name in names + [name for guard in deeper for name in names_in(folder / guard)]:
            for_linux = for_linux or bool(FOR_LINUX.match(name))
            guards.update((guard, None) for guard, files in GUARDS if files.match(name))
        if not number and (store == "epic" and ".egstore" in names or before != (game, len(guards), for_linux)):
            top = (base or folder).name
    said = [games.get(plain(name)) for name in (title, stem, own_name(title)) if name]
    if not game and guards:
        game = next((game for game in [*said, *(games.get(plain(name)) for name in inside)] if game), None)
    if not game and (hit := next(filter(None, said), None)) and hit.status in ("refuses", "fails", "locked") and (
            plain(hit.name) in OWN_NAMES or len(hit.name.split()) > 1):
        game = hit  # such as its installer, which has no anti-cheat beside it yet
    name = game.name if game else clean(title or top or stem or path.name)
    return Found(game, name, list(guards) or (game.guards if game else []), for_linux, store, not game and bool(INSTALLER.match(path.name)))


# --- What does that mean here? -------------------------------------------------------------------

def listed(words):
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def streams(name):
    """True if NVIDIA has said that GeForce NOW plays it. Its own page has all others."""
    return bool(re.match(r"fortnite$|callofduty|tomclancysrainbowsixsiege", plain(name)))


def elsewhere(name):
    """The ways that don't need Linux."""
    import windows
    ways = [["geforcenow", "GeForce NOW"]] if streams(name) else []
    return ways + ([["windows", "Restart into Windows"]] if windows.entry() else [])


def stores(game, owned=""):
    """Where the anti-cheat's part for Linux comes with the game."""
    ways = []
    if game and game.steam and owned != "epic":
        ways.append(["steam", "Steam"])
    # Some games run only in the copy from Steam.
    if game and game.epic and not (ways and any(NOT_FROM_EPIC.search(note) for note in game.notes)):
        ways.append(["heroic", "Heroic, for Epic's games"])
    return ways or [["proton", "The gaming mode"]]


def judge(found):
    game, name, guards = found.game, found.name, found.guards
    if not guards and not game:
        return Verdict(NONE)
    guard = listed(guards) if guards else "Its anti-cheat"
    status = game.status if game else ""
    if found.itself:
        return judge_installer(guards[0])
    if status == "locked":
        return judge_locked(found)
    if status == "runs" or not game and found.for_linux:
        text = (f"{guard} runs on Linux with it. " if game else f"Its maker has put the part of {guard} for Linux beside it, so it probably runs. ")
        return Verdict(YES, f"{name} runs on Linux", text + "Start it in a way that brings that part along.", name, guards, [], stores(game, found.owned))
    if status in ("refuses", "fails") or not game and any(record().get(one, (1, 0))[0] == 0 and record()[one][1] > 3 for one in guards):
        text = {"refuses": f"Its maker does not allow {guard} on Linux.", "fails": f"Players report that {guard} stops it on Linux."}.get(
            status, f"No game with {guard} is known to run on Linux.")
        return Verdict(NO, f"{name} doesn't run on Linux", text + " No setting changes that. If the game has a part that you play alone, that part may still work.",
                       name, guards, [], elsewhere(name))
    if status == "planned":
        return Verdict(NO, f"{name} doesn't run on Linux yet", "Its maker has said that Linux will come. Until then, no setting makes it run online.",
                       name, guards, [], elsewhere(name))
    parts = [f"{runs} of {total} games with {one}" for one in guards if (told := record().get(one)) for runs, total in [told]]
    text = f"Each game's maker decides this. {listed(parts)} on the list run on Linux, and this one is not on it." if parts else \
        f"It uses {guard}, and its maker decides if that runs on Linux. The list doesn't have it."
    return Verdict(UNKNOWN, f"{name} may not run on Linux", text, name, guards, [], elsewhere(name))


def judge_installer(guard):
    """The file is an anti-cheat without its game."""
    runs, total = record().get(guard, (0, 0))
    if not runs or guard == "FACEIT":  # the games on the list run without FACEIT's own program, on their makers' servers
        return Verdict(NO, f"{guard} doesn't run on Linux", "This installs the anti-cheat itself, and its maker has made it for Windows only.", guard, [guard],
                       [], elsewhere(guard))
    return Verdict(UNKNOWN, f"{guard} comes with its games", "This installs only the anti-cheat, and it does nothing without a game. Each game brings the "
                   f"part that fits. {runs} of {total} games with it on the list run on Linux. Open the game itself, and Valcon says if it is one of them."
                   + " For games that check the whole start, Valcon gets Epic's service by itself." * (guard == "Easy Anti-Cheat"), guard, [guard])


def judge_locked(found):
    """The game runs only on a computer whose whole start it can check."""
    import anticheat
    name, others = found.name, elsewhere(found.name)
    missing = [[what, text] for what, good, text in anticheat.checks() if not good]
    doubts = [list(doubt) for doubt in anticheat.reported()]
    verdict = functools.partial(Verdict, LOCKED, game=name, guard=found.guards, missing=missing, doubts=doubts)
    if missing:
        return verdict(f"{name} can't run here yet", f"Its anti-cheat checks how the whole computer was started. {len(missing)} of its conditions "
                       f"{'is' if len(missing) == 1 else 'are'} not met.", ways=others)
    if anticheat.strict() and anticheat.served():
        return verdict(f"{name} can run now", "The computer was started the way that its anti-cheat asks for, and Epic's service for it is here.",
                       ways=stores(found.game) + others)
    if anticheat.strict():
        return verdict(f"{name} needs one more part", "The computer was started the right way, but Epic's service for the anti-cheat is missing.",
                       ways=[["locked-start", "Get it and restart"], *others])
    meets = "This computer meets Epic's conditions, but maybe not all that players report: see below." if doubts else "This computer meets the conditions."
    return verdict(f"{name} needs a special start", f"{meets} Restart once into the start that its anti-cheat accepts. After that, "
                   "the computer starts as usual.", ways=[["locked-start", "Restart for it"], *others])


class Late(Exception):
    pass


def ask(path):
    """The answer about a file. This runs on every double click, so it ends soon, and whatever goes wrong is no anti-cheat."""
    def stop(*_):
        raise Late
    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, SECONDS)
    try:
        found = look(path)
    except (Exception, Late):
        return Verdict(NONE)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)
    try:
        return judge(found)
    except Exception:
        return Verdict(NONE)
