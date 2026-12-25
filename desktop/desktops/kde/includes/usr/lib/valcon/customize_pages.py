"""The pages of Valcon Customize. Each shows what is set now, and what each choice would do."""
import dataclasses
import pathlib
import subprocess

from PySide6.QtCore import QPointF, QRectF, QSize, QStandardPaths, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QColorDialog, QFileDialog, QHBoxLayout, QLineEdit, QVBoxLayout

import miniature
import surface
from choices import Choices, Keys, Picture, Swatch
from customize import module
from page import DESKTOP, TERMINAL, Page
from surface import Button, Columns, Flow, Group, Hero, Row, Segments, Slider, Switch, Tag, Toggle, words
from terminal_page import Terminal

COLORS = (("Gold", "#E8C547"), ("Lime", "#9BCB3C"), ("Green", "#3DD68C"), ("Teal", "#2EC4B6"), ("Sky", "#35C2FF"), ("Blue", "#4C8DFF"),
          ("Violet", "#A78BFA"), ("Pink", "#FF6FB5"), ("Red", "#FF5A5F"))


class Stage(Hero):
    """The large card, with two small screens that show the desktop as it is set now: at rest, and at work."""

    def __init__(self, main):
        super().__init__("stage")
        self.main, self.desk, self.file, self.ready = main, None, None, []
        self.headline = words("", 2.45, 650, "loud")
        self.line = words("", 1.05, tone="soft")
        self.detail = words("", .9, tone="quiet")
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(10)
        self.buttons.addStretch(1)
        inside = QVBoxLayout(self)
        inside.setContentsMargins(36, 32, 36, 30)
        inside.setSpacing(4)
        inside.addWidget(Tag("Your desktop"))
        inside.addSpacing(6)
        for label in (self.headline, self.line, self.detail):
            inside.addWidget(label)
        inside.addStretch(1)
        inside.addSpacing(8)
        inside.addLayout(self.buttons)

    def add(self, button):
        self.buttons.insertWidget(self.buttons.count() - 1, button)
        return button

    def places(self):
        """Where the screens are: at the end of the card, one behind the other. A narrow card has room for one."""
        across = self.width()
        wide = 330 if across > 800 else round(across * .42)
        high = round(wide * 9 / 16)
        front = QRectF(across - wide - (150 if across > 800 else 30), self.height() - high - 24 if across > 800 else 26, wide, high)
        back = [front.translated(116, 24 - front.top())] if across > 800 else []
        return [*back, front]

    def resizeEvent(self, event):
        super().resizeEvent(event)
        front = self.places()[-1]
        for label in (self.headline, self.line, self.detail):
            label.setMaximumWidth(round(min(front.left(), self.width() - front.right() if front.left() < 100 else 9999)) - 56)

    def show_desk(self, desk, file):
        if (desk, file) != (self.desk, self.file):
            self.desk, self.file, self.ready = desk, file, []
            self.update()

    def draw_picture(self, paint, box, tones):
        paint.save()
        super().draw_picture(paint, box, tones)
        paint.restore()
        if not self.desk:
            return
        places, scale = self.places(), self.devicePixelRatioF()
        size = places[-1].size().toSize()
        if [each.deviceIndependentSize().toSize() for each in self.ready] != [size] * len(places) or self.ready[0].devicePixelRatio() != scale:
            self.ready = [miniature.draw(size, scale, dataclasses.replace(self.desk, windows=many, wide=1600), self.main.picture())
                          for many in (3, 0)[-len(places):]]
        for place, picture in zip(places, self.ready):
            frame = QPainterPath()
            frame.addRoundedRect(place.adjusted(-5, -5, 5, 5), 11, 11)
            paint.fillPath(frame, tones.window)
            paint.strokePath(frame, QPen(surface.mix(tones.edge, tones.accent, .55), 1))
            glass = QPainterPath()
            glass.addRoundedRect(place, 6, 6)
            paint.save()
            paint.setClipPath(glass, Qt.ClipOperation.IntersectClip)
            paint.drawPixmap(place.topLeft(), picture)
            paint.restore()


