"""The games on this computer: those in Steam, those in the menu, and those that the user added."""
import configparser
import os
import pathlib
import re
import stat
from dataclasses import dataclass

from valcon_apps.addon import Problem

HOME = pathlib.Path.home()
DATA = pathlib.Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
MENU = DATA / "applications"
# Also read by the window manager's part, in desktops/kde/games.
CHOSEN = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "valcon/games"
STEAM = HOME / ".var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps"
TOOL = "/usr/bin/valcon-gaming"
OWN = "valcon-game-"
START = "valcon-gaming start "
# They are in the menu as games, but only open them.
LAUNCHERS = {"valcon-gaming", "com.valvesoftware.Steam", "steam", "com.heroicgameslauncher.hgl", "net.lutris.Lutris", "com.usebottles.bottles",
             "com.nvidia.geforcenow", "org.prismlauncher.PrismLauncher", "io.itch.itch", "org.libretro.RetroArch", "org.kde.gcompris-launcher"}
# Parts that Steam lists like games.
PARTS = re.compile(r"(Proton( |$)|Steam Linux Runtime|Steamworks Common)")


@dataclass
class Game:
    key: str
    name: str
    kind: str  # "steam", "menu" or "own"
    icon: str = "input-gaming"


def folders():
    """Where menu entries are, the user's own first."""
    system = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    flatpak = [DATA / "flatpak/exports/share", "/var/lib/flatpak/exports/share"]
    return list(dict.fromkeys(pathlib.Path(folder) / "applications" for folder in [DATA, *flatpak, *system] if str(folder)))


def parse(path):
    file = configparser.RawConfigParser(strict=False, interpolation=None, delimiters=("=",), comment_prefixes=("#",))
    file.optionxform = str
    try:
        file.read(path, encoding="utf-8")
        return dict(file["Desktop Entry"])
    except (configparser.Error, KeyError, UnicodeDecodeError, OSError):
        return {}


def entry(app):
    """What the menu says about this app, or {}."""
    if not app or "/" in app:
        return {}
    return next((found for folder in folders() if (found := parse(folder / f"{app}.desktop"))), {})


def entries():
    found = {}
    for folder in folders():
        for path in sorted(folder.glob("*.desktop")):
            if path.stem not in found:
                found[path.stem] = parse(path)
    return {app: told for app, told in found.items()
            if told.get("Type") == "Application" and "true" not in (told.get("Hidden"), told.get("NoDisplay")) and told.get("Name")}


def started_by(program):
    """The name of the app in the menu that this program belongs to, or "". Many games don't name themselves like their menu entry."""
    name = pathlib.Path(program).name
    for app, told in entries().items():
        if told.get("Exec", "").startswith(START):
            if name and pathlib.Path(told["Exec"].removeprefix(START).strip('"')).name == name:
                return app
            continue
        words = [word for word in told.get("Exec", "").split() if "=" not in word and word not in ("env", TOOL, pathlib.Path(TOOL).name)]
        if name and words and pathlib.Path(words[0].strip('"')).name == name:
            return app
    return ""


def is_game(told):
    return "Game" in told.get("Categories", "").split(";")


def chosen(app):
    """True or False if the user said that this app is a game or is none, otherwise None."""
    if app:
        for answer, folder in (True, "yes"), (False, "no"):
            if (CHOSEN / folder / app).exists():
                return answer


def choose(app, game):
    """Remember that this app is a game, or that it is none."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+", app):
        raise Problem("The name of this app can't be used.")
    normal = is_game(entry(app))
    for answer, folder in (True, "yes"), (False, "no"):
        mark = CHOSEN / folder / app
        if game == answer != normal:
            mark.parent.mkdir(parents=True, exist_ok=True)
            mark.touch()
        else:
            mark.unlink(missing_ok=True)


def values(text, word):
    """What Steam wrote behind this word in one of its files. It puts a backslash before quotes and backslashes."""
    return [re.sub(r"\\(.)", r"\1", value) for value in re.findall(rf'"{word}"\s+"((?:[^"\\\n]|\\.)+)"', text)]


def read(path):
    try:
        return path.read_text(errors="replace")
    except OSError:  # Steam replaces its files while they are read, and a drive can go away
        return ""


def libraries():
    """The folders where Steam on this desktop keeps its games, also those on other drives."""
    others = [pathlib.Path(path) / "steamapps" for path in values(read(STEAM / "libraryfolders.vdf"), "path")]
    return list(dict.fromkeys([STEAM, *(folder for folder in others if folder.is_absolute())]))


def in_steam():
    found = {}
    for manifest in (path for folder in libraries() for path in folder.glob("appmanifest_*.acf")):
        text = read(manifest)
        number, name = (next(iter(values(text, word)), "") for word in ("appid", "name"))
        if number.isdigit() and name and not PARTS.match(name):
            found.setdefault(number, Game(number, name, "steam"))
    return list(found.values())


def games():
    """All of them, and the other apps as {name of the app: its title}, which the user can call a game."""
    found, others = in_steam(), {}
    for app, told in entries().items():
        if app in LAUNCHERS:
            continue
        said = chosen(app)
        if is_game(told) if said is None else said:
            found.append(Game(app, told["Name"], "own" if told.get("Exec", "").startswith(START) else "menu", told.get("Icon") or "input-gaming"))
        else:
            others[app] = told["Name"]
    return sorted(found, key=lambda game: game.name.lower()), others


def play(game):
    """The command that starts it."""
    if game.kind == "steam":
        return [TOOL, "steam", f"steam://rungameid/{game.key}"]
    path = next(path for folder in folders() if (path := folder / f"{game.key}.desktop").exists())
    return ["kioclient", "exec", str(path)]


def quoted(text):
    """As one word on the Exec line of a menu entry, where a backslash is read twice."""
    word = re.sub(r'(["`$\\])', r"\\\1", text).replace("%", "%%")
    return '"' + word.replace("\\", "\\\\") + '"'


def add(path):
    """Put a game that is a file into the menu, and so into the list."""
    path = pathlib.Path(path)
    if not path.is_file():
        raise Problem("This file is not there any more.")
    if not str(path).isprintable():
        raise Problem("Rename this file or its folder first. The name has signs that a menu entry can't hold.")
    with path.open("rb") as file:
        start = file.read(4)
    if start[:2] == b"MZ" or path.suffix.lower() == ".msi":
        raise Problem("This is a Windows game. Steam can run it: in Steam, choose Games, then Add a Non-Steam Game. "
                      "The separate account for games can run it too.")
    if start != b"\x7fELF" and start[:2] != b"#!":
        raise Problem("This is not a program. Choose the file that starts the game.")
    if not os.access(path, os.X_OK):
        path.chmod(path.stat().st_mode | stat.S_IXUSR)  # a download never has this
    name = re.sub(r"[._-](x86_64|amd64|linux|AppImage|sh|bin|x64)\b", "", path.name, flags=re.I).replace("_", " ").strip(" .-") or path.name
    base = OWN + (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "game")
    app, n = base, 2
    while (MENU / f"{app}.desktop").exists():
        app, n = f"{base}-{n}", n + 1
    MENU.mkdir(parents=True, exist_ok=True)
    (MENU / f"{app}.desktop").write_text(f"[Desktop Entry]\nType=Application\nName={name}\nComment=Added in Settings\nExec={START}{quoted(str(path))}\n"
                                         "Icon=input-gaming\nCategories=Game;\n")
    return app


def remove(game):
    """Take it off the list. The game itself stays."""
    if game.kind == "own":
        (MENU / f"{game.key}.desktop").unlink(missing_ok=True)
    elif game.kind == "menu":
        choose(game.key, False)
