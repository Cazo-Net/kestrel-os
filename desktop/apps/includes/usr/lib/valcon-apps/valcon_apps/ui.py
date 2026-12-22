"""The shared look. Colors and fonts come from the desktop theme, and standard controls keep
the theme's own drawing, so nothing here uses a style sheet. See the desktop's style guide."""
import os
import signal
import sys
import unicodedata

from PySide6.QtCore import QEvent, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPushButton, QScrollArea, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

SEVERITY = {"critical": ("#DC3C3D", "#FFFFFF"), "high": ("#F18A59", "#14100A"), "medium": ("#FBB315", "#14100A"),
            "low": ("#4C8FD6", "#FFFFFF"), "info": ("#8E9BAD", "#14100A")}
SIZES = {"title": (1.7, QFont.Weight.DemiBold), "heading": (1.2, QFont.Weight.DemiBold), "strong": (1, QFont.Weight.DemiBold),
         "note": (.85, QFont.Weight.Normal)}
Role = QPalette.ColorRole


def start(name, title, window, single=False):
    """Run an app whose command and desktop file are both called name. window makes its window.

    A second start of a single app only calls come(page, token) of the window that is already open.
    """
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    token = os.environ.get("XDG_ACTIVATION_TOKEN", "")
    app = QApplication(sys.argv[:1])
    if single:
        from .single import Door
        door = Door()
        if door.shown_by_another(name, token):
            return
    app.setApplicationName(name)
    app.setApplicationDisplayName(title)
    app.setDesktopFileName(name)
    app.setWindowIcon(QIcon.fromTheme(name))
    w = window()
    w.show()
    if single:
        door.lead_to(w)
    code = app.exec()
    sys.stdout.flush()
    os._exit(code)  # Python and Qt can crash when they take each other apart at exit


def to_front(window, token=""):
    """Show an open window before all others. token is the desktop's permission for that."""
    if token:
        os.environ["XDG_ACTIVATION_TOKEN"] = token
    window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
    window.show()
    window.raise_()
    window.activateWindow()


