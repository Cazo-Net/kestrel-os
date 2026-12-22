"""The live map: approved domains in the middle, their hosts around them, and open ports outside.

It is drawn from Recon's state each time that changes. Drag to move it, scroll to zoom,
double-click to fit it to the window. The Hosts table shows the same facts as text.
"""
import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QStyle, QToolTip, QWidget

from .look import SEVERITY, Colours, mix
from .recon import sort_name

WIDE = 1.45      # the map is wider than it is high, as windows are
STATES = {"live": "Can be tested", "found": "Not looked up yet", "gone": "No address", "private": "Points to a private address",
          "excluded": "Points to an excluded address", "large": "Too large to scan at once"}


class Map(QWidget):
    picked = Signal(str)     # a host, or "" for the background

    def __init__(self, recon=None):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumSize(420, 320)
        self.setAccessibleName("Map of the attack surface. The Hosts table has the same content as text.")
        self.recon, self.selected, self.busy = recon, "", set()
        self.places, self.now, self.links, self.dots = {}, {}, [], []
        self.zoom, self.shift, self.fitted, self.drag, self.moved = 1.0, QPointF(), True, None, False
        self.phase = 0.0
        self.timer = QTimer(self, interval=33)
        self.timer.timeout.connect(self.tick)
        self.still = self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self) == 0

    def show_recon(self, recon):
        self.recon, self.selected, self.busy = recon, "", set()
        self.now, self.fitted = {}, True
        self.refresh()

    def hosts(self):
        """Hosts to draw. Names without an address are only in the table."""
        return [n for n, h in self.recon.hosts.items() if h["state"] != "gone"] if self.recon else []

    # Placing

    def refresh(self, busy=None):
        """Work out where everything belongs, after a change."""
        if busy is not None:
            self.busy = set(busy)
        groups = {}
        for name in self.hosts():
            groups.setdefault(self.recon.parent(name), []).append(name)
        # An approved address with nothing under it is its own group, so gather those together.
        alone = [g for g, members in groups.items() if members == [g] and len(groups) > 1]
        places, links = {}, []
        count = max(1, sum(len(m) for m in groups.values()))
        two = count > 12                                    # hosts on two rings, so that names have room
        radius = max(190, count * (46 if two else 52) / (2 * math.pi))
        named = [g for g in groups if g not in alone]
        single = named[0] if len(named) == 1 else None      # one domain takes the middle itself
        places[("root", single or "")] = QPointF(0, 0)
        i = 0
        for group in sorted(groups, key=sort_name):
            members = sorted(groups[group], key=sort_name)
            middle = (i + (len(members) - 1) / 2) / count
            root = ("root", single or "")
            if group != single and group not in alone:
                key = ("root", group)
                places[key] = self.point(middle, radius * .48)
                links.append((root, key))
                root = key
            for name in members:
                key = ("host", name)
                places[key] = self.point(i / count, radius + (112 if two and i % 2 else 0))
                if not single or group == single:
                    links.append((root, key))
                i += 1
        self.places, self.links = places, links
        for key, p in places.items():
            self.now.setdefault(key, QPointF(0, 0) if key[0] == "host" and not self.still else p)
        self.now = {k: v for k, v in self.now.items() if k in places}
        if self.still or not self.isVisible():   # nothing moves before the window is on screen
            self.now = dict(places)
        if self.fitted:
            self.fit()
        if not self.still and self.isVisible() and not self.timer.isActive():
            self.last = time.monotonic()
            self.timer.start()
        self.update()

    @staticmethod
    def point(turn, radius):
        angle = turn * 2 * math.pi - math.pi / 2
        return QPointF(math.cos(angle) * radius * WIDE, math.sin(angle) * radius)

    def fit(self):
        """Show everything."""
        xs, ys = [p.x() for p in self.places.values()] or [0], [p.y() for p in self.places.values()] or [0]
        wide, high = max(xs) - min(xs) + 260, max(ys) - min(ys) + 170
        self.zoom = min(1.25, self.width() / wide, self.height() / high)
        self.shift = QPointF(-(max(xs) + min(xs)) / 2 * self.zoom, -(max(ys) + min(ys)) / 2 * self.zoom)
        self.fitted = True

    def tick(self):
        self.phase = (self.phase + .02) % 1
        now = time.monotonic()
        part = 1 - .84 ** ((now - self.last) / .033)   # by time, so a slow computer does not slow it down
        self.last, moving = now, False
        for key, goal in self.places.items():
            step = goal - self.now[key]
            if abs(step.x()) + abs(step.y()) > .5:
                self.now[key] += step * part
                moving = True
            else:
                self.now[key] = goal
        if not moving and not self.busy:
            self.timer.stop()
        self.update()

    # Drawing

    def paintEvent(self, _):
        c = self.colours = Colours()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), c.view)
        self.dots = []
        if not self.places or not self.recon or not self.recon.hosts:
            p.setPen(c.muted)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "The map fills in as the scan finds things.")
            return
        p.translate(self.width() / 2 + self.shift.x(), self.height() / 2 + self.shift.y())
        p.scale(self.zoom, self.zoom)
        p.setPen(QPen(c.line, 1.2))
        for a, b in self.links:
            p.drawLine(self.now[a], self.now[b])
        for key in self.places:
            if key[0] == "host":
                self.draw_host(p, key[1], self.now[key])
        for key in self.places:
            if key[0] == "root":
                self.draw_root(p, key[1], self.now[key])

    def font(self, size, bold=False):
        f = QFont(super().font())
        f.setPointSizeF(size)
        f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        return f

    def tag(self, p, at, text, colour, size=9.0, bold=False):
        """Text on a patch of background, so that lines do not run through it."""
        p.setFont(self.font(size, bold))
        box = p.fontMetrics().boundingRect(text).toRectF()
        box = QRectF(at.x() - box.width() / 2 - 5, at.y() - box.height() / 2 - 1, box.width() + 10, box.height() + 2)
        back = QColor(self.colours.view)
        back.setAlpha(225)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(box, 5, 5)
        p.setPen(colour)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def draw_root(self, p, name, at):
        c = self.colours
        text = name or self.recon.space.scope.client
        p.setFont(self.font(10.5, True))
        text = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 220)
        wide = p.fontMetrics().horizontalAdvance(text) + 34
        p.setPen(QPen(c.accent, 1.6))
        p.setBrush(mix(c.accent, c.view, .16))
        p.drawRoundedRect(QRectF(at.x() - wide / 2, at.y() - 17, wide, 34), 17, 17)
        p.setPen(c.text)
        p.drawText(QRectF(at.x() - wide / 2, at.y() - 17, wide, 34), Qt.AlignmentFlag.AlignCenter, text)

    def draw_host(self, p, name, at):
        c, h = self.colours, self.recon.hosts[name]
        away = math.atan2(at.y(), at.x())
        out = QPointF(math.cos(away), math.sin(away))
        worst = self.recon.severity(name)
        live = h["state"] == "live" and h["chosen"]
        ports = sorted(h["ports"].items(), key=lambda x: int(x[0]))
        shown = ports[:7]
        for i, (port, info) in enumerate(shown):
            turn = away + (i - (len(shown) - 1) / 2) * min(.52, 2.6 / len(shown))
            dot = at + QPointF(math.cos(turn), math.sin(turn)) * 40
            p.setPen(QPen(c.line, 1))
            p.drawLine(at, dot)
            hit = next((i["severity"] for i in self.recon.issues if i["host"] == name and i["port"] == port), None)
            p.setPen(QPen(c.view, 1.5))
            p.setBrush(QColor(SEVERITY[hit][0]) if hit else c.accent if info.get("url") else c.muted)
            p.drawEllipse(dot, 4.5, 4.5)
            if self.zoom > .5:
                p.setFont(self.font(7.5))
                p.setPen(c.muted)
                far = at + QPointF(math.cos(turn), math.sin(turn)) * 56
                text = port if i < 6 or len(ports) <= 7 else f"+{len(ports) - 6}"
                p.drawText(QRectF(far.x() - 20, far.y() - 8, 40, 16), Qt.AlignmentFlag.AlignCenter, text)
        if name in self.busy:
            ring = QColor(c.accent)
            ring.setAlphaF(1 - self.phase if not self.still else .6)
            p.setPen(QPen(ring, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            size = 13 + 13 * (self.phase if not self.still else .3)
            p.drawEllipse(at, size, size)
        if name == self.selected:
            p.setPen(QPen(c.text, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(at, 17, 17)
        fill, ink = SEVERITY[worst] if worst else (mix(c.accent, c.view, .32).name(), c.text.name())
        if live:
            p.setPen(QPen(QColor(fill) if worst else c.accent, 1.6))
            p.setBrush(QColor(fill))
        else:  # hollow and dashed: it will not be tested
            p.setPen(QPen(c.muted, 1.4, Qt.PenStyle.DashLine))
            p.setBrush(c.view)
        p.drawEllipse(at, 12, 12)
        if worst:
            p.setFont(self.font(8.5, True))
            p.setPen(QColor(ink))
            p.drawText(QRectF(at.x() - 12, at.y() - 12, 24, 24), Qt.AlignmentFlag.AlignCenter, worst[0].upper())
        parent = self.recon.parent(name)
        short = name.removesuffix("." + parent) if name != parent else name
        size = min(12.0, 9 / min(1, self.zoom))      # names stay readable when the map is zoomed out
        p.setFont(self.font(size))
        short = p.fontMetrics().elidedText(short, Qt.TextElideMode.ElideMiddle, 130)
        half = p.fontMetrics().horizontalAdvance(short) / 2 + 5
        gap = 17 + min(half / max(abs(out.x()), .01), 10 / max(abs(out.y()), .01))   # just clear of the mark
        inward = at - out * gap
        self.tag(p, inward, short, c.text if live else c.muted, size, bold=name == self.selected)
        self.dots.append((at, name))

    # Mouse

    def at(self, pos):
        """The host under the pointer. The target is larger than the mark."""
        spot = (QPointF(pos) - QPointF(self.width() / 2, self.height() / 2) - self.shift) / self.zoom
        near = min(((d := at - spot).x() ** 2 + d.y() ** 2, name) for at, name in self.dots) if self.dots else (1e9, "")
        return near[1] if near[0] < 24 ** 2 else ""

    def tip(self, name):
        h = self.recon.hosts[name]
        ports = ", ".join(sorted(h["ports"], key=int)[:12])
        issues = [i["severity"] for i in self.recon.issues if i["host"] == name]
        found = ", ".join(f"{issues.count(s)} {s}" for s in SEVERITY if s in issues)
        rows = [name, STATES[h["state"]], ports and f"Open ports: {ports}", found and f"Reported: {found}"]
        return "\n".join(filter(None, rows))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag, self.moved = event.position(), False

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            step = event.position() - self.drag
            if self.moved or abs(step.x()) + abs(step.y()) > 4:
                self.shift += step
                self.drag, self.moved, self.fitted = event.position(), True, False
                self.update()
            return
        name = self.at(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)
        if name:
            QToolTip.showText(event.globalPosition().toPoint(), self.tip(name).replace("<", "‹"), self)
        else:
            QToolTip.hideText()

    def mouseReleaseEvent(self, event):
        if self.drag is not None and not self.moved:
            self.picked.emit(self.at(event.position()))
        self.drag = None

    def mouseDoubleClickEvent(self, _):
        self.fit()
        self.update()

    def wheelEvent(self, event):
        factor = 1.0015 ** event.angleDelta().y()
        new = min(4.0, max(.05, self.zoom * factor))
        spot = event.position() - QPointF(self.width() / 2, self.height() / 2)
        self.shift = spot - (spot - self.shift) * (new / self.zoom)
        self.zoom, self.fitted = new, False
        self.update()

    def resizeEvent(self, _):
        if self.fitted:
            self.fit()