DOCKS = {"bottom": "Bar at the bottom", "left": "Bar at the left", "right": "Bar at the right"}


def told(state):
    """How the desktop is set up, in words."""
    many = state["workspaces"]
    return "   ·   ".join(filter(None, (
        DOCKS.get(state["dock"]), state["tiling"] and ("Windows snap" if state["tiling"] == "on" else "Windows float"),
        many and ("1\u00a0workspace" if many == 1 else f"{many}\u00a0workspaces"))))


class Themes(Page):
    name, title, icon, headless = "themes", "Themes", "palette", True

    def build(self):
        self.themes = self.desktop.themes()
        self.stage = Stage(self.main)
        self.stage.add(Button("Next theme", self.next, main=True))
        self.stage.add(Button("Change the wallpaper", lambda: self.main.open("wallpapers")))
        self.column.addWidget(self.stage)
        self.part("Themes", "One click changes the colors, the wallpaper, the terminal and the lock screen together. What you picked yourself stays.")
        self.choice = Choices(230, most=3)
        self.choice.fill([Picture(name, theme["title"].removeprefix("Valcon "), lambda size, scale, t=theme: miniature.theme(t, size, scale), theme["description"])
                          for name, theme in self.themes.items()])
        self.choice.chosen.connect(lambda name: self.main.set("theme", name))
        self.column.addWidget(self.choice)
        self.accents = Choices(42, gap=4)
        self.accents.chosen.connect(self.pick)
        row = Row("Accent color", "For buttons, for what is selected, and for the icon of the active window.", icon="color-filter")
        row.lines.addSpacing(8)
        line = QHBoxLayout()
        line.addWidget(self.accents, 1)
        line.addStretch()
        row.lines.addLayout(line)
        self.rows(row)
        self.own = None

    def next(self):
        names = list(self.themes)
        now = self.main.state["theme"]
        self.main.set("theme", names[(names.index(now) + 1) % len(names)] if now in names else names[0])

    def pick(self, color):
        if color == "other":
            now = self.main.state["accent"]
            chosen = QColorDialog.getColor(self.main.colors().accent if now in (None, "theme") else QColor(now), self, "Accent color")
            if not chosen.isValid():
                return self.show_state(self.main.state)     # the mark goes back
            color = chosen.name().upper()
        self.main.set("accent", color)

    def show_state(self, state):
        theme = self.themes.get(state["theme"])
        self.stage.headline.setText(theme["title"].removeprefix("Valcon ") if theme else "Your own look")
        self.stage.line.setText(theme["description"] if theme else "")
        self.stage.detail.setText(told(state))
        self.stage.show_desk(self.main.desk(), self.main.wallpaper())
        self.choice.show_value(state["theme"])
        own = theme and miniature.Colors.of_scheme(theme["scheme"]).accent.name()
        if own != self.own:
            self.own = own
            self.accents.fill([*([Swatch("theme", "The color of the theme", own)] if own else []), *(Swatch(color, name, color) for name, color in COLORS),
                               Swatch("other", "Another color…")])
            self.accents.setMaximumWidth(46 * len(self.accents.tiles) - 4)
        color = state["accent"]
        self.accents.show_value(color if color is None or any(color == each.value for each in self.accents.tiles) else "other")


