"""Looks, inside a running desktop, at what small programs load when they open, and opens KDE's file
dialog. desktop_test.py copies this file into the virtual machine. It measures no time: what keeps
programs quick is that they leave these libraries out (desktops/kde/app-start). Prints one line of
JSON for each check.
"""
import json
import os
import re
import subprocess
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

HEAVY = "libQt6Quick", "libKF6KIOWidgets"
PICTURES = 5    # kinds of pictures that a small program may load; Debian's way loads all thirty
PART = "KDEPlasmaPlatformThemeKio.so"


def report(name, passed, detail=""):
    print(json.dumps({"check": name, "passed": bool(passed), "detail": str(detail)[:300]}), flush=True)


def loaded(pid="self"):
    """The files that a program has in memory, by name, with their folder."""
    with open(f"/proc/{pid}/maps") as maps:
        return {m[2]: m[1] for m in re.finditer(r"/(?:.*/)?([^/\n]+)/([^/\n]+)$", maps.read(), re.M)}


def too_much(files):
    pictures = sorted(name for name, folder in files.items() if folder == "imageformats")
    return [name for name in sorted(files) if name.startswith(HEAVY)] + (pictures if len(pictures) > PICTURES else [])


def shows(title):
    """Whether KWin knows a window with this title."""
    found = subprocess.run(["busctl", "--user", "--json=short", "call", "org.kde.KWin", "/WindowsRunner", "org.kde.krunner1", "Match", "s", title],
                           capture_output=True, text=True).stdout
    return found and any(title == window[1] for window in json.loads(found)["data"][0])


def look_into(command, title):
    program = subprocess.Popen([command], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 120
    while not (shown := shows(title)) and program.poll() is None and time.time() < end:
        time.sleep(0.5)
    time.sleep(3)      # the icons of its first picture
    files = loaded(program.pid) if program.poll() is None else {}
    extra = too_much(files)
    report(f"{title} opens without libraries that it doesn't use", shown and "libQt6Widgets.so.6" in " ".join(files) and not extra,
           " ".join(extra) or ("" if shown else "no window"))
    program.terminate()
    program.wait()


look_into("kcalc", "Calculator")
look_into("valcon-settings", "Valcon Settings")

app = QApplication([])
report("Qt for Python starts from its compiled files", "/shiboken6/files.dir/" in sys.modules["shibokensupport"].__file__, sys.modules["shibokensupport"].__file__)
early = PART in loaded()
dialog = QFileDialog(None, "Pick a file", os.path.expanduser("~"))
QTimer.singleShot(0, dialog.open)
end, kind = time.time() + 120, ""
while kind != "KDEPlatformFileDialog" and time.time() < end:
    app.processEvents()
    time.sleep(0.02)
    kind = next((w.metaObject().className() for w in app.topLevelWidgets() if w is not dialog and w.isVisible() and w.windowTitle() == "Pick a file"), "")
report("The file dialog is KDE's, and its part is loaded only then", kind and not early and PART in loaded(),
       "loaded from the start" if early else kind or "no dialog of KDE")
sys.stdout.flush()
os._exit(0)
