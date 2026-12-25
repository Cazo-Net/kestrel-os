"""The parts every page is made of: cards, rows with one control each, switches and sliders."""
import time

from PySide6.QtCore import QEvent, QObject, QRectF, QRunnable, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget)

import surface
import system
from icons import BY_TITLE
from surface import Flow, Rows, Segments, Slider, Switch, Tones, faint  # noqa: F401  the pages take them from here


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
        time.tzset()   # Python keeps the time zone that it began with, and this window can have changed it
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


class Tabs(Segments):
    """The pages of a group, side by side. They move closer together where there is little room, and then into a second line."""
    HIGH = 38

    def __init__(self):
        super().__init__((), room=28)

    def set_options(self, options):
        super().set_options(options)
        self.measured = QApplication.font()
        self.setVisible(len(self.options) > 1)

    def set_room(self, room, width):
        """room is what is best around the words, and width is how much all tabs may take."""
        measure = QFontMetrics(QApplication.font())
        spare = width - 2 - sum(measure.horizontalAdvance(words) for _value, words in self.options)
        fitting = spare // max(1, len(self.options))
        if fitting >= 8:     # or they stand in two lines, with all the room around them
            room = min(room, fitting)
        if room != self.room or self.measured != QApplication.font():
            open_one = self.value() if self.at >= 0 else None
            self.room = room
            self.set_options(self.options)
            self.show_value(open_one)
        self.arrange(width)


def button(words, action, icon=None, main=False):
    made = QPushButton(words)
    if icon:
        made.setIcon(QIcon.fromTheme(icon))
    made.setDefault(main)
    made.setAutoDefault(main)
    made.clicked.connect(lambda: action())
    return made


# Cards and rows

class Row(surface.Row):
    """A row that the search finds, and that is left out where it makes no sense."""

    def __init__(self, title, note="", control=None, words="", advanced=False, icon=None):
        super().__init__(title, note, control, icon or BY_TITLE.get(title))
        self.words = f"{title} {note} {words}".lower()
        self.title_text, self.advanced = title, advanced
        self.available = True
        self.flash = 0
        # An Arabic network's name would otherwise stand at the far end of the row, away from what is said about it.
        side = Qt.AlignmentFlag.AlignRight if self.isRightToLeft() else Qt.AlignmentFlag.AlignLeft
        for label in (self.title, self.note):
            label.setAlignment(side | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter)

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

    def paintEvent(self, event):
        if self.flash:
            QPainter(self).fillRect(self.rect(), faint(Tones(self).accent, .22))
        super().paintEvent(event)


class Pictures(Row):
    """A choice shown as pictures or colors, as wide as the page. The search finds it like any other row."""

    def __init__(self, title, note, control, words=""):
        super().__init__(title, note, words=words)
        self.control = control
        for label in (self.title, self.note):
            label.hide()
        self.line.setContentsMargins(0, 0, 0, 0)
        self.lines.addWidget(control)
        self.first = True


class _Bare(Rows):
    """Rows that are cards themselves, so there is none around them."""

    def __init__(self):
        super().__init__()
        self.column.setContentsMargins(0, 0, 0, 0)

    def paintEvent(self, _event):
        pass


class Card(QFrame):
    def __init__(self, page, title="", icon=None, bare=False):
        super().__init__()
        self.page, self.rows, self.icon = page, [], icon    # icon is for rows that change their title
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setSpacing(10)
        self.heading = scaled(text(title), 1.14, 600)
        self.heading.setVisible(bool(title))
        self.outer.addWidget(self.heading)
        self.body = _Bare() if bare else Rows()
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