class Backdrop(Hero):
    """A large card with the picture that is on the desktop. It fades away toward the words."""

    def __init__(self):
        super().__init__("")
        self.file, self.ready, self.labels = None, None, ()

    def show_file(self, file):
        if file != self.file:
            self.file, self.ready = file, None
            self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for label in self.labels:
            label.setMaximumWidth(max(230, round(self.width() * (.42 if self.width() > 780 else .5)) - 10))

    def draw_picture(self, paint, box, tones):
        size, scale = QSize(round(max(box.width() * .6, 420)), round(box.height())), self.devicePixelRatioF()
        if self.ready is None or self.ready.deviceIndependentSize().toSize() != size or self.ready.devicePixelRatio() != scale:
            self.ready = QPixmap(size * scale)
            self.ready.fill(Qt.GlobalColor.transparent)
            fade = QLinearGradient(0, 0, self.ready.width(), 0)
            fade.setColorAt(0, surface.faint(tones.window, 0))
            fade.setColorAt(.6, tones.window)
            faded = QPainter(self.ready)
            faded.drawPixmap(0, 0, miniature.cover(self.file, size * scale))
            faded.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            faded.fillRect(self.ready.rect(), fade)
            faded.end()
            self.ready.setDevicePixelRatio(scale)
        paint.setOpacity(1 if box.width() > 780 else .45 if tones.dark else .25)      # in a narrow window the words stand on the picture
        paint.drawPixmap(QPointF(box.width() - size.width(), 0), self.ready)


class Wallpapers(Page):
    name, title, icon, headless = "wallpapers", "Wallpapers", "photo", True

    def build(self):
        self.shown = {}
        self.card = Backdrop()
        self.headline = words("", 2.45, 650, "loud")
        self.line = words("", 1.05, tone="soft")
        self.card.labels = self.headline, self.line
        self.remove = Button("Remove it", self.ask_to_remove, icon="trash")
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.adder = Button("Add your own picture", self.add, icon="plus", main=True)
        buttons.addWidget(self.adder)
        buttons.addWidget(self.remove)
        # A display with a picture of its own keeps it, so there has to be a way to have the same one everywhere.
        self.everywhere = Button("Use on all displays", lambda: self.main.run(DESKTOP, "wallpaper-everywhere", self.main.state["wallpaper"] or "theme"))
        buttons.addWidget(self.everywhere)
        buttons.addStretch(1)
        inside = QVBoxLayout(self.card)
        inside.setContentsMargins(36, 32, 36, 30)
        inside.setSpacing(4)
        inside.addWidget(Tag("On your desktop"))
        inside.addSpacing(6)
        inside.addWidget(self.headline)
        inside.addWidget(self.line)
        inside.addStretch(1)
        inside.addLayout(buttons)
        self.column.addWidget(self.card)
        self.part("Wallpapers", "They show on the desktop and on the lock screen.")
        self.choice = Choices(200, most=4)
        self.choice.chosen.connect(lambda value: self.main.set("wallpaper", value))
        self.column.addWidget(self.choice)

    def show_state(self, state):
        desktop, own = self.desktop, {str(path): path.stem for path in self.desktop.own_pictures()}
        theme = desktop.themes().get(state["theme"], {}).get("wallpaper")
        found = {"theme": "From the theme"} | own | {
            name: folder.name.removeprefix("Valcon") for name, folder in desktop.wallpapers().items() if folder.name != theme}
        if (theme, found) != self.shown:
            self.shown = theme, found
            self.choice.fill([Picture(value, title, lambda size, scale, v=value: self.small(v, size, scale)) for value, title in found.items()])
        now = state["wallpaper"] or "theme"
        self.choice.show_value(now)
        self.card.show_file(self.main.wallpaper())
        self.headline.setText(theme.removeprefix("Valcon") if now == "theme" and theme else found.get(now, "Another picture"))
        self.line.setText("The picture of your theme. It changes with the theme." if now == "theme" else "It stays when you change the theme.")
        if now not in own and self.remove.hasFocus():
            self.adder.setFocus()
        self.remove.setVisible(now in own)
        if not state.get("own-displays") and self.everywhere.hasFocus():
            self.adder.setFocus()
        self.everywhere.setVisible(bool(state.get("own-displays")))

    def questions(self):
        return {"own-displays": self.desktop.own_displays}

    def small(self, value, size, scale):
        picture = miniature.cover(self.main.wallpaper(value), size * scale)
        picture.setDevicePixelRatio(scale)
        return picture

    def add(self):
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        types = " ".join("*" + ending for ending in {*self.desktop.PICTURE_TYPES.values(), ".jpeg", ".tif"})
        path, _ = QFileDialog.getOpenFileName(self, "Add your own picture", folder, f"Pictures ({types})")
        if path:
            self.main.run(DESKTOP, "wallpaper", path)

    def ask_to_remove(self):
        path = pathlib.Path(self.main.state["wallpaper"])
        if self.sure("Remove this picture?", f"“{path.stem}” goes to the trash, and the desktop shows the theme's own picture again. "
                                             "The file that you added it from stays where it is.", "Remove"):
            self.main.run(DESKTOP, "wallpaper-remove", str(path))


