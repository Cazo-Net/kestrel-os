"""Colours and small shared widgets. Everything but the severities follows the desktop theme."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QVBoxLayout

# Always shown with the word or its first letter, so colour never carries the meaning alone.
SEVERITY = {"critical": ("#dc3c3d", "#ffffff"), "high": ("#f18a59", "#14100a"), "medium": ("#fbb315", "#14100a"),
            "low": ("#4c8fd6", "#ffffff"), "info": ("#8e9bad", "#14100a")}


def mix(a, b, part):
    """part of colour a over colour b."""
    return QColor(*(round(x * part + y * (1 - part)) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


class Colours:
    def __init__(self):
        p = QApplication.palette()
        self.back, self.text = p.color(QPalette.ColorRole.Window), p.color(QPalette.ColorRole.WindowText)
        self.view = p.color(QPalette.ColorRole.Base)
        self.accent, self.on_accent = p.color(QPalette.ColorRole.Highlight), p.color(QPalette.ColorRole.HighlightedText)
        self.muted = mix(self.text, self.back, .66)
        self.line = mix(self.text, self.back, .16)
        self.soft = mix(self.text, self.back, .07)

    def sheet(self):
        edge, soft, muted = self.line.name(), self.soft.name(), self.muted.name()
        return f"""
        #card, #stage {{ background: {soft}; border: 1px solid {edge}; border-radius: 10px; }}
        #stage[state="running"] {{ border-color: {self.accent.name()}; }}
        #muted {{ color: {muted}; }}
        #small {{ color: {muted}; font-size: 9pt; }}
        #big {{ font-size: 19pt; font-weight: 600; }}
        #heading {{ font-size: 13pt; font-weight: 600; }}
        #strong {{ font-weight: 600; }}
        #mono {{ font-family: "JetBrains Mono", monospace; font-size: 9pt; background: {mix(self.text, self.back, .12).name()};
                 border-radius: 6px; padding: 7px; }}
        #side {{ border: none; border-left: 1px solid {edge}; background: transparent; }}
        #side > QWidget > QWidget, #inside {{ background: transparent; }}
        #bar {{ border: none; border-bottom: 1px solid {edge}; }}
        QPushButton {{ background: {mix(self.text, self.back, .10).name()}; color: {self.text.name()}; border: 1px solid {edge};
                       border-radius: 7px; padding: 7px 14px; }}
        QPushButton:hover {{ background: {mix(self.text, self.back, .17).name()}; }}
        QPushButton:focus {{ border-color: {self.accent.name()}; }}
        QPushButton:checked {{ background: {mix(self.accent, self.back, .30).name()}; border-color: {self.accent.name()}; }}
        QPushButton#go {{ background: {self.accent.name()}; color: {self.on_accent.name()}; border-color: {self.accent.name()}; font-weight: 600; }}
        QPushButton#go:hover {{ background: {mix(self.accent, self.text, .88).name()}; }}
        QPushButton#row {{ text-align: left; background: transparent; border-color: transparent; padding: 6px 8px; }}
        QPushButton#row:hover, QPushButton#row:focus {{ background: {mix(self.text, self.back, .12).name()}; }}
        QPushButton:disabled {{ color: {mix(self.text, self.back, .4).name()}; background: transparent; border-color: {edge}; }}
        QProgressBar {{ background: {mix(self.text, self.back, .14).name()}; border: none; border-radius: 2px; max-height: 4px; min-height: 4px; }}
        QProgressBar::chunk {{ background: {self.accent.name()}; border-radius: 2px; }}
        QTableWidget {{ border: none; gridline-color: {edge}; }}
        QTableWidget::item {{ padding-left: 5px; }}
        QPlainTextEdit, QLineEdit {{ background: {self.view.name()}; border: 1px solid {edge}; border-radius: 6px; padding: 5px; }}
        QPlainTextEdit:focus, QLineEdit:focus {{ border-color: {self.accent.name()}; }}
        QHeaderView::section {{ background: {self.back.name()}; color: {muted}; border: none; border-bottom: 1px solid {edge}; padding: 7px; }}
        """


def label(text="", name="", selectable=False):
    """Text from tools is untrusted, so labels never read it as HTML."""
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(True)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if selectable:
        w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    return w


def card(*widgets):
    box = QFrame(objectName="card")
    column = QVBoxLayout(box)
    column.setContentsMargins(14, 12, 14, 12)
    column.setSpacing(6)
    for w in widgets:
        column.addWidget(w)
    return box
