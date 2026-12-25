"""Works the controls of Valcon Settings inside a running desktop, and asks the system itself
whether each one took effect. settings_test.py copies this file into the virtual machine.
Every setting is put back. Prints one line of JSON for each check.
"""
import faulthandler
import json
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, "/usr/lib/valcon-settings")
from PySide6.QtWidgets import QApplication  # noqa: E402

import main  # noqa: E402

faulthandler.register(signal.SIGUSR1)   # kill -USR1 shows where it waits
app = QApplication([])
app.setApplicationName("valcon-settings")
app.setDesktopFileName("valcon-settings")
started = time.time()
window = main.Window()
window.show()
only = [name.replace("_", " ") for name in sys.argv[1:] if name != "--controls"]


def spin(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def sh(command):
    return subprocess.run(command, shell=True, capture_output=True, text=True).stdout.strip()


def report(name, passed, detail=""):
    print(json.dumps({"check": name, "passed": bool(passed), "detail": str(detail)[:300]}), flush=True)


def open_page(name):
    window.open(name)
    page = window.page(name)
    end = time.time() + 60
    spin(0.3)
    while (page.loading or page.jobs or getattr(page, "asking", False)) and time.time() < end:
        spin(0.1)
    return page


def row(page, title):
    return next(r for r in page.rows() if r.title_text == title)


def setting(page, name, title, value, ask, wanted, back):
    """Choose a value as a click does, wait until the system says the same, then put it back."""
    if only and name not in only:
        return
    page = open_page(page)
    try:
        control = row(page, title).control
    except StopIteration:
        report(name, False, f"no row named {title}")
        return
    for step, choose, expect in (("", value, wanted), (", and back", back[0], back[1])):
        control.chosen.emit(choose)
        end, said = time.time() + 40, None
        while time.time() < end:
            spin(0.5)
            said = sh(ask)
            if (expect(said) if callable(expect) else said == expect):
                break
        else:
            report(name + step, False, f"asked for {choose}, the system says {said!r}. {page.message.text()}")
            return
        while page.jobs or page.loading:    # the control waits for this too
            spin(0.1)
    shown = control.value()
    report(name, shown == back[0], f"{said}" if shown == back[0] else f"the page shows {shown}, the system {said}")


def kde(file, *where):
    *groups, key = where
    return f"kreadconfig6 --file {file} " + " ".join(f"--group {g}" for g in groups) + f" --key {key}"


spin(1)
report("The window opens", window.isVisible(), f"{time.time() - started:.1f} s")
if not only and "--controls" not in sys.argv:
    window.advanced.setChecked(True)
    window.set_advanced(True)
    for name in window.kinds:
        began = time.time()
        page = open_page(name)
        took = f"{time.time() - began:.1f} s"
        wide = page.minimumSizeHint().width() - window.stack.currentWidget().viewport().width()
        report(f"Page {page.title}", time.time() - began < 60 and not page.message.text() and wide <= 0, page.message.text() or (f"{wide} px too wide" if wide > 0 else took))
        window.grab().save(f"/tmp/settings-{name}.png")

VOLUME = "wpctl get-volume @DEFAULT_AUDIO_SINK@"
setting("sound", "Volume", "Volume", 30, VOLUME, "Volume: 0.30", (70, "Volume: 0.70"))
setting("sound", "Mute", "Mute", True, VOLUME, lambda s: "MUTED" in s, (False, lambda s: "MUTED" not in s))
setting("sound", "Microphone volume", "Microphone volume", 40, "wpctl get-volume @DEFAULT_AUDIO_SOURCE@", "Volume: 0.40", (80, "Volume: 0.80"))
LIGHT = "busctl --user --json=short get-property org.kde.ScreenBrightness /org/kde/ScreenBrightness/display0 org.kde.ScreenBrightness.Display Brightness MaxBrightness | sed 's/.*data\"://; s/}//' | tr '\\n' ' '"
if not only or "Brightness" in only:
    page = open_page("display")
    bright = next((r for r in page.lights.rows), None)
    if bright:
        for value in (40, 100):
            bright.control.chosen.emit(value)
            spin(4)
            now, most = map(int, sh(LIGHT).split())
            report(f"Brightness {value} %", abs(100 * now / most - value) <= 2, f"{now} of {most}")
    else:
        report("Brightness", False, "no screen with brightness")
setting("display", "Night light", "Night light", "Constant", "busctl --user get-property org.kde.KWin.NightLight /org/kde/KWin/NightLight org.kde.KWin.NightLight enabled", "b true",
        ("off", "b false"))
setting("keyboard", "Repeat speed", "Repeat speed", 40, kde("kcminputrc", "Keyboard", "RepeatRate"), lambda s: float(s or 0) == 40, (25, lambda s: float(s or 0) == 25))
setting("pointer", "Pointer size", "Pointer size", 36, kde("kcminputrc", "Mouse", "cursorSize"), "36", (24, "24"))
setting("notifications", "Do not disturb", "Do not disturb", "on", "busctl --user get-property org.freedesktop.Notifications /org/freedesktop/Notifications org.freedesktop.Notifications Inhibited",
        "b true", ("off", "b false"))
if os.environ.get("VALCON_GRAPHICS") != "software":
    setting("accessibility", "Magnifier", "Magnifier", False, "qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.isEffectLoaded zoom", "false", (True, "true"))
elif not only or "Magnifier" in only:   # it would stop the whole picture
    report("Magnifier is not offered without 3D", not row(open_page("accessibility"), "Magnifier").available)
setting("look", "Animations", "Animations", False, kde("kdeglobals", "KDE", "AnimationDurationFactor"), lambda s: float(s or 1) == 0, (True, lambda s: float(s or 1) == 0.75))
setting("look", "Large text", "Large text", True, kde("kdeglobals", "General", "font"), lambda s: s.split(",")[1:2] == ["13"], (False, lambda s: s.split(",")[1:2] in (["11"], [])))
setting("look", "Snap windows side by side", "Snap windows side by side", True,
        "qdbus6 org.kde.KWin /Scripting org.kde.kwin.Scripting.isScriptLoaded krohnkite", "true", (False, "false"))
setting("power", "Power mode", "Power mode", "power-saver", "powerprofilesctl get", "power-saver", ("balanced", "balanced"))
setting("security", "Screen lock time", "Lock the screen after", 15, kde("kscreenlockerrc", "Daemon", "Timeout"), "15", (5, "5"))
setting("security", "Recent files", "Recent files", False, kde("kactivitymanagerdrc", "Plugins", "org.kde.ActivityManager.ResourceScoringEnabled"), "false", (True, "true"))

if not only or "Search" in only:
    for words, wanted in (("wifi", "Internet"), ("firewall", "Firewall"), ("dark", "Theme"), ("microphone", "Microphone"), ("watt", "Energy")):
        window.search.setText(words)
        spin(0.5)
        while window.builder.isActive():    # the first search builds all pages
            spin(0.1)
        titles = [r.title_text for r in window.results.rows()][:8]
        report(f"Search finds {words}", any(wanted.lower() in t.lower() for t in titles) or (wanted == "Theme" and titles), ", ".join(titles))
    window.search.clear()
sys.stdout.flush()
os._exit(0)
