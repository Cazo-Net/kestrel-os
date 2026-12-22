"""Themes and the look of the desktop. Valcon Customize does the work, so this page leads there."""
import importlib.machinery
import importlib.util
import re
import time

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QGridLayout, QSizePolicy

from system import Failed, kde_changed, open_app, read, read_bool, run, write
from widgets import Choice, Page, Segments, Switch, button, over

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
    return float(read("kdeglobals", "KDE", "AnimationDurationFactor", default="1"))


def set_animations(speed):
    write("kdeglobals", "KDE", "AnimationDurationFactor", speed)
    kde_changed(3)


def text_size():
    parts = read("kdeglobals", "General", "font").split(",")
    return round(float(parts[1])) if len(parts) > 1 else 11


def set_text_size(points):
    """Change all fonts by the same number of points."""
    change = points - text_size()
    for group, key in FONTS:
        parts = read("kdeglobals", group, key).split(",")
        if len(parts) > 1:
            parts[1] = f"{max(6, float(parts[1]) + change):g}"
            write("kdeglobals", group, key, ",".join(parts))
    kde_changed(1)


def asked(*words):
    """What valcon-desktop answers, or None when this version of the desktop does not have that setting."""
    try:
        return re.findall(r"[a-z]+", run(TOOL, *words).lower())
    except Failed:
        return None


class Theme(QAbstractButton):
    """A small drawing of a theme in the theme's own colors."""

    def __init__(self, name, title):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setMaximumWidth(176)
        self.setText(title)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        scheme = f"/usr/share/color-schemes/Valcon{name.capitalize()}.colors"
        self.back, self.accent, self.ink = (QColor(*map(int, read(scheme, group, key, default="128,128,128").split(",")[:3])) for group, key in (
            ("Colors:Window", "BackgroundNormal"), ("Colors:Selection", "BackgroundNormal"), ("Colors:Window", "ForegroundNormal")))

    def sizeHint(self):
        return QSize(176, 124)

    def minimumSizeHint(self):
        return QSize(120, 124)

    def paintEvent(self, _event):
        paint = QPainter(self)
        accent = self.palette().color(QPalette.ColorRole.Highlight)
        box = QRectF(1, 1, self.width() - 2, self.height() - 32)
        paint.fillRect(box, self.back)
        paint.fillRect(QRectF(1, 1, 13, box.height()), self.accent)
        for y, width, strength in ((0.3, 0.44, 1), (0.52, 0.6, 0.4), (0.7, 0.38, 0.4)):
            color = QColor(self.accent)
            color.setAlphaF(strength)
            paint.fillRect(QRectF(34, box.height() * y, box.width() * width, 6), color)
        paint.setPen(accent if self.isChecked() or self.hasFocus() else over(self, 0.4 if self.underMouse() else 0.2))
        for i in range(2 if self.isChecked() else 1):
            paint.drawRect(box.adjusted(i - 0.5, i - 0.5, -i - 0.5, -i - 0.5))
        paint.setPen(self.palette().color(QPalette.ColorRole.WindowText if self.isChecked() else QPalette.ColorRole.PlaceholderText))
        paint.drawText(QRectF(1, self.height() - 26, self.width(), 24), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.text())


class Appearance(Page):
    name, title, icon, again = "look", "Desktop", "draw-brush-symbolic", 0
    also = ("themes", "appearance")
    note = "Themes, dock, windows and terminal."
    words = "theme color colour dark light wallpaper background dock terminal font icons look"
    more = (("kcm_wallpaper", "Wallpaper"), ("kcm_colors", "Colors"), ("kcm_fonts", "Fonts"), ("kcm_icons", "Icons"),
            ("kcm_cursortheme", "Pointer"), ("kcm_style", "Look of the controls"), ("kcm_desktoptheme", "Look of the panels"),
            ("kcm_kwindecoration", "Window frames"), ("kcm_kwin_effects", "Animations and effects"), ("kcm_splashscreen", "Loading screen"),
            ("kcm_lookandfeel", "Global themes"), ("kcm_sddm", "Login screen"))

    def build(self):
        self.desktop = desktop()
        self.themes = self.desktop.themes()
        card = self.card("Theme")
        grid = QGridLayout()
        grid.setSpacing(12)
        group = QButtonGroup(self)
        self.tiles = {}
        for i, (name, theme) in enumerate(self.themes.items()):
            tile = Theme(name, theme["title"].removeprefix("Valcon "))
            tile.setToolTip(theme["description"])
            tile.clicked.connect(lambda _on, n=name: self.do(lambda: run(TOOL, "theme", n)))
            group.addButton(tile)
            grid.addWidget(tile, i // 3, i % 3)
            self.tiles[name] = tile
        self.theme_row = card.row("Colors, wallpaper, terminal and lock screen", "One click changes them together.", words="dark light mode theme")
        self.theme_row.lines.addSpacing(8)
        self.theme_row.lines.addLayout(grid)
        look = self.card("Desktop")
        self.moves = self.switch(look, "Animations", "Short movements when things open.", "motion effects reduce", lambda on: set_animations(0.75 if on else 0.0))
        self.snap = look.row("Snap windows side by side", "New windows fill the free space.", Switch(), words="tiling arrange")
        self.snap.control.chosen.connect(self.set_snap)
        self.hide_bar = self.switch(look, "Hide the bar", "It appears when the mouse reaches the edge.", "panel dock autohide", lambda on: run(TOOL, "bar-hiding", "autohide" if on else "none"))
        self.large = self.switch(look, "Large text", "Makes everything easier to read.", "font size bigger", lambda on: set_text_size(LARGE if on else 11))
        self.bar = look.row("Bar position", "Where the main bar sits.", Segments((("left", "Left"), ("right", "Right"), ("bottom", "Bottom"))), words="panel dock side")
        self.bar.control.chosen.connect(lambda side: self.do(lambda: run(TOOL, "bar", side)))
        self.fast = self.switch(look, "Performance mode", "Fewer effects and less work in the background, for slower computers.", "fast speed slow lag effects blur",
                                lambda on: run(TOOL, "performance", "on" if on else "off"))
        for title, note, page, words in (
                ("Windows and workspaces", "Arrange windows side by side, gaps, number of workspaces.", "windows", "tiling virtual desktops"),
                ("Dock", "Its place and when it hides.", "dock", "panel taskbar launcher"),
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
        return {"theme": self.desktop.current_theme(), "speed": animations(), "snap": read_bool("kwinrc", "Plugins", "krohnkiteEnabled"), "hide": asked("bar-hiding"), "bar": asked("bar"),
                "large": text_size() >= LARGE, "fast": asked("performance", "status") if hasattr(self.desktop, "set_performance") else None}

    def show_state(self, state):
        if state["theme"] in self.tiles:
            self.tiles[state["theme"]].setChecked(True)
        self.moves.control.show_value(state["speed"] > 0)
        self.speed.control.show_value(state["speed"], "Your own speed")
        self.large.control.show_value(state["large"])
        self.snap.control.show_value(state["snap"])
        self.snap.control.setEnabled(True)
        for row, words, on in ((self.hide_bar, state["hide"], "autohide"), (self.fast, state["fast"], "on")):
            row.set_available(words is not None)
            row.control.show_value(on in (words or []))
        side = next((word for word in state["bar"] or [] if word in ("left", "right", "bottom")), None)
        self.bar.set_available(side)
        self.bar.control.show_value(side)