class Live(Page):
    """A page whose pictures show the desktop as it is set now, each with one thing changed."""

    def pictures(self, name, least, most, choices):
        """choices: (value, title, note, what is different in the drawing)."""
        made = Choices(least, most)
        made.fill([Picture(value, title, lambda size, scale, o=other: miniature.draw(size, scale, self.main.desk(**o), self.main.picture()), note)
                   for value, title, note, other in choices])
        made.chosen.connect(lambda value: self.main.set(name, value))
        self.column.addWidget(made)
        self.live = [*getattr(self, "live", ()), (name, made)]
        return made

    drawn = None

    def show_state(self, state):
        now = self.main.desk(), self.main.wallpaper()
        for name, choices in self.live:
            choices.show_value(state[name])
            if now != self.drawn:
                choices.renew()
        self.drawn = now


class Windows(Live):
    name, title, icon = "windows", "Windows", "layout-board"

    def build(self):
        self.part("New windows")
        self.pictures("tiling", 230, 2, (
            ("on", "Snap side by side", "New windows share the screen", dict(snapped=True, wide=1600)),
            ("off", "Float", "Each has its own place and size", dict(snapped=False, wide=1600))))
        self.gaps = Slider(0, 48, " px", 2)
        self.gaps.chosen.connect(lambda pixels: self.main.set("gaps", pixels))
        self.many = Segments([(n, str(n)) for n in range(1, 11)], 17)
        self.many.chosen.connect(lambda n: self.main.set("workspaces", n))
        self.space = Row("Space between snapped windows", "", self.gaps, "spacing-horizontal")
        self.rows(self.space, Row("Workspaces", "Each holds windows of its own.", self.many, "layout-grid"))

    def show_state(self, state):
        super().show_state(state)
        self.space.setEnabled(state["tiling"] == "on")
        if not self.gaps.busy():
            self.gaps.show_value(state["gaps"] or 0)
        self.many.show_value(state["workspaces"])


class Bars(Live):
    name, title, icon = "bar", "Bar", "layout-sidebar"

    def build(self):
        self.part("Where it is")
        self.pictures("dock", 180, 3, [(side, side.capitalize(), None, dict(dock=side, dock_hides=False, wide=1280)) for side in DOCKS])
        self.part("When it shows")
        self.pictures("dock-hiding", 180, 3, (
            ("none", "Always", "Windows leave room for it", dict(dock_hides=False, wide=1280)),
            ("dodgewindows", "Makes room", "For windows, then at the edge", dict(windows=1, dock_hides=False, wide=1280)),
            ("autohide", "Only at the edge", "When the pointer touches it", dict(dock_hides=True, pointer=True, wide=1280))))
        self.rows(Row("What is in it", "Right-click a bar and choose Show Panel Configuration to add, remove or move its parts.", icon="apps"))


