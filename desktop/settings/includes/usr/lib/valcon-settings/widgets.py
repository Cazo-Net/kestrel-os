"""The parts every page is made of: cards, rows with one control each, switches and sliders."""
from PySide6.QtCore import QObject, QPropertyAnimation, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Property, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractButton, QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy, QSlider,
    QStyle, QVBoxLayout, QWidget)

import system


def over(widget, part):
    """The text color at a low opacity, for cards, lines and hover. Works on dark and light."""
    color = QColor(widget.palette().color(QPalette.ColorRole.WindowText))
    color.setAlphaF(part)
    return color


def scaled(label, factor, weight=None):
    font = QApplication.font()
    font.setPointSizeF(font.pointSizeF() * factor)
    if weight:
        font.setWeight(QFont.Weight(weight))
    label.setFont(font)
    return label


def text(words="", quiet=False):
    """A label. Names of networks, devices and files come from outside, so nothing is read as HTML."""
    label = QLabel(words)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    if quiet:
        label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
    return label


# Work in the background, so that a slow answer never freezes the window

class _Relay(QObject):
    done = Signal(object, object)


class _Job(QRunnable):
    def __init__(self, function, relay):
        super().__init__()
        self.function, self.relay = function, relay

    def run(self):
        result = error = None
        try:
            result = self.function()
        except Exception as problem:  # shown to the user by the page that asked
            error = problem
        try:
            self.relay.done.emit(result, error)
        except RuntimeError:
            pass  # the window closed meanwhile


_waiting = set()


def in_background(function, finished):
    """Run function in another thread, then finished(result, error) in this one."""
    relay = _Relay()
    _waiting.add(relay)

    def deliver(result, error):
        _waiting.discard(relay)
        finished(result, error)
    relay.done.connect(deliver, Qt.ConnectionType.QueuedConnection)
    QThreadPool.globalInstance().start(_Job(function, relay))


# Controls. Each has a signal "chosen" that fires only when the user acts, never when a page shows a value.

class Switch(QAbstractButton):
    chosen = Signal(bool)

    def __init__(self, name=""):
        super().__init__()
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(name)
        self._place = 0.0
        self.slide = QPropertyAnimation(self, b"place", self)
        self.toggled.connect(self.move_knob)
        self.clicked.connect(self.chosen)

    def sizeHint(self):
        return QSize(48, 26)

    def move_knob(self, on):
        self.slide.stop()
        length = self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self)
        if not length or not self.isVisible():
            self.place = float(on)
            return
        self.slide.setDuration(120)
        self.slide.setEndValue(float(on))
        self.slide.start()

    def _get(self):
        return self._place

    def _set(self, value):
        self._place = value
        self.update()

    place = Property(float, _get, _set)

    def show_value(self, on):
        self.setChecked(bool(on))

    def value(self):
        return self.isChecked()

    def paintEvent(self, _event):
        paint = QPainter(self)
        if not self.isEnabled():
            paint.setOpacity(0.4)
        colors, on = self.palette(), self._place > 0.5
        accent = colors.color(QPalette.ColorRole.Highlight)
        track = QRectF((self.width() - 44) / 2, (self.height() - 22) / 2, 44, 22)
        paint.fillRect(track, over(self, 0.18))
        cover = QColor(accent)
        cover.setAlphaF(self._place)
        paint.fillRect(track, cover)
        paint.fillRect(QRectF(track.left() + 3 + 21 * self._place, track.top() + 3, 17, 16),
                       colors.color(QPalette.ColorRole.Window) if on else over(self, 0.6))
        if self.hasFocus():
            paint.setPen(over(self, 0.9) if on else accent)
            paint.drawRect(track.adjusted(-1.5, -1.5, 0.5, 0.5))


class Choice(QComboBox):
    """A list of (value, words)."""
    chosen = Signal(object)

    def __init__(self, options=()):
        super().__init__()
        self.setMinimumWidth(180)
        self.setMaximumWidth(320)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.set_options(options)
        self.activated.connect(lambda i: self.chosen.emit(self.itemData(i)))

    def set_options(self, options):
        options = list(options)
        if options != [(self.itemData(i), self.itemText(i)) for i in range(self.count())]:
            self.clear()
            for value, words in options:
                self.addItem(words, value)

    def show_value(self, value, words=None):
        """Show the current value. One that is not in the list is added with its own words."""
        values = [self.itemData(i) for i in range(self.count())]
        if value not in values and value is not None:
            self.addItem(words or str(value), value)
            values.append(value)
        self.setCurrentIndex(values.index(value) if value in values else -1)

    def value(self):
        return self.currentData()

    def wheelEvent(self, event):
        event.ignore()  # scroll the page, don't change the setting


