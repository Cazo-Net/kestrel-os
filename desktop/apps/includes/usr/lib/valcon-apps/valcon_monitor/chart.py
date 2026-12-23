"""A small live chart: the last two minutes of one or two values that share a scale."""
import math
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from valcon_apps import ui
from valcon_apps.ui import Role

SECONDS = 120
MARGIN = 6


def round_up(value, least):
    """The next of 1, 2 or 5 times a power of ten, so that the scale has clean numbers and rarely changes."""
    value = max(value, least)
    power = 10 ** math.floor(math.log10(value))
    return next(n * power for n in (1, 2, 5, 10) if n * power >= value * .999)


class Chart(QWidget):
    """names has one or two entries. The first is drawn in the accent color, the second in gray."""

    def __init__(self, names, words, most=None, least=1):
        super().__init__()
        self.names, self.words, self.most, self.least = names, words, most, least
        self.values = deque(maxlen=SECONDS + 1)
        self.pointer = None
        self.setMouseTracking(True)
        self.setMinimumHeight(84)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def add(self, *values):
        self.values.append(values)
        self.setAccessibleDescription(", ".join(f"{n} {self.words(v)}".strip() for n, v in zip(self.names, values)))
        self.update()

    def show_values(self, values):
        self.values.clear()
        self.values.extend(values)
        self.update()

    def colors(self):
        return self.palette().color(Role.Highlight), ui.blend(.55)

    def top(self):
        return self.most or round_up(max((max(v) for v in self.values), default=0), self.least)

    def spot(self, i, value, top):
        """Where a value is drawn. i counts back from now."""
        w, h = self.width() - 2 * MARGIN, self.height() - 2 * MARGIN
        return QPointF(MARGIN + w * (1 - i / SECONDS), MARGIN + h * (1 - min(1.0, value / top)))

    def mouseMoveEvent(self, event):
        self.pointer = event.position().x()
        self.update()

    def leaveEvent(self, _event):
        self.pointer = None
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        top, bottom = self.top(), self.height() - MARGIN
        p.setPen(QPen(ui.tint(.10), 1))
        for part in (0, .5, 1):
            y = round(MARGIN + (bottom - MARGIN) * part) + .5
            p.drawLine(QPointF(MARGIN, y), QPointF(self.width() - MARGIN, y))
        values = list(self.values)[::-1]   # the newest first
        for n in reversed(range(len(self.names))):
            points = [self.spot(i, v[n], top) for i, v in enumerate(values)]
            if len(points) < 2:
                continue
            color = QColor(self.colors()[n])
            line = QPainterPath(points[0])
            for point in points[1:]:
                line.lineTo(point)
            if n == 0:
                area = QPainterPath(line)
                area.lineTo(points[-1].x(), bottom)
                area.lineTo(points[0].x(), bottom)
                wash = QColor(color)
                wash.setAlphaF(.12)
                p.fillPath(area, wash)
            p.setPen(QPen(color, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(line)
        p.setFont(ui.font("note"))
        if not self.most:
            p.setPen(self.palette().color(Role.PlaceholderText))
            p.drawText(QPointF(MARGIN + 2, MARGIN + p.fontMetrics().ascent() + 3), self.words(top).replace(".0 ", " "))
        if self.pointer is not None and values:
            self.paint_readout(p, values, top)

    def when(self, i):
        return f"{i} s ago" if i else "Now"

    def paint_readout(self, p, values, top):
        """A line at the pointer, and the values there."""
        i = round((1 - (self.pointer - MARGIN) / max(1, self.width() - 2 * MARGIN)) * SECONDS)
        i = min(max(i, 0), len(values) - 1)
        x = self.spot(i, 0, top).x()
        p.setPen(QPen(ui.tint(.35), 1))
        p.drawLine(QPointF(x, MARGIN), QPointF(x, self.height() - MARGIN))
        for n, color in zip(range(len(self.names)), self.colors()):
            p.setPen(QPen(self.palette().color(Role.Window), 2))
            p.setBrush(color)
            p.drawEllipse(self.spot(i, values[i][n], top), 5, 5)
        rows = [(None, self.when(i))] + [(c, f"{self.words(v)}  {n}".strip()) for c, v, n in zip(self.colors(), values[i], self.names)]
        m = p.fontMetrics()
        w = max(m.horizontalAdvance(text) for _, text in rows) + 34
        h = m.height() * len(rows) + 12
        left = x + 10 if x + 10 + w < self.width() else x - 10 - w
        area = QRectF(max(1.0, left), 1, w, h)
        p.setPen(ui.tint(.16))
        p.setBrush(self.palette().color(Role.ToolTipBase))
        p.drawRect(area)
        for row, (color, text) in enumerate(rows):
            y = area.top() + 6 + m.height() * row
            if color:
                p.setPen(QPen(color, 2))
                p.drawLine(QPointF(area.left() + 8, y + m.height() / 2), QPointF(area.left() + 20, y + m.height() / 2))
            p.setPen(self.palette().color(Role.ToolTipText if color else Role.PlaceholderText))
            p.drawText(QPointF(area.left() + (26 if color else 8), y + m.ascent()), text)


class Key(QWidget):
    """The short line that names a series in the text beside it."""

    def __init__(self, chart, n):
        super().__init__()
        self.chart, self.n = chart, n
        self.setFixedSize(14, 14)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(self.chart.colors()[self.n], 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(2, 7), QPointF(12, 7))


class Meter(QWidget):
    """How full something is. With alarm it turns to a warning color when nearly full. The text beside it says the numbers."""

    def __init__(self, alarm=True):
        super().__init__()
        self.alarm = alarm
        self.part = 0.0
        self.setFixedHeight(6)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set(self, part):
        self.part = min(1.0, max(0.0, part))
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ui.tint(.14))
        p.drawRect(self.rect())
        p.setBrush(QColor(ui.SEVERITY["critical"][0]) if self.alarm and self.part > .95 else self.palette().color(Role.Highlight))
        p.drawRect(QRectF(0, 0, max(6.0 if self.alarm else 0.0, self.width() * self.part), self.height()))
