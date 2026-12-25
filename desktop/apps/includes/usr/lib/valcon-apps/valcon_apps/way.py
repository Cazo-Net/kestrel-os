"""What a file is, and which part of Valcon opens it. The store, valcon-open and the assistant all ask here, so they give the same answer.

The file is only read. Each side knows its own files: valcon_windows, valcon_linux, and Valcon Gaming for protection against cheating.
"""
import os
import pathlib

from valcon_linux import look as linux
from valcon_windows import look as windows

GAMING = ["/usr/bin/valcon-gaming", "can-run"]
SIDES = {"exe": ("windows", "A program for Windows"), "msi": ("windows", "An installer for Windows"), "appimage": ("linux", "A program for Linux in one file"),
         "deb": ("linux", "A package for Debian"), "flatpak": ("linux", "A link to an app for Linux")}
HOW = {"windows": "Valcon Store runs it behind a seal, apart from your files.", "appimage": "Valcon Store runs it behind a seal, apart from your files.",
       "deb": "Valcon Store installs it and asks for your password. A package can change everything on the computer.",
       "flatpak": "Valcon Store gets the app, if it comes from Flathub."}


def client(path):
    """The folder of the client whose workspace this file belongs to, or None. Programs in the workspace can write there, so nothing may start such a file outside."""
    places = pathlib.Path(os.path.abspath(path)), pathlib.Path(os.path.realpath(path))   # a link may lead in or out
    for scope in (pathlib.Path.home() / "engagements").glob("*/scope.toml"):
        for part in ("home", "work", "inbox", "tool-home"):
            inside = scope.parent / part
            if any(place.is_relative_to(base) for place in places for base in (inside, inside.resolve())):
                return scope.parent
    return None


def look(path):
    """What the side that knows this file says about it. Empty for everything that is no program from outside."""
    return windows.look(path) or linux.look(path)


def is_ours(path):
    """True if KDE leads a file with this name or content to valcon-open. When nobody here knows the file, it is damaged, and asking KDE would never end."""
    from gi.repository import Gio
    try:
        with open(path, "rb") as file:
            head = file.read(4096)
    except OSError:
        head = b""
    kinds = {Gio.content_type_guess(path, None)[0], Gio.content_type_guess(None, head)[0], Gio.content_type_guess(path, head)[0]}
    return any(app and app.get_id() == "valcon-open.desktop" for app in (Gio.AppInfo.get_default_for_type(kind, False) for kind in kinds))


def at_once(path):
    """The command for a program that ran here before, which opens without the store, or None. What it takes is only loaded for such files."""
    if path.lower().endswith((".exe", ".msi")):
        from valcon_windows import apps
        if apps.opens_at_once(path):
            return ["valcon-windows", "open", "--key", windows.key(path), path]
        return None
    if linux.look(path).get("run") == "appimage":
        from valcon_linux import apps
        return ["valcon-linux-app", "open", path] if apps.opens_at_once(path) else None
    return None


def run_here(command):
    """Run one of Valcon's own commands in this process, as if it had been started by itself. It ends there, and does not come back.

    Whoever asks at_once() has loaded what looks at programs, and for most of them has read the whole file for its key. Another start of
    Python would load and read all of it once more, and for a large program the second reading is what a person waits for.
    """
    import sys
    sys.argv = [f"/usr/bin/{command[0]}", *command[1:]]
    try:
        with open("/proc/self/comm", "w") as name:   # what a list of processes shows: the command that this is from now on
            name.write(command[0])
    except OSError:
        pass
    with open(sys.argv[0], encoding="utf-8") as file:
        code = compile(file.read(), sys.argv[0], "exec")
    exec(code, {"__name__": "__main__", "__file__": sys.argv[0]})
    sys.exit(0)


def guarded(path, gaming=GAMING):
    """What Valcon Gaming says about the protection against cheating in this game, if it has one. Such a game needs more than this layer."""
    import json   # here, because only a program for Windows comes this far
    import subprocess
    try:
        said = json.loads(subprocess.run([*gaming, "--json", path], stdin=subprocess.DEVNULL, capture_output=True, timeout=5).stdout)
        return "" if said["answer"] == "none" else ". ".join(filter(None, (windows.clean(said["title"], 120), windows.clean(said["text"], 400))))
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return ""


def decide(path):
    """The answer for this file: side, what it is, whether it can run, and how or why not. side is "" for everything that is no program from outside."""
    facts = look(path)
    if facts and (of := client(path)):
        return {"side": "client", "what": f"A program in the folder of the client {windows.clean(of.name)}", "runs": None, "how": "It opens only in the client's workspace, apart from your files and other clients."}
    if not facts:
        return {"side": "", "what": "", "runs": None, "how": "Valcon opens it with the app for this kind of file."}
    run = facts.get("run", "")
    side, what = SIDES.get(run, ("other", "A program for another system"))
    if "stop" in facts:
        return {"side": side, "what": what, "runs": False, "how": f"{facts['stop']} Valcon Store looks for an app that does the same."}
    if side == "windows" and (guard := guarded(path)):
        return {"side": "game", "what": "A game with protection against cheating", "runs": None, "how": guard}
    return {"side": side, "what": what, "runs": True, "how": HOW.get(run) or HOW[side]}