class Segments(QWidget):
    """Two or three (value, words) side by side, for a choice that is good to see at once."""
    chosen = Signal(object)

    def __init__(self, options):
        super().__init__()
        self.options = list(options)
        self.at = -1
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        measure = QFontMetrics(QApplication.font())
        self.widths = [measure.horizontalAdvance(words) + 32 for _value, words in self.options]

    def sizeHint(self):
        return QSize(sum(self.widths) + 2, 32)

    def show_value(self, value):
        self.at = next((i for i, (known, _words) in enumerate(self.options) if known == value), -1)
        if self.at >= 0:
            self.setAccessibleDescription(self.options[self.at][1])
        self.update()

    def value(self):
        return self.options[self.at][0] if self.at >= 0 else None

    def choose(self, i):
        if 0 <= i < len(self.options) and i != self.at:
            self.show_value(self.options[i][0])
            self.chosen.emit(self.options[i][0])

    def mousePressEvent(self, event):
        left = 1
        for i, width in enumerate(self.widths):
            if left <= event.position().x() < left + width:
                self.choose(i)
            left += width

    def keyPressEvent(self, event):
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step:
            self.choose(self.at + step)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        paint = QPainter(self)
        if not self.isEnabled():
            paint.setOpacity(0.4)
        colors = self.palette()
        accent = colors.color(QPalette.ColorRole.Highlight)
        left = 1
        for i, ((_value, words), width) in enumerate(zip(self.options, self.widths)):
            box = QRectF(left, 1, width, self.height() - 2)
            if i == self.at:
                paint.fillRect(box, accent)
            paint.setPen(colors.color(QPalette.ColorRole.HighlightedText if i == self.at else QPalette.ColorRole.WindowText))
            paint.drawText(box, Qt.AlignmentFlag.AlignCenter, words)
            left += width
        paint.setPen(accent if self.hasFocus() else over(self, 0.25))
        paint.drawRect(self.rect().adjusted(0, 0, -1, -1))


class Tabs(Segments):
    """The pages of a group, as words in a row with a line under the open one."""

    def __init__(self):
        super().__init__(())
        self.room = 28      # around the words of each tab
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_options(self, options):
        measure = QFontMetrics(QApplication.font())
        self.options = list(options)
        self.widths = [measure.horizontalAdvance(words) + self.room for _value, words in self.options]
        self.at = -1
        self.setVisible(len(self.options) > 1)
        self.updateGeometry()

    def set_room(self, room):
        open_one = self.value() if self.at >= 0 else None
        self.room = room
        self.set_options(self.options)
        self.show_value(open_one)

    def sizeHint(self):
        return QSize(sum(self.widths) + 2, 36)

    def paintEvent(self, _event):
        paint = QPainter(self)
        colors = self.palette()
        left = 1
        for i, ((_value, words), width) in enumerate(zip(self.options, self.widths)):
            box = QRectF(left, 0, width, self.height())
            paint.setPen(colors.color(QPalette.ColorRole.WindowText) if i == self.at else over(self, 0.62))
            paint.drawText(box, Qt.AlignmentFlag.AlignCenter, words)
            if i == self.at:
                paint.fillRect(QRectF(left, self.height() - 2, width, 2), colors.color(QPalette.ColorRole.Highlight))
                if self.hasFocus():
                    paint.drawRect(box.adjusted(2, 2, -3, -5))
            left += width


class Slider(QWidget):
    """A slider with its value beside it. Sends at most ten changes a second while it moves."""
    chosen = Signal(int)

    def __init__(self, low=0, high=100, unit=" %", step=5, describe=None):
        super().__init__()
        self.describe = describe or (lambda n: f"{n}{unit}")
        self.bar = QSlider(Qt.Orientation.Horizontal)
        self.bar.setRange(low, high)
        self.bar.setSingleStep(step)
        self.bar.setPageStep(step)
        self.bar.setMinimumWidth(200)
        self.bar.wheelEvent = lambda event: event.ignore()
        self.number = QLabel()
        self.number.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.number.setMinimumWidth(max(QFontMetrics(QApplication.font()).horizontalAdvance(self.describe(n)) for n in (low, high)) + 4)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.bar, 1)
        row.addWidget(self.number)
        self.setFocusProxy(self.bar)
        self.showing = False
        self.later = QTimer(self, singleShot=True, interval=100)
        self.later.timeout.connect(lambda: self.chosen.emit(self.bar.value()))
        self.bar.valueChanged.connect(self.moved)
        self.moved(self.bar.value())   # not always the lowest one: a range can go below zero
        self.later.stop()

    def moved(self, value):
        self.number.setText(self.describe(value))
        if not self.showing and not self.later.isActive():
            self.later.start()

    def show_value(self, value):
        self.showing = True
        self.bar.setValue(int(value))
        self.showing = False

    def value(self):
        return self.bar.value()

    def busy(self):
        return self.bar.isSliderDown() or self.later.isActive()


