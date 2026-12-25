"""What a file is, and which part of Valcon opens it. The store, valcon-open and the assistant all ask here, so they give the same answer.

The file is only read. Each side knows its own files: valcon_windows, valcon_linux, and Valcon Gaming for protection against cheating.
"""
import json
import subprocess

from valcon_linux import look as linux
from valcon_windows import look as windows
from valcon_windows.apps import clean

GAMING = ["/usr/bin/valcon-gaming", "can-run"]
SIDES = {"exe": ("windows", "A program for Windows"), "msi": ("windows", "An installer for Windows"), "appimage": ("linux", "A program for Linux in one file"),
         "deb": ("linux", "A package for Debian"), "flatpak": ("linux", "A link to an app for Linux")}
HOW = {"windows": "Valcon Store runs it behind a seal, apart from your files.", "appimage": "Valcon Store runs it behind a seal, apart from your files.",
       "deb": "Valcon Store installs it and asks for your password. A package can change everything on the computer.",
       "flatpak": "Valcon Store gets the app, if it comes from Flathub."}


def guarded(path, gaming=GAMING):
    """What Valcon Gaming says about the protection against cheating in this game, if it has one. Such a game needs more than this layer."""
    try:
        said = json.loads(subprocess.run([*gaming, "--json", path], stdin=subprocess.DEVNULL, capture_output=True, timeout=5).stdout)
        return "" if said["answer"] == "none" else ". ".join(filter(None, (clean(said["title"], 120), clean(said["text"], 400))))
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return ""


def decide(path):
    """The answer for this file: side, what it is, whether it can run, and how or why not. side is "" for everything that is no program from outside."""
    facts = windows.look(path) or linux.look(path)
    if not facts:
        return {"side": "", "what": "", "runs": None, "how": "Valcon opens it with the app for this kind of file."}
    run = facts.get("run", "")
    side, what = SIDES.get(run, ("other", "A program for another system"))
    if "stop" in facts:
        return {"side": side, "what": what, "runs": False, "how": f"{facts['stop']} Valcon Store looks for an app that does the same."}
    if side == "windows" and (guard := guarded(path)):
        return {"side": "game", "what": "A game with protection against cheating", "runs": None, "how": guard}
    return {"side": side, "what": what, "runs": True, "how": HOW.get(run) or HOW[side]}
