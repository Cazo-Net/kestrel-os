"""What the pages of Valcon Customize have in common."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from surface import Rows, Scroll, words

DESKTOP, TERMINAL = "/usr/bin/valcon-desktop", "/usr/bin/valcon-terminal"


class Page(QWidget):
    """One page: name is its word for the command line, icon its drawing in the list."""
    name = title = icon = ""
    headless = False    # its large card is the heading

    def __init__(self, main):
        """main is the window, which reads and changes what is set."""
        super().__init__()
        self.main, self.desktop = main, main.desktop
        self.column = QVBoxLayout(self)
        self.column.setSpacing(18)
        if not self.headless:
            self.column.addWidget(words(self.title, 1.7, 600, "loud"))
        self.build()
        self.area = self.hold()

    def build(self):
        raise NotImplementedError

    def hold(self):
        """What the window shows: this page, which scrolls."""
        self.column.addStretch(1)
        return Scroll(self)

    def questions(self):
        """What only this page wants to know: {name: function}. The answers are in the state then."""
        return {}

    def show_state(self, state):
        """Show what is set now, or what will be in a moment. None stands for what could not be read."""

    def set_edge(self, edge):
        self.column.setContentsMargins(edge, 24, edge, 30)

    def sure(self, question, effect, yes):
        """Ask before something that can't be taken back. yes is the word on its button. Enter and Escape mean no."""
        box = QMessageBox(QMessageBox.Icon.Question, question, effect, QMessageBox.StandardButton.Cancel, self)
        box.setTextFormat(Qt.TextFormat.PlainText)      # the name of a file can look like HTML
        button = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is button

    def part(self, title, note="", column=None, button=None):
        """The heading of what comes next, with a button at its end."""
        column = column or self.column
        box = QVBoxLayout()
        box.setSpacing(3)
        heading = words(title, 1.14, 600)
        if button:
            line = QHBoxLayout()
            line.addWidget(heading, 1)
            line.addWidget(button)
            box.addLayout(line)
        else:
            box.addWidget(heading)
        if note:
            box.addWidget(words(note, .92, tone="quiet"))
        column.addSpacing(6)
        column.addLayout(box)
        column.addSpacing(-6)

    def rows(self, *rows, column=None):
        card = Rows(*rows)
        (column or self.column).addWidget(card)
        return card