class Lights(Row):
    """Leads to the app that sets the lights of gaming gear, for the pages of the mouse and the keyboard."""

    def __init__(self, page):
        super().__init__("Lights", "", button("Show app", lambda: page.do(lambda: system.open_app("valcon-store", "--find=OpenRGB"))),
                         words="rgb led color gaming razer corsair steelseries headset openrgb")
        self.available = False

    def show_makers(self, makers):
        self.set_available(makers)
        if makers:
            self.set_note(f"OpenRGB from Matjon, the store, sets the colors of your {' and '.join(makers)} gear.")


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
    headless = False    # the page has a heading of its own

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.advanced = False
        self.cards = []
        self.jobs, self.troubles = 0, {}
        self.loading = self.stale = False
        self.column = QVBoxLayout(self)
        self.set_edge(32)
        self.column.setSpacing(18)
        self.message = text()
        self.message.hide()
        self.column.addWidget(self.message)
        self.build()
        for card in self.cards:
            card.body.setEnabled(False)   # until the first look at the system, nothing here is true
        if self.fix:   # after the loop above: it has to work when the page can't be read
            title, words, repair = self.fix
            self.fixer = self.card().row(title, "Looks for the cause, repairs it, and tells you what it was.",
                            button("Fix it", lambda: self.mend(repair)), icon="wand", words=words + " fix repair troubleshoot broken not working help restart")
        links = [(module, words) for module, words in self.more if module in window.modules]
        if links:
            card = self.card("More options")
            for module, words in links:
                known = window.modules[module]
                card.row(words, known[1], button("Open", lambda m=module: self.do(lambda: system.open_module(m))),
                         words=known[0] + " " + known[2], advanced=True, icon=known[3])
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

    def card(self, title="", icon=None, bare=False):
        card = Card(self, title, icon, bare)
        self.cards.append(card)
        self.column.addWidget(card)
        return card

    def set_edge(self, edge, narrow=False):
        """How much room to leave at both sides. In a narrow window, long lists leave more of a row to its words."""
        self.column.setContentsMargins(edge, 24 if self.headless else 18, edge, 30)
        for row in self.rows():
            if isinstance(row.control, Choice):
                row.control.setMaximumWidth(180 if narrow else 320)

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

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self.isVisible() and hasattr(self, "timer"):
            QTimer.singleShot(1500, self, self.refresh)     # the theme was changed elsewhere, and its other parts follow the colors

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
        self.unread("the page", error and f"Some settings could not be read. {error}")
        if not error and state is not None:
            self.show_state(state)
        if self.stale:
            self.refresh()

    def say(self, words=""):
        self.message.setText(words)
        self.message.setVisible(bool(words))

    def unread(self, part, why):
        """What could not be read. It goes once it can, and what a change said stays."""
        if why:
            self.say(why)
        elif self.troubles.get(part) and self.message.text() == self.troubles[part]:
            self.say()
        self.troubles[part] = why

    def show_message(self):
        """It stands at the top, and the switch that it is about can be far below."""
        area = self.window_.areas.get(self)
        if area and self.message.isVisible():
            area.ensureWidgetVisible(self.message, 0, 24)

    def do(self, change, then=None, wait=""):
        """Make a change in the background, then read the settings again. "wait" is said meanwhile."""
        self.jobs += 1
        if wait:
            self.say(wait)
            self.show_message()

        def finished(result, error):
            self.jobs -= 1
            if error:
                self.say(str(error) if isinstance(error, system.Failed) else f"That change did not work. {surface.reason(error)}")
                QTimer.singleShot(0, self, self.show_message)
            else:
                self.say()
                if then:
                    then(result)
            if not self.jobs:
                self.refresh()
        in_background(change, finished)

    def mend(self, repair, row=None, wait="Looking for the cause. This can take a minute."):
        """Run something that takes a while from the button of a row, and show there what it found."""
        row = row or self.fixer

        def finished(said, error):
            self.jobs -= 1
            row.control.setEnabled(True)
            row.set_note(said if not error else str(error) if isinstance(error, system.Failed) else f"That did not work. {surface.reason(error)}")
            self.refresh()
        self.jobs += 1
        row.control.setEnabled(False)
        row.set_note(wait)
        in_background(repair, finished)

    def sure(self, question, effect, yes):
        box = QMessageBox(QMessageBox.Icon.Warning, self.window().windowTitle(), question, parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setInformativeText(effect)
        go = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        stay = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(stay)
        box.exec()
        return box.clickedButton() is go
