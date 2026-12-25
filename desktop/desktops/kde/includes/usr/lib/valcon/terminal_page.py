"""The Terminal page of Valcon Customize."""
import os
import subprocess

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QHBoxLayout, QKeySequenceEdit, QLineEdit, QMessageBox, QStackedWidget, QVBoxLayout, QWidget)

import terminal_drawing
from choices import Choices, Keys, Picture
from customize import module
from page import TERMINAL, Page
from surface import Button, Columns, Group, Hero, IconButton, Row, Scroll, Segments, Slider, Switch, Tag, Tones, outline, sheet, words

PROMPTS = {"valcon": "Folder and an arrow", "short": "Only the last folder", "label": "Folder on a label", "classic": "user@computer:folder$", "two-line": "On two lines", "minimal": "Only an arrow"}
CURSORS = {"block": "Block", "bar": "Bar", "underline": "Underline"}
WORDS = {"auto": "When needed", "always": "Always", "never": "Never", "top": "Top", "bottom": "Bottom", "hidden": "Hidden", "left": "Left", "right": "Right"}
FONTS = "JetBrains Mono", "Fira Code", "Cascadia Code", "Hack", "Noto Mono", "Nimbus Mono PS"
NEW = "In terminals that you open from now on."


class Preview(Hero):
    """The large card, with a terminal in which every setting is as it is now."""

    def __init__(self, main, open_one):
        super().__init__("stage", 96)
        self.main = main
        self.shown = self.window = None
        self.headline = words("", 2.2, 650, "loud")
        self.line = words("", 1.05, tone="soft")
        self.detail = words("", .9, tone="quiet")
        self.told = QWidget(self)
        inside = QVBoxLayout(self.told)
        inside.setContentsMargins(36, 26, 0, 26)
        inside.setSpacing(4)
        inside.addWidget(Tag("Your terminal"))
        inside.addSpacing(4)
        for label in (self.headline, self.line, self.detail):
            inside.addWidget(label)
        inside.addStretch(1)
        inside.addWidget(Button("Open a terminal", open_one, main=True))

    def large(self):
        """Is there room for the words beside the terminal?"""
        return self.width() >= 700 and self.height() >= 230

    def show_values(self, *what):
        """The settings, the colors that programs write with, and the colors of the desktop."""
        if what != self.shown:
            self.shown, self.window = what, None
            self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.told.setVisible(self.large())
        self.told.setGeometry(0, 0, 330, self.height())

    def draw_picture(self, paint, box, tones):
        paint.save()
        super().draw_picture(paint, box, tones)
        paint.restore()
        if not self.shown:
            return
        values = self.shown[0]
        place = box.adjusted(350 if self.large() else 18, 22 if self.large() else 12, -24 if self.large() else -18, -22 if self.large() else -12)
        size, scale = place.size().toSize(), self.devicePixelRatioF()
        if not self.window or self.window.deviceIndependentSize().toSize() != size or self.window.devicePixelRatio() != scale:
            self.window = terminal_drawing.window(size, scale, *self.shown)
        if values["opacity"] != "100":      # the wallpaper shows through
            behind = self.main.picture()
            if values["blur"] == "on":
                behind = behind.scaled(48, 27, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            high = behind.width() * place.height() / place.width()
            paint.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            paint.drawPixmap(place, behind, QRectF(0, max(0, behind.height() - high) / 2, behind.width(), high))
        paint.drawPixmap(place.topLeft(), self.window)


class ColorButton(Button):
    """A color and its number. It opens the dialog for colors."""
    chosen = Signal(str)

    def __init__(self, title):
        super().__init__("#000000", self.ask, icon="color")
        self.title, self.color = title, None

    def show_value(self, color):
        self.color = color
        self.setText(color)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.color:
            paint = QPainter(self)
            paint.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = outline(QRectF(14.5, self.height() / 2 - 9.5, 19, 19), 5, 6)
            paint.fillPath(path, QColor(self.color))
            paint.setPen(Tones(self).over(.4))
            paint.drawPath(path)

    def ask(self):
        color = QColorDialog.getColor(QColor(self.color), self, self.title)
        if color.isValid():
            self.chosen.emit(color.name().upper())


class Fonts(QComboBox):
    """All fonts for terminals, each with its weights."""
    chosen = Signal(str)

    def __init__(self, families):
        super().__init__()
        self.addItems(families)
        self.setMinimumWidth(220)
        self.activated.connect(lambda number: self.chosen.emit(self.itemText(number)))

    def show_value(self, family):
        if self.findText(family) < 0:       # set with the command, to one that is not installed
            self.addItem(family)
        self.setCurrentIndex(self.findText(family))

    def wheelEvent(self, event):
        event.ignore()      # the wheel scrolls the page


class KeyField(QStackedWidget):
    """The keys of an action. After a click, the next ones that are pressed take their place."""
    chosen = Signal(str)

    def __init__(self, title):
        super().__init__()
        self.keys = None
        self.button = KeyButton(title)
        self.button.clicked.connect(self.listen)
        self.setFocusProxy(self.button)
        self.field = QKeySequenceEdit()
        self.field.setMaximumSequenceLength(1)
        self.field.setAccessibleName(f"New keys: {title}")
        line = self.field.findChild(QLineEdit)
        none = line.addAction(QIcon.fromTheme("edit-delete-symbolic"), QLineEdit.ActionPosition.TrailingPosition)
        none.setToolTip("No keys")
        none.triggered.connect(lambda: self.take(""))
        self.field.editingFinished.connect(self.heard)
        self.field.installEventFilter(self)
        self.addWidget(self.button)
        self.addWidget(self.field)
        self.fit()

    def fit(self):
        """As wide as the keys, so that the name of the action has the rest of the row, and wider while it waits for new ones."""
        shown = self.button.shown
        self.setFixedSize(236 if self.currentWidget() is self.field else max(96, shown.width() + 20 if shown else 0), 38)

    def show_value(self, keys):
        self.keys = keys
        self.button.show_keys(keys)
        self.fit()

    def listen(self):
        self.field.clear()
        self.setCurrentWidget(self.field)
        self.fit()
        self.field.setFocus()

    def heard(self):
        self.take(self.field.keySequence().toString(QKeySequence.SequenceFormat.PortableText) or None)

    def take(self, keys):
        if self.currentWidget() is self.field:
            had = self.field.hasFocus()
            self.setCurrentWidget(self.button)
            self.fit()
            if had:
                self.button.setFocus()
            if keys not in (None, self.keys):
                self.chosen.emit(keys)

    def eventFilter(self, field, event):
        """Escape and a click somewhere else leave the keys as they are."""
        if event.type() == QEvent.Type.FocusOut and event.reason() != Qt.FocusReason.PopupFocusReason or (
                event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape):
            self.take(None)
            return event.type() == QEvent.Type.KeyPress
        return super().eventFilter(field, event)


class KeyButton(Button):
    """A button that shows keys instead of words."""

    def __init__(self, title):
        super().__init__("None")
        self.setAccessibleName(title)
        self.setToolTip("Change the keys")
        self.shown = None

    def show_keys(self, keys):
        self.setAccessibleDescription(keys or "No keys")
        if self.shown:
            self.shown.deleteLater()
        self.shown = Keys(keys) if keys else None
        if self.shown:
            self.shown.setParent(self)
            self.shown.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            self.shown.show()
            self.place()
        self.update()

    def place(self):
        self.shown.move(self.width() - self.shown.width() - 10, (self.height() - self.shown.height()) // 2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.shown:
            self.place()

    def paintEvent(self, _event):
        paint, tones = QPainter(self), Tones(self)
        if self.underMouse() or self.reached():
            sheet(paint, QRectF(self.rect()), tones, 9, 11, .03, focus=self.reached())
        if not self.shown:
            paint.setPen(tones.quiet)
            paint.drawText(self.rect().adjusted(0, 0, -14, 0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "No keys")


class Terminal(Page):
    name, title, icon, headless = "terminal", "Terminal", "terminal-2", True

    def build(self):
        self.tool = module(TERMINAL)
        self.controls, self.backs, self.pictures = {}, {}, []
        self.now = self.read()      # quick, and the pictures need it from the start
        self.shades = {name: self.shades_of(file) for name, file in self.tool.schemes().items()}
        self.preview = Preview(self.main, self.open_one)
        self.tabs = Segments(enumerate(("Look", "Prompt and cursor", "Tabs and split views", "Shortcuts")), 28)
        self.tabs.setAccessibleName("Settings of the terminal")
        self.tabs.chosen.connect(self.show_tab)
        self.small = IconButton("terminal-2", "Open a terminal", self.open_one)
        line = QHBoxLayout()
        line.addWidget(self.tabs)
        line.addStretch(1)
        line.addWidget(self.small)
        self.top = QVBoxLayout()
        self.top.setSpacing(14)
        self.top.addWidget(self.preview)
        self.top.addLayout(line)
        self.sheets, self.made, self.edge = QStackedWidget(), {}, 32
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(0)
        self.column.addLayout(self.top)
        self.column.addWidget(self.sheets, 1)
        self.show_tab(0)

    def shades_of(self, file):
        return [self.tool.color(self.tool.ini(file), f"Color{n}") for n in range(1, 7)]

    # The large card stays in sight, and only the settings below it scroll.

    def hold(self):
        return self

    def set_edge(self, edge):
        self.edge = edge
        self.top.setContentsMargins(edge, 24 if self.height() > 420 else 14, edge, 10)
        for area in self.made.values():
            area.widget().layout().setContentsMargins(edge, 8, edge, 30)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.preview.setFixedHeight(max(96, min(264, round(self.height() * .36))))
        self.set_edge(self.edge)
        self.small.setVisible(not self.preview.large())

    def show_tab(self, number):
        if number not in self.made:
            sheet = QWidget()
            column = QVBoxLayout(sheet)
            column.setSpacing(18)
            (self.look, self.prompt, self.split, self.shortcuts)[number](column)
            self.rows(Row("Back to Valcon's own terminal", "Its look, its prompt, its tabs and its shortcuts.", Button("Reset", self.reset), "arrow-back-up"), column=column)
            column.addStretch(1)
            self.made[number] = Scroll(sheet)
            self.sheets.addWidget(self.made[number])
            self.set_edge(self.edge)
        self.sheets.setCurrentWidget(self.made[number])
        self.tabs.show_value(number)
        self.show_state(self.main.state)

    def show_shortcuts(self):
        self.show_tab(3)

    def open_one(self):
        subprocess.Popen(["konsole"], stderr=subprocess.DEVNULL, start_new_session=True)

    # The settings

    def add(self, name, title, control):
        """Connect a control with its setting. Returns the button that takes the user's change back."""
        control.chosen.connect(lambda value: self.change(name, ("on" if value else "off") if isinstance(control, Switch) else str(value)))
        # The button hides itself, so the keyboard goes to the control first.
        back = IconButton("arrow-back-up", "Go back to the default", lambda: (control.setFocus(), self.change(name, "default")))
        back.setAccessibleName(f"Reset: {title}")
        back.hide()
        self.controls[name], self.backs[name] = control, back
        return back

    def row(self, name, title, control, icon=None, note=""):
        row = Row(title, note, control, icon)
        row.line.insertWidget(row.line.count() - 1, self.add(name, title, control))
        return row

    def words(self, name, title, icon):
        return self.row(name, title, Segments([(value, WORDS[value]) for value in self.tool.SPEC[name][1]], 26), icon)

    def number(self, name, title, unit, icon, step=1):
        return self.row(name, title, Slider(*self.tool.SPEC[name][1], unit, step), icon)

    def choose(self, column, name, title, note, least, most, choices, draw, needs, shape):
        """Pictures to choose from. needs names the other settings that they show."""
        made = Choices(least, most)
        made.fill([Picture(value, says, lambda size, scale, v=value: draw(size, scale, v), shape=shape) for value, says in choices])
        back = self.add(name, title, made)
        back.setFixedSize(28, 28)
        room = back.sizePolicy()
        room.setRetainSizeWhenHidden(True)
        back.setSizePolicy(room)
        self.part(title, note, column, back)
        column.addWidget(made)
        self.pictures.append([made, needs, None])

    def with_(self, **other):
        """What is set now, with something else instead."""
        return self.now[0] | other

    def look(self, column):
        def scheme(size, scale, name):
            return terminal_drawing.colors(size, scale, self.with_(**self.tool.scheme_values(name)), self.shades[name])

        self.choose(column, "colors", "Colors", "Open terminals change right away.", 190, 3,
                    [(name, name.removeprefix("Valcon")) for name in self.shades], scheme, ("font", "prompt"), .5)
        self.rows(self.row("background", "Background", ColorButton("Background"), "square"), self.row("text", "Text", ColorButton("Text"), "typography"),
                  self.row("accent", "Prompt", ColorButton("Prompt"), "chevron-right"), column=column)
        families = [name for name in QFontDatabase.families() if QFontDatabase.isFixedPitch(name) and self.tool.valid("font", name)
                    and not any(word in name for word in ("Emoji", "SignWriting", "Valcon Symbols"))]
        self.choose(column, "font", "Font", NEW, 150, 3, [(name, name) for name in FONTS if name in families],
                    lambda size, scale, name: terminal_drawing.font(size, scale, self.with_(font=name)), ("background", "text", "accent"), .34)
        others = Fonts(families)
        others.chosen.connect(lambda name: self.change("font", name))
        self.others = others
        self.rows(Row("All fonts and weights", "", others, "list-details"), self.number("font-size", "Size of the text", " pt", "text-size"),
                  self.number("line-spacing", "Space between lines", " px", "line-height"),
                  self.number("margin", "Space around the text", " px", "box-padding", 2), column=column)
        self.part("Behind the text", "Open terminals change right away.", column)
        # The login decides this, see valcon-graphics.sh. Without 3D graphics, KWin draws no blur.
        works = os.environ.get("VALCON_GRAPHICS") != "software"
        blur = self.row("blur", "Blur what is behind the window", Switch(), "blur", "" if works else "This needs 3D graphics.")
        blur.setEnabled(works)
        self.rows(self.number("opacity", "How solid the background is", " %", "droplet-half-2", 5), blur, column=column)

    def prompt(self, column):
        self.choose(column, "prompt", "Prompt", NEW, 190, 3, PROMPTS.items(),
                    lambda size, scale, style: terminal_drawing.prompt(size, scale, self.with_(prompt=style)),
                    ("font", "background", "text", "accent", "cursor"), .36)
        self.rows(self.row("greeting", "The falcon and what this computer is", Switch(), "valcon", "In each new terminal."),
                  self.row("run-times", "How long each command took", Switch(), "clock", "At the right, below what it wrote."), column=column)
        self.choose(column, "cursor", "Cursor", "Open terminals change right away.", 150, 3, CURSORS.items(),
                    lambda size, scale, shape: terminal_drawing.cursor(size, scale, self.with_(cursor=shape)),
                    ("font", "background", "text", "accent"), .3)
        self.rows(self.row("cursor-blink", "Blinking cursor", Switch(), "cursor-text"), column=column)

    def split(self, column):
        self.part("Tabs and split views", "In windows that you open from now on.", column)
        self.rows(self.words("tab-bar", "Show the tabs", "browser"), self.words("tab-position", "Where the tabs are", "arrows-vertical"),
                  self.words("split-titles", "Titles above split views", "columns-2"), column=column)
        self.part("What was written before", "", column)
        self.rows(self.words("scroll-bar", "Scroll bar", "arrow-autofit-height"),
                  self.row("history", "Lines to keep", Segments((("1000", "1,000"), ("10000", "10,000"), ("100000", "100,000"), ("unlimited", "Unlimited")), 26),
                           "history", "Unlimited keeps them on the disk while the terminal is open."), column=column)

    def shortcuts(self, column):
        self.part("Shortcuts", "Click the keys, then press the new ones. They work in windows that you open from now on.", column)
        cards, names = Columns(), list(self.tool.KEYS)
        for title, first, last in (("Tabs", "new-tab", "previous-tab"), ("Split views", "split", "maximize"), ("Text", "copy", "clear")):
            rows = []
            for name in names[names.index(first):names.index(last) + 1]:
                says = self.tool.KEYS[name][1]
                rows.append(self.row(f"key-{name}", says, KeyField(says)))
                rows[-1].line.setContentsMargins(18, 7, 8, 7)
            cards.add(Group(title, *rows))
        column.addWidget(cards)

    # What is set, and changes

    def questions(self):
        return {"terminal": self.read}

    def read(self):
        return self.tool.effective(), self.tool.changed(), self.tool.keys()

    def show_state(self, state):
        self.now = state.get("terminal") or self.now
        values, changed, keys = self.now
        for name, control in self.controls.items():
            value = keys[name.removeprefix("key-")] if name.startswith("key-") else values[name]
            if isinstance(control, Switch):
                control.show_value(value == "on")
            elif not isinstance(control, Slider):
                control.show_value(value)
            elif not control.busy():
                control.show_value(round(float(value)))     # a theme may use 11.25
            self.backs[name].setVisible(name in changed)
        self.others.show_value(values["font"])
        for each in self.pictures:
            choices, needs, drawn = each
            now = [values[name] for name in needs]
            if now != drawn:
                each[2] = now
                choices.renew()
        scheme = values["colors"]
        if scheme not in self.shades:       # it came while this window was open
            self.shades[scheme] = self.shades_of(self.tool.schemes().get(scheme, ""))
        self.preview.show_values(values, self.shades[scheme], self.main.colors())
        self.preview.headline.setText(scheme.removeprefix("Valcon"))
        self.preview.line.setText(f"{values['font']}, {round(float(values['font-size']))} pt")
        many = len(changed)
        self.preview.detail.setText("It follows the theme of the desktop." if not many else
                                    f"{many} {'setting is' if many == 1 else 'settings are'} your own. The rest follows the theme.")

    def change(self, name, value):
        values, changed, keys = self.now
        if name.startswith("key-"):
            action = name.removeprefix("key-")
            shown = self.tool.KEYS[action][2] if value == "default" else value
            if wrong := self.tool.problem(action, self.tool.normal(shown), keys):
                QMessageBox.information(self, "Choose other keys", wrong)
                return
            keys = keys | {action: shown}
            changed = changed - {name} if shown == self.tool.KEYS[action][2] else changed | {name}
            job = "keys", action, value
        else:
            mine = {known: values[known] for known in changed if known in values}
            if name == "colors":        # single colors belong to the color theme they were chosen for
                mine = {known: mine[known] for known in mine if known not in ("background", "text", "accent")}
            if value == "default":
                mine.pop(name, None)
            else:
                mine[name] = value
            values, changed = self.tool.effective(mine), {*mine, *(known for known in changed if known.startswith("key-"))}
            job = name, value
        self.main.state["terminal"] = values, changed, keys
        self.main.change(TERMINAL, *job)
        self.show_state(self.main.state)

    def reset(self):
        if self.sure("Reset the terminal?", "This restores the default look, prompt, tabs and shortcuts of the terminal.", "Reset"):
            self.main.run(TERMINAL, "reset")