def plain(text, limit=300):
    """Put text from outside on one line, without characters that hide or reorder it."""
    text = " ".join("".join(c if c.isspace() or unicodedata.category(c)[0] != "C" else " " for c in str(text)).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def tint(opacity, role=Role.WindowText):
    """A theme color at a low opacity, for cards, lines and hover."""
    color = QColor(QApplication.palette().color(role))
    color.setAlphaF(opacity)
    return color


def blend(opacity):
    """The text color at this strength over the window's, without transparency."""
    p = QApplication.palette()
    a, b = p.color(Role.WindowText), p.color(Role.Window)
    return QColor(*(round(x * opacity + y * (1 - opacity)) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def warning():
    """The color for a warning in the text, readable on dark and on light themes."""
    return QColor("#F18A59" if QApplication.palette().color(Role.Window).lightness() < 128 else "#A8400A")


def font(kind=""):
    f = QFont(QApplication.font())
    if kind == "fixed":
        f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    elif kind in SIZES:
        scale, weight = SIZES[kind]
        f.setPointSizeF(f.pointSizeF() * scale)
        f.setWeight(weight)
    return f


def program_icon(name):
    """A program's icon from the theme or from a file, or a general one if there is none."""
    general = QIcon.fromTheme("application-x-executable")
    if name.startswith("/"):
        found = QIcon(name)
        return found if found.availableSizes() else general
    return QIcon.fromTheme(name, general)


def label(text="", kind="", muted=False, wrap=True, select=False):
    """Text is always shown as it is, never as HTML."""
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(wrap)
    if kind:
        w.setFont(font(kind))
    if muted or kind == "note":
        w.setForegroundRole(Role.PlaceholderText)
    if select:
        w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    return w


def button(text, action, icon="", main=False, tip=""):
    b = QPushButton(text)
    if icon:
        b.setIcon(QIcon.fromTheme(icon))
    b.setAutoDefault(False)
    b.setDefault(main)
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(text or tip)
    b.clicked.connect(lambda: action())
    return b


def box(*parts, across=False, margins=0, gap=8):
    """A layout of widgets and layouts. A number adds that much stretch."""
    layout = QHBoxLayout() if across else QVBoxLayout()
    layout.setContentsMargins(*(margins if isinstance(margins, tuple) else (margins,) * 4))
    layout.setSpacing(gap)
    for part in parts:
        if isinstance(part, int):
            layout.addStretch(part)
        elif isinstance(part, QWidget):
            layout.addWidget(part)
        else:
            layout.addLayout(part)
    return layout


def facts(*rows):
    """Names and values in two columns. A value is a widget or text, and rows without one are left out."""
    grid = QGridLayout()
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(6)
    grid.setColumnStretch(1, 1)
    for name, value in rows:
        if value:
            n = grid.rowCount()
            grid.addWidget(label(name, muted=True, wrap=False), n, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(value if isinstance(value, QWidget) else label(plain(value), select=True), n, 1)
    return grid


def page(*parts, **how):
    w = QWidget()
    w.setLayout(box(*parts, **how))
    return w


class Scroll(QScrollArea):
    """A page that scrolls when its window is too low for it, instead of pressing its fields and text together.

    A layout asks for less height than wrapped text needs, and snapped windows can get very low.
    """

    def __init__(self, inside):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # Tab goes to the controls, and the page follows
        # Qt gives the page the height that it would like to have, so a list on it would never get lower
        inside.heightForWidth = inside.layout().totalMinimumHeightForWidth
        self.setWidget(inside)
        for w in (self.viewport(), inside):
            w.setAutoFillBackground(False)

    def minimumSizeHint(self):
        return QSize(self.widget().minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width(), 120)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if field := self.focusWidget():
            self.ensureWidgetVisible(field)   # nobody should type into a field that is out of sight


class Card(QFrame):
    def __init__(self, *parts, across=False, margins=16, gap=8):
        super().__init__()
        self.setLayout(box(*parts, across=across, margins=margins, gap=gap))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setPen(tint(.14))
        p.setBrush(tint(.03))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))


class Line(QFrame):
    """A thin line between two parts of a window."""

    def __init__(self, upright=False):
        super().__init__()
        self.setFixedWidth(1) if upright else self.setFixedHeight(1)

    def paintEvent(self, _event):
        QPainter(self).fillRect(self.rect(), tint(.14))


class Rows(QStyledItemDelegate):
    """Draws list items with a title, and a note below it that is stored under NOTE."""
    NOTE = Qt.ItemDataRole.UserRole + 1

    def sizeHint(self, option, index):
        return QSize(120, option.fontMetrics.height() * 2 + 18)

    def paint(self, p, option, index):
        p.save()
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        area = QRectF(option.rect).adjusted(4, 1, -4, -1)
        if chosen or option.state & QStyle.StateFlag.State_MouseOver:
            p.fillRect(area, tint(.24, Role.Highlight) if chosen else tint(.07))
        inside = area.adjusted(10, 7, -10, -7).toRect()
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon:
            icon.paint(p, inside.x(), inside.y(), 22, inside.height())
            inside.setLeft(inside.left() + 34)
        for part, kind, role, where in ((index.data(), "strong", Role.WindowText, Qt.AlignmentFlag.AlignTop),
                                        (index.data(self.NOTE), "note", Role.PlaceholderText, Qt.AlignmentFlag.AlignBottom)):
            p.setFont(font(kind))
            p.setPen(option.palette.color(role))
            p.drawText(inside, where, p.fontMetrics().elidedText(part or "", Qt.TextElideMode.ElideRight, inside.width()))
        p.restore()


def rows():
    """A list drawn with Rows, on the window's own background."""
    w = QListWidget()
    w.setItemDelegate(Rows(w))
    w.setMouseTracking(True)
    w.setFrameShape(QFrame.Shape.NoFrame)
    w.viewport().setAutoFillBackground(False)
    w.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return w


class ThemeWatch:
    """Mix into a window to have restyle() called when the user changes the theme."""

    def changeEvent(self, event):
        if event.type() == QEvent.Type.PaletteChange:
            self.update()
            self.restyle()
        super().changeEvent(event)

    def restyle(self):
        pass


def tell(parent, title, text=""):
    m = QMessageBox(QMessageBox.Icon.Warning, title, "", parent=parent)
    m.setTextFormat(Qt.TextFormat.PlainText)
    m.setText(title)
    m.setInformativeText(text)
    m.exec()


def ask(parent, title, text, yes, danger=False):
    """Ask a question. The button that does it is named yes; Escape and Cancel mean no."""
    m = QMessageBox(QMessageBox.Icon.Question, title, "", parent=parent)
    m.setTextFormat(Qt.TextFormat.PlainText)
    m.setText(title)
    m.setInformativeText(text)
    go = m.addButton(yes, QMessageBox.ButtonRole.DestructiveRole if danger else QMessageBox.ButtonRole.AcceptRole)
    stay = m.addButton(QMessageBox.StandardButton.Cancel)
    m.setDefaultButton(stay if danger else go)
    m.setEscapeButton(stay)
    m.exec()
    return m.clickedButton() is go


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if w := item.widget():
            w.hide()
            w.deleteLater()
        elif item.layout():
            clear(item.layout())