class Shortcuts(Page):
    name, title, icon = "shortcuts", "Shortcuts", "keyboard"

    def build(self):
        self.column.addSpacing(-10)
        self.column.addWidget(words("Meta is the Windows key. With Meta you control the desktop, with Ctrl+Shift the terminal.", .95, tone="quiet"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find a shortcut")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(QIcon.fromTheme("edit-find"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setMinimumHeight(40)
        self.search.setAccessibleName("Find a shortcut")
        self.search.textChanged.connect(self.find)
        self.nothing = words("No shortcut has these words.", tone="quiet")
        self.cards = Columns()
        self.shown = None
        line = QHBoxLayout()
        line.setSpacing(10)
        line.addWidget(Button("Change desktop shortcuts", lambda: subprocess.Popen(["systemsettings", "kcm_keys"], stderr=subprocess.DEVNULL), "keyboard"))
        line.addWidget(Button("Change terminal shortcuts", self.terminal, "terminal-2"))
        line.addStretch(1)
        for part in (self.search, self.nothing, self.cards):
            self.column.addWidget(part)
        self.column.addLayout(line)

    def questions(self):
        return {"shortcuts": self.read}

    def read(self):
        tool = module(TERMINAL)
        return self.desktop.grouped_shortcuts() + [("Terminal", tool.KEYS[name][1], keys or "Not set") for name, keys in tool.keys().items()]

    def show_state(self, state):
        if state.get("shortcuts") in (None, self.shown):
            return
        self.shown = state["shortcuts"]
        for card in self.cards.cards:
            card.hide()
            card.deleteLater()
        self.cards.cards = []
        for group in dict.fromkeys(group for group, _text, _keys in self.shown):
            rows = []
            for _group, text, keys in (row for row in self.shown if row[0] == group):
                row = Row(text, "", words("Not set", .92, tone="quiet", wrap=False) if keys == "Not set" else Keys(keys))
                row.line.setContentsMargins(18, 8, 14, 8)
                row.finds = f"{text} {keys}".lower()
                rows.append(row)
            card = Group(group, *rows)
            card.rows = rows
            self.cards.add(card)
        self.find(self.search.text())

    def find(self, text):
        """Show only the rows with all of these words, in the text or in the keys."""
        wanted = text.lower().split()
        for card in self.cards.cards:
            there = [row for row in card.rows if all(word in row.finds for word in wanted)]
            for row in card.rows:
                row.first = there[:1] == [row]
                row.setVisible(row in there)
            card.setVisible(bool(there))
        self.nothing.setVisible(bool(self.shown) and all(card.isHidden() for card in self.cards.cards))
        self.cards.arrange()

    def terminal(self):
        self.main.open("terminal")
        self.main.open_page().show_shortcuts()

    def showEvent(self, event):
        super().showEvent(event)
        self.search.setFocus()      # Meta+/ opens this page, and the next letters are a search


class Startup(Page):
    name, title, icon = "startup", "Startup", "rocket"

    def build(self):
        self.part("While the desktop opens")
        self.splash = Choices(230, 2)
        self.splash.fill([Picture("on", "The falcon", self.falcon, "It draws itself in thin lines"),
                          Picture("off", "Only the desktop", self.empty, "It appears part by part")])
        self.splash.chosen.connect(lambda value: self.main.set("splash", value))
        self.column.addWidget(self.splash)
        self.sound = Switch()
        self.sound.chosen.connect(lambda on: self.main.set("sound", "on" if on else "off"))
        row = Row("Play a sound when the desktop opens", "", self.sound, "volume")
        row.line.insertWidget(row.line.count() - 1, Button("Hear it", lambda: subprocess.Popen(
            ["pw-play", "/usr/share/sounds/valcon/stereo/desktop-login.oga"], stderr=subprocess.DEVNULL), icon="player-play"))
        self.rows(row, Row("The boot screen and the login screen", "They follow the theme that you choose.", icon="power"))
        self.drawn = None

    def falcon(self, size, scale):
        theme = self.desktop.themes().get(self.main.state["theme"], self.desktop.themes()[self.desktop.DEFAULT])
        picture = miniature.cover(theme["preview"].replace("preview.png", "splash.png"), size * scale)
        picture.setDevicePixelRatio(scale)
        return picture

    def empty(self, size, scale):
        return miniature.draw(size, scale, self.main.desk(windows=0, wide=1600), self.main.picture())

    def show_state(self, state):
        self.splash.show_value(state["splash"])
        self.sound.show_value(state["sound"] == "on")
        now = self.main.desk(), self.main.wallpaper(), state["theme"]
        if now != self.drawn:
            self.drawn = now
            self.splash.renew()


class Performance(Page):
    name, title, icon = "performance", "Performance", "brand-speedtest"

    def questions(self):
        return {"light-model": self.desktop.light_model}

    def build(self):
        self.switch = Switch()
        self.switch.chosen.connect(lambda on: self.main.set("performance", "on" if on else "off"))
        self.rows(Row("Performance mode", "For slower computers. It changes only your own settings, and brings them back when you turn it off.",
                      self.switch, "brand-speedtest"))
        self.part("What it does")
        self.model = Row("The smaller AI model", "It answers faster, but makes more mistakes.", icon="sparkles")
        self.get = Button("Download 1.3 GB", self.download, icon="download")
        self.model.line.addWidget(self.get)
        self.model.hide()
        self.rows(Row("No animations", "Windows and menus open at once.", icon="player-play"),
                  Row("No blur", "Behind panels and menus.", icon="blur"),
                  Row("No list of your files in the background", "If you had turned that on.", icon="file-search"), self.model)
        self.column.addWidget(words("During games and heavy scans, background work such as new backups always waits, whether this is on or off. "
                                    "It carries on afterwards.", .92, tone="quiet"))

    def download(self):
        """In a terminal, which shows the progress. Performance mode picks the model up once it is there."""
        get = ("valcon-ai model get light && { valcon-desktop performance status | grep -q off || valcon-desktop performance on; };"
               " read -p 'Press Enter to close. ' _")
        subprocess.Popen(["konsole", "-e", "bash", "-c", get], stderr=subprocess.DEVNULL)

    def show_state(self, state):
        self.switch.show_value(state["performance"] == "on")
        there = state.get("light-model")
        self.model.setVisible(there is not None)
        self.get.setVisible(there is False)
        self.model.set_note("It answers faster, but makes more mistakes." + (" It is not on this computer yet." if there is False else ""))


class More(Page):
    name, title, icon = "more", "More", "settings"
    DOORS = (("palette", "Colors", "Color schemes and tints", "kcm_colors"), ("photo", "Wallpaper", "Slide shows and plain colors", "kcm_wallpaper"),
             ("typography", "Fonts", "For each part of the desktop", "kcm_fonts"), ("apps", "Icons", "Sets of icons, and their size", "kcm_icons"),
             ("pointer", "Pointer", "Its look and its size", "kcm_cursortheme"), ("app-window", "Title bars", "Their look and their buttons", "kcm_kwindecoration"),
             ("wand", "Effects", "Animations of windows", "kcm_kwin_effects"), ("lock", "Lock screen", "When it locks, and what it shows", "kcm_screenlocker"),
             ("device-desktop", "Displays", "Their size and their order", "kcm_kscreen"))

    def build(self):
        self.part("For finer control", "Each opens a page of the system settings.")
        doors = Flow(230, most=3)
        for icon, title, note, module in self.DOORS:
            door = Toggle(icon, title)
            door.setCheckable(False)
            door.set_note(note)
            door.clicked.connect(lambda _on, m=module: subprocess.Popen(["systemsettings", m], stderr=subprocess.DEVNULL))
            doors.add(door)
        self.column.addWidget(doors)
        self.rows(Row("Back to Valcon's own look", "Your files, your pictures and the shortcuts of the desktop stay as they are.",
                      Button("Reset", self.reset), "arrow-back-up"))

    def reset(self):
        if self.sure("Reset the desktop?", "This restores the default theme, wallpaper, colors, terminal, windows, workspaces and bar, "
                                           "and turns Performance mode off. Your files, pictures and desktop shortcuts are not changed.", "Reset"):
            self.main.run(DESKTOP, "reset")


PAGES = [Themes, Wallpapers, Windows, Bars, Terminal, Shortcuts, Startup, Performance, More]
