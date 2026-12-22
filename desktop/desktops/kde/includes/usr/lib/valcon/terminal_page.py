"""The Terminal page of Valcon Customize. valcon-terminal does the work; this only calls it."""
import importlib.machinery
import importlib.util
import os
import subprocess

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QIcon, QKeySequence, QPainter, QPainterPath,
                           QPixmap)
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFormLayout, QHBoxLayout, QKeySequenceEdit, QLabel, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QTabWidget, QToolButton, QVBoxLayout, QWidget)

TOOL = "/usr/bin/valcon-terminal"
_loader = importlib.machinery.SourceFileLoader("valcon_terminal", TOOL)
terminal = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_terminal", _loader))
_loader.exec_module(terminal)

LABELS = {"valcon": "Folder on a label", "short": "Folder on a label, short", "classic": "user@computer:folder$",
          "two-line": "On two lines", "minimal": "Only an arrow",
          "block": "Block", "bar": "Bar", "underline": "Underline", "auto": "When needed", "always": "Always",
          "never": "Never", "top": "Top", "bottom": "Bottom", "hidden": "Hidden", "left": "Left", "right": "Right"}


class Preview(QWidget):
    """A drawing of a terminal with the chosen settings, over the current wallpaper."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(130)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.setAccessibleName("Preview of the terminal")
        self.values, self.wallpaper, self.path = {}, QPixmap(), None
        self.logo = QIcon.fromTheme("valcon")

    def sizeHint(self):
        return QSize(500, 250)

    def show_values(self, values):
        self.values = values
        if not self.path:
            self.show_wallpaper(f"/usr/share/wallpapers/{terminal.desktop_theme()}/contents/screenshot.jpg")
        self.update()

    def show_wallpaper(self, path):
        if path != self.path:
            self.path = path
            self.wallpaper = QPixmap(str(path)).scaledToWidth(1100, Qt.TransformationMode.SmoothTransformation)
            self.update()

    def paintEvent(self, _event):
        v = self.values
        if not v:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(area, 10, 10)
        p.setClipPath(clip)
        ratio = area.width() / area.height()
        height = self.wallpaper.width() / ratio
        source = QRectF(0, max(0, (self.wallpaper.height() - height) * .45), self.wallpaper.width(), height)
        p.drawPixmap(area, self.wallpaper, source)

        window = area.adjusted(26, 18, -26, -18)
        shape = QPainterPath()
        shape.addRoundedRect(window, 9, 9)
        p.setClipPath(shape)
        if v["blur"] == "on":
            small = self.wallpaper.scaled(QSize(44, 25), Qt.AspectRatioMode.IgnoreAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation)
            scale = small.width() / self.wallpaper.width()
            p.drawPixmap(area, small, QRectF(source.x() * scale, source.y() * scale, source.width() * scale,
                                             source.height() * scale))
        background = QColor(v["background"])
        background.setAlphaF(int(v["opacity"]) / 100)
        p.fillRect(window, background)
        if v["tab-bar"] == "always":
            window = self.draw_tabs(p, window, v)
        self.draw_text(p, window, v)
        p.end()

    def draw_tabs(self, p, window, v):
        height = 26
        top = v["tab-position"] == "top"
        bar = QRectF(window.x(), window.y() if top else window.bottom() - height, window.width(), height)
        shade = QColor(v["text"])
        shade.setAlphaF(.08)
        p.fillRect(bar, shade)
        p.fillRect(QRectF(bar.x(), bar.y() if top else bar.bottom() - 2, 110, 2), QColor(v["accent"]))
        p.setFont(self.font())
        p.setPen(QColor(v["text"]))
        p.drawText(QRectF(bar.x(), bar.y(), 110, height), Qt.AlignmentFlag.AlignCenter, "~ : bash")
        return window.adjusted(0, height, 0, 0) if top else window.adjusted(0, 0, 0, -height)

    def draw_text(self, p, window, v):
        font = QFont(v["font"])
        font.setPointSizeF(int(v["font-size"]))
        font.setStyleHint(QFont.StyleHint.Monospace)
        bold = QFont(font)
        bold.setBold(True)
        metrics = QFontMetricsF(font)
        line = metrics.height() + int(v["line-spacing"])
        margin, label = int(v["margin"]), v["prompt"] in ("valcon", "short")
        text, accent = QColor(v["text"]), QColor(v["accent"])
        # What does not fit scrolls out at the top, as in a real terminal.
        lines = 3.5 * (v["greeting"] == "on") + 2 * (1 + (v["prompt"] == "two-line")) + (label or v["run-times"] == "on")
        left, y = window.x() + margin, window.y() + margin + metrics.ascent()
        y -= max(0, lines * line - (window.height() - 2 * margin))

        def draw(x, content, color, face=font):
            p.setFont(face)
            p.setPen(color)
            p.drawText(int(x), int(y), content)
            return x + QFontMetricsF(face).horizontalAdvance(content)

        if v["greeting"] == "on":
            size = int(line * 2)
            falcon = self.logo.pixmap(QSize(size, size), self.devicePixelRatioF())
            tint = QPainter(falcon)
            tint.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            tint.fillRect(falcon.rect(), accent)
            tint.end()
            p.drawPixmap(int(left), int(y - metrics.ascent()), falcon)
            x = left + size + 14
            p.fillRect(QRectF(x, y - metrics.ascent(), 1.5, line * 2 - 4), accent)
            draw(draw(x + 14, "Valcon", text, bold), " OS", text)
            y += line
            draw(x + 14, "Developed by CAZO NET", text)
            y += line * 1.5
        def prompt(x):
            """Draws the prompt and returns where the text after it starts."""
            nonlocal y
            if label:
                name = " ~/Reports " if v["prompt"] == "valcon" else " Reports "
                p.fillRect(QRectF(x, y - metrics.ascent(), QFontMetricsF(bold).horizontalAdvance(name), metrics.height()), accent)
                return draw(draw(x, name, QColor(v["background"]), bold), "▸ ", accent)
            if v["prompt"] == "minimal":
                return draw(x, "❯ ", accent)
            x = draw(x, "valcon@valcon", accent, bold)
            if v["prompt"] == "classic":
                return draw(draw(draw(x, ":", text), "~/Reports", text, bold), "$ ", text)
            draw(x, " ~/Reports", text, bold)
            y += line
            return draw(left, "❯ ", accent)

        draw(prompt(left), "nmap 192.0.2.10", text, bold if label else font)
        y += line
        if v["run-times"] == "on":
            faint = QColor(text)
            faint.setAlphaF(.55)
            draw(window.right() - margin - metrics.horizontalAdvance("2.4 s"), "2.4 s", faint)
        if label or v["run-times"] == "on":
            y += line
        x = prompt(left)
        width, top = metrics.averageCharWidth(), y - metrics.ascent()
        p.fillRect({"block": QRectF(x, top, width, metrics.height()), "bar": QRectF(x, top, 2, metrics.height()),
                    "underline": QRectF(x, y + 2, width, 2)}[v["cursor"]], text)


class ColorButton(QPushButton):
    picked = Signal(str)

    def __init__(self, title):
        super().__init__()
        self.title = title
        self.clicked.connect(self.choose)

    def set_color(self, color):
        self.color = color
        icon = QPixmap(22, 22)
        icon.fill(Qt.GlobalColor.transparent)
        p = QPainter(icon)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(color))
        p.setPen(QColor(128, 128, 128, 160))
        p.drawEllipse(2, 2, 18, 18)
        p.end()
        self.setIcon(QIcon(icon))
        self.setText(color)

    def choose(self):
        color = QColorDialog.getColor(QColor(self.color), self, self.title)
        if color.isValid():
            self.picked.emit(color.name().upper())


class TerminalPage(QWidget):
    """apply(*arguments) must run valcon-terminal with them."""

    def __init__(self, heading, apply):
        super().__init__()
        self.apply = apply
        self.setters, self.resets, self.editors = {}, {}, {}
        self.loading = False
        self.waiting = {}
        self.timer = QTimer(self, singleShot=True, interval=350)
        self.timer.timeout.connect(self.send)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 16, 24, 16)
        box.addLayout(heading)
        self.preview = Preview()
        box.addWidget(self.preview)
        self.pages = tabs = QTabWidget()
        for title, page in (("Look", self.look()), ("Prompt and cursor", self.prompt()),
                            ("Tabs and split views", self.tabs()), ("Shortcuts", self.shortcuts())):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QScrollArea.Shape.NoFrame)
            scroll.setWidget(page)
            tabs.addTab(scroll, title)
        box.addWidget(tabs, 1)
        row = QHBoxLayout()
        reset = QPushButton("Reset the terminal")
        reset.clicked.connect(self.reset)
        try_it = QPushButton(QIcon.fromTheme("utilities-terminal"), "Open a terminal")
        try_it.clicked.connect(lambda: subprocess.Popen(["konsole"], stderr=subprocess.DEVNULL, start_new_session=True))
        row.addWidget(reset)
        row.addStretch()
        row.addWidget(try_it)
        box.addLayout(row)
        self.load()

    # Building the controls

    def form(self, note=""):
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(12, 14, 12, 12)
        form.setVerticalSpacing(10)
        if note:
            label = QLabel(note)
            label.setWordWrap(True)
            form.addRow(label)
        return page, form

    def row(self, form, name, label, control, setter):
        """A labeled control with a button that appears when the user has changed the setting."""
        back = QToolButton()
        back.setIcon(QIcon.fromTheme("edit-undo"))
        back.setToolTip("Go back to the default")
        back.setAccessibleName(f"Reset: {label}")
        back.setAutoRaise(True)
        policy = back.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        back.setSizePolicy(policy)
        back.clicked.connect(lambda: self.change(name, "default"))
        holder = QHBoxLayout()
        holder.addWidget(control)
        holder.addWidget(back)
        holder.addStretch()
        form.addRow(label + ":" if label else "", holder)
        self.setters[name], self.resets[name] = setter, back

    def eventFilter(self, control, event):
        """The wheel scrolls the page. It would also change the control that is under the pointer by then."""
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(control, event)

    def choice(self, form, name, label, choices):
        def show(value):
            if combo.findData(value) < 0:   # set with the command, to something that is not in the list
                combo.addItem(value, value)
            combo.setCurrentIndex(combo.findData(value))

        combo = QComboBox()
        for value, text in choices:
            combo.addItem(text, value)
        combo.activated.connect(lambda i: self.change(name, combo.itemData(i)))
        combo.installEventFilter(self)
        combo.setMinimumWidth(230)
        self.row(form, name, label, combo, show)

    def words(self, form, name, label):
        self.choice(form, name, label, [(v, LABELS[v]) for v in terminal.SPEC[name][1]])

    def switch(self, form, name, text, works=True):
        box = QCheckBox(text)
        box.setEnabled(works)
        box.toggled.connect(lambda on: self.change(name, "on" if on else "off"))
        self.row(form, name, "", box, lambda v: box.setChecked(v == "on"))

    def number(self, form, name, label, unit, slider=False):
        low, high = terminal.SPEC[name][1]
        if slider:
            control = QWidget()
            line = QHBoxLayout(control)
            line.setContentsMargins(0, 0, 0, 0)
            bar, text = QSlider(Qt.Orientation.Horizontal), QLabel()
            bar.setRange(low, high)
            bar.setFixedWidth(220)
            bar.setAccessibleName(label)
            bar.installEventFilter(self)
            text.setMinimumWidth(48)
            line.addWidget(bar)
            line.addWidget(text)
            bar.valueChanged.connect(lambda n: (text.setText(f"{n}{unit}"), self.change(name, str(n))))
            self.row(form, name, label, control, lambda v: (bar.setValue(int(v)), text.setText(f"{v}{unit}")))
        else:
            spin = QSpinBox()
            spin.setRange(low, high)
            spin.setSuffix(unit)
            spin.setKeyboardTracking(False)
            spin.installEventFilter(self)
            spin.valueChanged.connect(lambda n: self.change(name, str(n)))
            self.row(form, name, label, spin, lambda v: spin.setValue(int(v)))

    def color(self, form, name, label):
        button = ColorButton(label)
        button.picked.connect(lambda c: self.change(name, c))
        self.row(form, name, label, button, button.set_color)

    def look(self):
        page, form = self.form("Open terminals change right away, except for the font: that needs a new window.")
        self.choice(form, "colors", "Colors", [(n, n.replace("Valcon", "Valcon ", 1) if n.startswith("Valcon") else n)
                                               for n in terminal.schemes()])
        self.color(form, "background", "Background")
        self.color(form, "text", "Text")
        self.color(form, "accent", "Prompt")
        families = [f for f in QFontDatabase.families() if QFontDatabase.isFixedPitch(f) and "Emoji" not in f
                    and "SignWriting" not in f and terminal.valid("font", f)]
        self.choice(form, "font", "Font", [(f, f) for f in families])
        self.number(form, "font-size", "Font size", " pt")
        self.number(form, "line-spacing", "Space between lines", " px")
        self.number(form, "margin", "Space around the text", " px")
        self.number(form, "opacity", "Solid background", " %", slider=True)
        # The login decides this, see valcon-graphics.sh. Without 3D graphics, KWin draws no blur.
        blur = os.environ.get("VALCON_GRAPHICS") != "software"
        self.switch(form, "blur", "Blur what is behind the window" + ("" if blur else " (needs 3D graphics)"), blur)
        return page

    def prompt(self):
        page, form = self.form("The prompt and the greeting change in terminals that you open from now on.")
        self.words(form, "prompt", "Prompt")
        self.switch(form, "run-times", "Show how long each command took")
        self.switch(form, "greeting", "Show the falcon and system details in a new terminal")
        self.words(form, "cursor", "Cursor")
        self.switch(form, "cursor-blink", "Blinking cursor")
        return page

    def tabs(self):
        page, form = self.form("The tab bar and split view titles change in windows that you open from now on.")
        self.words(form, "tab-bar", "Show the tab bar")
        self.words(form, "tab-position", "Tab bar position")
        self.words(form, "split-titles", "Titles above split views")
        self.words(form, "scroll-bar", "Scroll bar")
        self.choice(form, "history", "Lines to keep", [("1000", "1,000"), ("10000", "10,000"), ("100000", "100,000"),
                                                       ("unlimited", "Unlimited, stored on disk")])
        return page

    def shortcuts(self):
        page, form = self.form("Click a field and press the new keys. They work in windows that you open from now on.")
        for name, (_action, label, _keys) in terminal.KEYS.items():
            editor = QKeySequenceEdit()
            editor.setMaximumSequenceLength(1)
            editor.setClearButtonEnabled(True)
            editor.setFixedWidth(200)
            editor.editingFinished.connect(lambda n=name, e=editor: self.change_keys(n, e))
            self.editors[name] = editor
            self.row(form, f"key-{name}", label, editor,
                     lambda v, e=editor: e.setKeySequence(QKeySequence.fromString(v)))
        return page

    def show_shortcuts(self):
        self.pages.setCurrentIndex(3)

    # Showing and changing values

    def load(self):
        """Show the saved settings, for example after the desktop theme changed."""
        if self.waiting:
            return
        self.values, mine = terminal.effective(), terminal.changed()
        self.loading = True
        for name, value in (self.values | {f"key-{n}": k for n, k in terminal.keys().items()}).items():
            self.setters[name](value)
            self.resets[name].setVisible(name in mine)
        self.loading = False
        self.preview.show_values(self.values)

    def change(self, name, value):
        if self.loading:
            return
        if value != "default":
            self.values[name] = value
            if name == "colors":
                self.values.update({k: v for k, v in terminal.scheme_values(value).items()
                                    if k in ("background", "text", "accent")})
            self.preview.show_values(self.values)
        self.waiting.pop(name, None)
        self.waiting[name] = value
        self.timer.start()

    def change_keys(self, name, editor):
        keys = editor.keySequence().toString(QKeySequence.SequenceFormat.PortableText)
        if self.loading or keys == terminal.keys()[name]:
            return
        used = [terminal.KEYS[n][1] for n, k in terminal.keys().items() if keys and k == keys and n != name]
        used += [terminal.TAKEN[keys]] if keys in terminal.TAKEN else []
        if used:
            self.load()   # first, because the field reports its keys again when the message takes the focus
            QMessageBox.information(self, "Already used", f"{keys} is already used for: {used[0]}")
        else:
            self.change(f"key-{name}", keys)

    def send(self):
        waiting, self.waiting = self.waiting, {}
        for name, value in waiting.items():
            if name.startswith("key-"):
                self.apply("keys", name.removeprefix("key-"), value)
            else:
                self.apply(name, value)

    def reset(self):
        answer = QMessageBox.question(self, "Reset the terminal?",
                                      "This restores the default look, prompt, tabs and shortcuts of the terminal.")
        if answer == QMessageBox.StandardButton.Yes:
            self.apply("reset")
