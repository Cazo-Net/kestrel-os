"""Themes and the look of the desktop. Customize does the work, so this page leads there."""
import importlib.machinery
import importlib.util
import re
import time

import miniature
from choices import Choices, Picture
from system import Failed, kde_changed, open_app, read, read_bool, run, write
from widgets import Choice, Page, Pictures, Segments, Switch, button

TOOL = "/usr/bin/valcon-desktop"
LARGE = 13
FONTS = (("General", "font"), ("General", "menuFont"), ("General", "toolBarFont"), ("General", "smallestReadableFont"), ("General", "fixed"), ("WM", "activeFont"))


def desktop():
    """valcon-desktop as a module, for its list of themes."""
    loader = importlib.machinery.SourceFileLoader("valcon_desktop", TOOL)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_desktop", loader))
    loader.exec_module(module)
    return module


def animations():
    try:
        return float(read("kdeglobals", "KDE", "AnimationDurationFactor", default="1"))
    except ValueError:
        return 1.0


def set_animations(speed):
    write("kdeglobals", "KDE", "AnimationDurationFactor", speed)
    kde_changed(3)


def text_size():
    parts = read("kdeglobals", "General", "font").split(",")
    try:
        return round(float(parts[1]))
    except (IndexError, ValueError):
        return 11


def set_text_size(points):
    """Change all fonts by the same number of points."""
    change = points - text_size()
    for group, key in FONTS:
        parts = read("kdeglobals", group, key).split(",")
        if len(parts) > 1:
            parts[1] = f"{max(6, float(parts[1]) + change):g}"
            write("kdeglobals", group, key, ",".join(parts))
    kde_changed(1)   # for the frames of windows. Running programs listen to this one:
    run("busctl", "--user", "emit", "/KDEPlatformTheme", "org.kde.KDEPlatformTheme", "refreshFonts")


def asked(*words):
    """What valcon-desktop answers, or None when this version of the desktop does not have that setting."""
    try:
        return re.findall(r"[a-z]+", run(TOOL, *words).lower())
    except Failed:
        return None


def theme_pictures(themes, change, least, notes=True):
    """All themes as small desktops. change(name) is called for the one that the user picks."""
    choices = Choices(least, most=3 if notes else 6)
    choices.fill([Picture(name, theme["title"].removeprefix("Valcon "), lambda size, scale, t=theme: miniature.theme(t, size, scale),
                          theme["description"] if notes else "") for name, theme in themes.items()])
    choices.chosen.connect(change)
    return choices


def set_theme(name):
    run(TOOL, "theme", name)


class Appearance(Page):
    name, title, icon, again = "look", "Desktop", "draw-brush-symbolic", 0
    also = ("themes", "appearance")
    note = "Themes, bar, windows and terminal."
    words = "theme color colour dark light wallpaper background dock terminal font icons look"
    more = (("kcm_wallpaper", "Wallpaper"), ("kcm_colors", "Colors"), ("kcm_fonts", "Fonts"), ("kcm_icons", "Icons"),
            ("kcm_cursortheme", "Pointer"), ("kcm_style", "Look of the controls"), ("kcm_desktoptheme", "Look of the panels"),
            ("kcm_kwindecoration", "Window frames"), ("kcm_kwin_effects", "Animations and effects"), ("kcm_splashscreen", "Loading screen"),
            ("kcm_lookandfeel", "Global themes"), ("kcm_sddm", "Login screen"))

    def build(self):
        self.desktop = desktop()
        self.pictures = theme_pictures(self.desktop.themes(), lambda name: self.do(lambda: set_theme(name)), 230)
        self.theme_row = self.card("Theme", bare=True).add(Pictures(
            "Colors, wallpaper, terminal and lock screen", "One click changes them together.", self.pictures, "dark light mode theme"))
        look = self.card("Desktop")
        self.moves = self.switch(look, "Animations", "Short movements when things open.", "motion effects reduce", lambda on: set_animations(0.75 if on else 0.0))
        self.snap = look.row("Snap windows side by side", "New windows fill the free space.", Switch(), words="tiling arrange")
        self.snap.control.chosen.connect(self.set_snap)
        self.hide_bar = self.switch(look, "Hide the bar", "It appears when the mouse reaches the edge. When off, it hides only below a window of full size.", "panel autohide", lambda on: run(TOOL, "dock-hiding", "autohide" if on else "dodgewindows"))
        self.large = self.switch(look, "Large text", "Makes everything easier to read.", "font size bigger", lambda on: set_text_size(LARGE if on else 11))
        self.dock = look.row("Place of the bar", "It has your apps, the clock and the status icons.",
                             Segments((("left", "Left"), ("bottom", "Bottom"), ("right", "Right"))), words="panel taskbar launcher bar")
        self.dock.control.chosen.connect(lambda side: self.do(lambda: run(TOOL, "dock", side)))
        self.fast = self.switch(look, "Performance mode", "Fewer effects and less work in the background, for slower computers.", "fast speed slow lag effects blur",
                                lambda on: run(TOOL, "performance", "on" if on else "off"))
        for title, note, page, words in (
                ("Windows and workspaces", "Arrange windows side by side, gaps, number of workspaces.", "windows", "tiling virtual desktops"),
                ("Terminal", "Colors, font, transparency and prompt.", "terminal", "konsole console shell prompt cursor opacity")):
            look.row(title, note, button("Open", lambda p=page: self.do(lambda: open_app("valcon-customize", p))), words=words)
        self.speed = look.row("Speed of animations", "", Choice(((0.0, "Off"), (0.5, "Fast"), (0.75, "Valcon's own speed"), (1.0, "Normal"), (2.0, "Slow"))),
                              words="motion speed effects reduce", advanced=True)
        self.speed.control.chosen.connect(lambda v: self.do(lambda: set_animations(v)))

    def switch(self, card, title, note, words, change):
        row = card.row(title, note, Switch(), words=words)
        row.control.chosen.connect(lambda on: self.do(lambda: change(on)))
        return row

    def set_snap(self, on):
        self.snap.control.setEnabled(False)

        def work():
            run(TOOL, "tiling", "on" if on else "off")
            time.sleep(2)   # KWin starts the script late. Turned off before that, it would stay without a way to stop it.
        self.do(work)

    def load(self):
        return {"theme": self.desktop.current_theme(), "speed": animations(), "snap": read_bool("kwinrc", "Plugins", "krohnkiteEnabled"), "hide": asked("dock-hiding"), "dock": asked("dock"),
                "large": text_size() >= LARGE, "fast": asked("performance", "status") if hasattr(self.desktop, "set_performance") else None}

    def show_state(self, state):
        self.pictures.show_value(state["theme"])
        self.moves.control.show_value(state["speed"] > 0)
        self.speed.control.show_value(state["speed"], "Your own speed")
        self.large.control.show_value(state["large"])
        self.snap.control.show_value(state["snap"])
        self.snap.control.setEnabled(True)
        for row, words, on in ((self.hide_bar, state["hide"], "autohide"), (self.fast, state["fast"], "on")):
            row.set_available(words is not None)
            row.control.show_value(on in (words or []))
        side = next((word for word in state["dock"] or [] if word in ("left", "bottom", "right")), None)
        self.dock.set_available(side)
        self.dock.control.show_value(side)