def button(words, action, icon=None, main=False):
    made = QPushButton(words)
    if icon:
        made.setIcon(QIcon.fromTheme(icon))
    made.setDefault(main)
    made.setAutoDefault(main)
    made.clicked.connect(lambda: action())
    return made


# Cards and rows

class Row(QWidget):
    """One setting: its name, a line that explains it, and its control on the right."""

    def __init__(self, title, note="", control=None, words="", advanced=False, icon=None):
        super().__init__()
        self.words = f"{title} {note} {words}".lower()
        self.title_text, self.advanced = title, advanced
        self.available = True
        self.control = control
        self.title = text(title)
        self.note = scaled(text(note, quiet=True), 0.88)
        self.note.setVisible(bool(note))
        self.lines = QVBoxLayout()
        self.lines.setSpacing(2)
        self.lines.addWidget(self.title)
        self.lines.addWidget(self.note)
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 11, 0, 11)
        line.setSpacing(16)
        if icon:
            picture = QLabel()
            picture.setPixmap(QIcon.fromTheme(icon).pixmap(22, 22))
            line.addWidget(picture)
        line.addLayout(self.lines, 1)
        self.line = line
        if control is not None:
            line.addWidget(control, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if not control.accessibleName():
                (control.focusProxy() or control).setAccessibleName(title)
        self.flash = 0

    def set_note(self, note):
        self.note.setText(note)
        self.note.setVisible(bool(note))

    def set_available(self, available):
        """Hide a control that this computer has no hardware for."""
        self.available = bool(available)
        self.card.arrange()

    def busy(self):
        if isinstance(self.control, Slider):
            return self.control.busy()
        return isinstance(self.control, QComboBox) and self.control.view().isVisible()

    def point_out(self):
        """Tint the row for a moment, after a search led to it."""
        self.flash = 1
        self.update()
        QTimer.singleShot(1600, self.point_away)

    def point_away(self):
        self.flash = 0
        self.update()

    def paintEvent(self, _event):
        paint = QPainter(self)
        if self.flash:
            color = QColor(self.palette().color(QPalette.ColorRole.Highlight))
            color.setAlphaF(0.22)
            paint.fillRect(self.rect(), color)
        if not self.first:
            paint.fillRect(0, 0, self.width(), 1, over(self, 0.13))

    first = True


class Card(QFrame):
    def __init__(self, page, title=""):
        super().__init__()
        self.page, self.rows = page, []
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setSpacing(6)
        self.heading = scaled(text(title), 1.2, 600)
        self.heading.setVisible(bool(title))
        self.outer.addWidget(self.heading)
        self.body = _Body()
        self.outer.addWidget(self.body)
        self.enabled_here = True

    def add(self, row):
        row.card = self
        self.rows.append(row)
        self.body.column.addWidget(row)
        return row

    def row(self, *args, **options):
        return self.add(Row(*args, **options))

    def replace_rows(self, rows):
        """Swap a changing list, such as the networks in range."""
        for row in self.rows:
            self.body.column.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = []
        for row in rows:
            self.add(row)
        self.arrange()

    def set_available(self, available):
        self.enabled_here = bool(available)
        self.arrange()

    def arrange(self):
        shown = [row for row in self.rows if row.available and (not row.advanced or self.page.advanced)]
        for row in self.rows:
            row.first = bool(shown) and row is shown[0]
            row.setVisible(row in shown)
            row.update()
        words = self.heading.text()
        self.heading.setVisible(bool(words and shown) and words != shown[0].title_text)   # say it once
        self.setVisible(bool(shown) and self.enabled_here)
        self.page.count_hidden()


class _Body(QFrame):
    def __init__(self):
        super().__init__()
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 1, 0, 1)
        self.column.setSpacing(0)

    def paintEvent(self, _event):
        paint = QPainter(self)
        paint.fillRect(0, 0, self.width(), 1, over(self, 0.13))
        paint.fillRect(0, self.height() - 1, self.width(), 1, over(self, 0.13))


class Lights(Row):
    """Leads to the app that sets the lights of gaming gear, for the pages of the mouse and the keyboard."""

    def __init__(self, page):
        super().__init__("Lights", "", button("Show app", lambda: page.do(lambda: system.open_app("valcon-store", "--find=OpenRGB"))),
                         words="rgb led color gaming razer corsair steelseries headset openrgb")
        self.available = False

    def show_makers(self, makers):
        self.set_available(makers)
        if makers:
            self.set_note(f"OpenRGB from Valcon Store sets the colors of your {' and '.join(makers)} gear.")


