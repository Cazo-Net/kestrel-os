"""Typing in languages that need more than a keyboard layout, with Fcitx.

KWin starts Fcitx and passes the keys through it, so programs need no setting of their own. Only programs
that still use X11 are told where to find it, from the next login on.
"""
import configparser
import os
import pathlib
import time

from system import run, write

FOLDER = pathlib.Path.home() / ".config/fcitx5"
FOR_X11 = pathlib.Path.home() / ".config/plasma-workspace/env/valcon-typing.sh"
STARTER = pathlib.Path("/usr/share/applications/org.fcitx.Fcitx5.desktop")
SCREEN_KEYBOARD = pathlib.Path("/usr/share/applications/com.github.maliit.keyboard.desktop")
FOR_MOUSE = pathlib.Path.home() / ".config/plasma-workspace/env/valcon-screen-keyboard.sh"
ENGINES = pathlib.Path("/usr/share/fcitx5/inputmethod")
# The engine of Fcitx for each, and its name. The packages are in "admin".
KINDS = {"pinyin": "Chinese, Pinyin", "chewing": "Chinese, Zhuyin", "mozc": "Japanese", "hangul": "Korean", "unikey": "Vietnamese"}


def ini(path):
    found = configparser.RawConfigParser(delimiters=("=",), comment_prefixes=("#",), interpolation=None, strict=False)
    found.optionxform = str
    found.read(path)
    return found


def save(found, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as file:
        found.write(file, space_around_delimiters=False)


def ready(kind):
    return STARTER.exists() and (ENGINES / f"{kind}.conf").exists()


def current(command):
    """The chosen one, or "" when KWin doesn't start Fcitx."""
    if not command.endswith(STARTER.name):
        return ""
    return ini(FOLDER / "profile").get("Groups/0", "DefaultIM", fallback="") or "other"


def profile(kind, layout, old):
    """Fcitx's list: the layout of the keyboard, then the chosen language, then what the user added in Fcitx."""
    group = "Groups/0"
    mine = [old[part] for part in old.sections() if part.startswith(f"{group}/Items/")]
    others = [item["Name"] for item in mine if item.get("Name") and item["Name"] not in KINDS and not item["Name"].startswith("keyboard-")]
    new = configparser.RawConfigParser()
    new.optionxform = str
    new[group] = {"Name": "Default", "Default Layout": layout, "DefaultIM": kind}
    for i, name in enumerate([f"keyboard-{layout}", kind, *others]):
        new[f"{group}/Items/{i}"] = {"Name": name, "Layout": ""}
    new["GroupOrder"] = {"0": "Default"}
    return new


def first_time():
    """Colors that fit the desktop, and nothing that is typed goes to a server for better guesses."""
    looks, main = FOLDER / "conf/classicui.conf", FOLDER / "config"
    if not looks.exists():
        looks.parent.mkdir(parents=True, exist_ok=True)
        looks.write_text("Theme=default\nDarkTheme=default-dark\nUseDarkTheme=True\nUseAccentColor=True\n")
    if not main.exists():
        main.write_text("[Behavior/DisabledAddons]\n0=cloudpinyin\n")


def choose(kind, layout):
    """Turn typing in this language on, or off with "". layout is the keyboard's own, such as "us" or "de-neo"."""
    FOR_MOUSE.unlink(missing_ok=True)
    write("kwinrc", "Wayland", "InputMethod", "")   # KWin ends Fcitx, which would write its old list over ours
    if not kind:
        FOR_X11.unlink(missing_ok=True)
        return
    for _try in range(20):
        if not run("pgrep", "-u", os.getuid(), "-x", "fcitx5", check=False):
            break
        time.sleep(0.3)
    save(profile(kind, layout, ini(FOLDER / "profile")), FOLDER / "profile")
    first_time()
    FOR_X11.parent.mkdir(parents=True, exist_ok=True)
    FOR_X11.write_text("export XMODIFIERS=@im=fcitx\n")
    write("kwinrc", "Wayland", "InputMethod", STARTER)


def show_keyboard(on):
    """The keyboard on the screen. KWin runs it in the place of Fcitx, and by itself shows it only to a finger or a pen."""
    if on:
        FOR_X11.unlink(missing_ok=True)
        FOR_MOUSE.parent.mkdir(parents=True, exist_ok=True)
        FOR_MOUSE.write_text("export KWIN_IM_SHOW_ALWAYS=1\n")
        write("kwinrc", "Wayland", "InputMethod", SCREEN_KEYBOARD)
    else:
        FOR_MOUSE.unlink(missing_ok=True)
        write("kwinrc", "Wayland", "InputMethod", "")
