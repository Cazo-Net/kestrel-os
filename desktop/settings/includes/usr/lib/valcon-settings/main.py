"""Valcon Settings: one window for everything on the computer that can be set."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves it out

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtDBus import QDBusConnection, QDBusInterface
from PySide6.QtCore import Slot, QObject, ClassInfo
from PySide6.QtGui import QIcon, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QScrollArea, QStackedWidget,
    QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import system
from pages import PAGES
from pages.everything import Everything
from pages.results import Results
from widgets import Switch, over

SERVICE = "com.cazonet.valcon.settings"
SERVICE_PATH = "/Settings"


class Entry(QStyledItemDelegate):
    """One page in the list: a drawn icon and its name, with an accent line beside the open one."""

    def sizeHint(self, option, index):
        return QSize(0, 34)

    def paint(self, paint, option, index):
        box, colors = option.rect, option.palette
        picked = bool(option.state & QStyle.StateFlag.State_Selected)
        if picked or option.state & QStyle.StateFlag.State_MouseOver:
            paint.fillRect(box, over(self.parent(), 0.09 if picked else 0.05))
        if picked:
            paint.fillRect(box.left(), box.top(), 3, box.height(), colors.color(QPalette.ColorRole.Highlight))
        index.data(Qt.ItemDataRole.DecorationRole).paint(paint, box.left() + 14, box.top() + (box.height() - 20) // 2, 20, 20)
        paint.setPen(colors.color(QPalette.ColorRole.Text))
        paint.drawText(box.adjusted(46, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, index.data())


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Valcon Settings")
        self.resize(1040, 740)
        self.setMinimumSize(760, 480)
        self.saved = QSettings("valcon", "settings")
        self.modules = system.modules()

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search settings")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(QIcon.fromTheme("edit-find"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.textChanged.connect(self.find)
        self.search.returnPressed.connect(self.open_first)
        self.menu = QListWidget()
        self.menu.setItemDelegate(Entry(self.menu))
        self.menu.setMouseTracking(True)
        self.menu.viewport().setAutoFillBackground(False)
        self.menu.setFrameShape(QFrame.Shape.NoFrame)
        self.menu.setAccessibleName("Pages")
        self.menu.currentRowChanged.connect(self.show_page)
        self.advanced = Switch("Show advanced settings")
        self.advanced.show_value(self.saved.value("advanced", False, bool))
        self.advanced.chosen.connect(self.set_advanced)
        label = QLabel("Advanced settings")
        bottom = QHBoxLayout()
        bottom.setContentsMargins(14, 0, 12, 0)
        bottom.addWidget(label, 1)
        bottom.addWidget(self.advanced)
        side = QVBoxLayout()
        side.setContentsMargins(0, 12, 0, 12)
        side.setSpacing(12)
        top = QHBoxLayout()
        top.setContentsMargins(12, 0, 12, 0)
        top.addWidget(self.search)
        side.addLayout(top)
        side.addWidget(self.menu, 1)
        side.addLayout(bottom)
        left = QWidget()
        left.setLayout(side)
        left.setFixedWidth(224)

        self.stack = QStackedWidget()
        self.pages, self.areas = {}, {}
        for kind in (*PAGES, Everything):
            page = kind(self)
            page.set_advanced(self.advanced.isChecked())
            self.pages[page.name] = page
            self.add_area(page)
            self.menu.addItem(QListWidgetItem(QIcon.fromTheme(page.icon), page.title))
        self.results = Results(self)
        self.add_area(self.results)
        whole = QHBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        whole.addWidget(left)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        whole.addWidget(line)
        whole.addWidget(self.stack, 1)
        QShortcut(QKeySequence.StandardKey.Find, self, self.search.setFocus)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.leave_search)

    def add_area(self, page):
        area = QScrollArea()
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(page)
        area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        area.viewport().setAutoFillBackground(False)
        page.setAutoFillBackground(False)
        self.areas[page] = area
        self.stack.addWidget(area)

    def show_page(self, number):
        if number >= 0:
            page = list(self.pages.values())[number]
            self.stack.setCurrentWidget(self.areas[page])
            self.areas[page].verticalScrollBar().setValue(0)

    def open(self, name):
        """Open a page by its name, or search for the words when there is no such page."""
        names = list(self.pages)
        for page in self.pages.values():
            if name in page.also:
                name = page.name
        if name in names:
            self.leave_search()
            self.menu.setCurrentRow(names.index(name))
        elif name:
            self.search.setText(name)

    def open_row(self, row):
        """Show a setting in its page, turning the advanced view on when it needs it."""
        page = row.card.page
        if row.advanced and not self.advanced.isChecked():
            self.advanced.setChecked(True)
            self.set_advanced(True)
        self.leave_search()
        self.menu.setCurrentRow(list(self.pages).index(page.name))
        QTimer.singleShot(50, lambda: self.areas[page].ensureWidgetVisible(row, 0, 120))
        row.point_out()
        if row.control is not None:
            row.control.setFocus()

    def set_advanced(self, on):
        self.saved.setValue("advanced", on)
        for page in self.pages.values():
            page.set_advanced(on)

    def find(self, words):
        if words.strip():
            self.results.show_for(words)
            self.stack.setCurrentWidget(self.areas[self.results])
        else:
            self.show_page(self.menu.currentRow())

    def open_first(self):
        if self.results.found:
            self.results.found[0]()

    def leave_search(self):
        self.search.clear()


@ClassInfo({"D-Bus Interface": SERVICE})
class Remote(QObject):
    """Lets a second start show a page in the window that is already open."""

    def __init__(self, window):
        super().__init__()
        self.window = window

    @Slot(str)
    def Open(self, name):
        if name:
            self.window.open(name)
        self.window.setWindowState(self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("valcon-settings")
    app.setApplicationDisplayName("Valcon Settings")
    app.setDesktopFileName("valcon-settings")
    app.setWindowIcon(QIcon.fromTheme("valcon-settings", QIcon.fromTheme("preferences-system")))
    wanted = sys.argv[1] if len(sys.argv) > 1 else ""
    bus = QDBusConnection.sessionBus()
    if bus.isConnected() and not bus.registerService(SERVICE):
        QDBusInterface(SERVICE, SERVICE_PATH, SERVICE, bus).call("Open", wanted)
        return 0
    window = Window()
    remote = Remote(window)
    bus.registerObject(SERVICE_PATH, remote, QDBusConnection.RegisterOption.ExportAllSlots)
    window.open(wanted or "overview")
    window.show()
    window.search.setFocus()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