class Page(QWidget):
    """One page of settings.

    A page builds its rows once, without asking the system anything, so that search knows
    every row at once. load() runs in the background and returns what show_state() shows.
    """
    name = title = note = icon = ""
    also = ()           # other names that open this page
    words = ""          # other words people search for
    more = ()           # KDE pages for the fine details: (id, words)
    fix = None          # what the "Fix it" button at the end does: (title, words to search for, function in fixes.py)
    only_advanced = False   # the tab shows only in the advanced view
    again = 5           # seconds between looks at the system while the page is open; 0 for never

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.advanced = False
        self.cards = []
        self.jobs = 0
        self.loading = self.stale = False
        self.column = QVBoxLayout(self)
        self.set_edge(32)
        self.column.setSpacing(20)
        self.message = text()
        self.message.hide()
        self.column.addWidget(self.message)
        self.build()
        for card in self.cards:
            card.body.setEnabled(False)   # until the first look at the system, nothing here is true
        if self.fix:   # after the loop above: it has to work when the page can't be read
            title, words, repair = self.fix
            self.fixer = self.card().row(title, "Looks for the cause, repairs it, and tells you what it was.",
                            button("Fix it", lambda: self.mend(repair)), words=words + " fix repair troubleshoot broken not working help restart")
        links = [(module, words) for module, words in self.more if module in window.modules]
        if links:
            card = self.card("More options")
            for module, words in links:
                known = window.modules[module]
                card.row(words, known[1], button("Open", lambda m=module: self.do(lambda: system.open_module(m))),
                         words=known[0] + " " + known[2], advanced=True)
        self.hidden = button("", lambda: window.turn_advanced(True))
        self.hidden.setFlat(True)
        self.hidden.setIcon(QIcon.fromTheme("go-down-symbolic"))
        self.column.addWidget(self.hidden, 0, Qt.AlignmentFlag.AlignLeft)
        self.column.addStretch(1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: None if self.loading or self.jobs else self.refresh())

    def build(self):
        raise NotImplementedError

    def load(self):
        return None

    def show_state(self, state):
        pass

    def card(self, title=""):
        card = Card(self, title)
        self.cards.append(card)
        self.column.addWidget(card)
        return card

    def set_edge(self, edge):
        self.column.setContentsMargins(edge, 20, edge, 28)

    def rows(self):
        return [row for card in self.cards for row in card.rows]

    def count_hidden(self):
        """Say how many settings the simple view leaves out."""
        if hasattr(self, "hidden"):
            count = 0 if self.advanced else sum(row.advanced and row.available for card in self.cards if card.enabled_here for row in card.rows)
            self.hidden.setText(f"Show {count} more settings" if count > 1 else "Show 1 more setting")
            self.hidden.setVisible(count > 0)

    def set_advanced(self, on):
        self.advanced = on
        for card in self.cards:
            card.arrange()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        if self.again:
            self.timer.start(self.again * 1000)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def refresh(self):
        if self.loading or self.jobs:
            self.stale = True
            return
        self.loading, self.stale = True, False
        in_background(self.load, self.loaded)

    def loaded(self, state, error):
        self.loading = False
        for card in self.cards:
            card.body.setEnabled(True)
        if self.jobs or any(row.busy() for row in self.rows()):
            self.stale = True   # the user is changing something: look again afterwards
            return
        if error:
            self.say(f"Some settings could not be read. {error}")
        elif state is not None:
            self.show_state(state)
        if self.stale:
            self.refresh()

    def say(self, words=""):
        self.message.setText(words)
        self.message.setVisible(bool(words))

    def do(self, change, then=None):
        """Make a change in the background, then read the settings again."""
        self.jobs += 1

        def finished(result, error):
            self.jobs -= 1
            if error:
                self.say(str(error) if isinstance(error, system.Failed) else f"That change did not work. {error}")
            else:
                self.say()
                if then:
                    then(result)
            if not self.jobs:
                self.refresh()
        in_background(change, finished)

    def mend(self, repair):
        def finished(said, error):
            self.jobs -= 1
            self.fixer.control.setEnabled(True)
            self.fixer.set_note(said if not error else str(error) if isinstance(error, system.Failed) else f"That did not work. {error}")
            self.refresh()
        self.jobs += 1
        self.fixer.control.setEnabled(False)
        self.fixer.set_note("Looking for the cause. This can take a minute.")
        in_background(repair, finished)

    def sure(self, question, effect, yes):
        box = QMessageBox(QMessageBox.Icon.Warning, "Valcon Settings", question, parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setInformativeText(effect)
        go = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        stay = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(stay)
        box.exec()
        return box.clickedButton() is go
