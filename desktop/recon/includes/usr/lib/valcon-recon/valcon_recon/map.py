"""The live map: the client's domain in the middle, its hosts around it, and open ports outside.

It is drawn from Recon's state each time that changes. Drag to move it, scroll to zoom,
double-click to fit it to the window. The Hosts table shows the same facts as text.
"""
import math
import time
from itertools import islice

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QStyle, QToolTip, QWidget

from .look import SEVERITY, glow, surface
from .recon import sort_name

WIDE = 1.45      # the map is wider than it is high, as windows are
MANY = 400       # with more hosts than this, nothing glides, and from far away a host is only a point
FAR = .1         # the zoom at which a host's name is about one pixel high
STATES = {"live": "Can be tested", "found": "Not looked up yet", "gone": "No address", "unknown": "DNS gave no answer for it",
          "private": "Points to a private address",
          "excluded": "Points to an excluded address", "large": "Too large to scan at once"}
faint, mix = surface.faint, surface.mix


class Map(QWidget):
    picked = Signal(str)     # a host, or "" for the background

    def __init__(self, recon=None):
        super().__init__()
        self.setMouseTracking(True)
        self.setMinimumSize(260, 240)
        self.setAccessibleName("Map of the attack surface. The Hosts table has the same content as text.")
        self.recon, self.selected, self.busy = recon, "", set()
        self.places, self.now, self.links, self.dots, self.reach = {}, {}, [], [], 190
        self.zoom, self.shift, self.fitted, self.drag, self.moved = 1.0, QPointF(), True, None, False
        self.phase, self.picture = 0.0, None        # the picture holds everything that does not move
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.still = self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self) == 0
        self.tools = [surface.Button("", action, icon, name=name) for action, icon, name in
                      ((lambda: self.closer(1.3), "plus", "Closer"), (lambda: self.closer(1 / 1.3), "minus", "Farther"),
                       (self.fit, "maximize", "Show everything"))]
        for b in self.tools:
            b.setParent(self)

    def show_recon(self, recon):
        self.recon, self.selected, self.busy = recon, "", set()
        self.now, self.fitted = {}, True
        self.refresh()

    def hosts(self):
        """Hosts to draw. Names without an address are only in the table."""
        return [n for n, h in self.recon.hosts.items() if h["state"] != "gone"] if self.recon else []

    def approved(self):
        """What the client has approved, for the map before the first scan."""
        return list(dict.fromkeys(t.removeprefix("*.") for t in self.recon.space.scope.targets))[:24] if self.recon else []

    def redraw(self):
        self.picture = None
        self.update()

    # Placing

    def refresh(self, busy=None):
        """Work out where everything belongs, after a change."""
        if busy is not None:
            self.busy = set(islice(busy, MANY))     # more lights would tell nothing more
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
        planned = [] if groups else self.approved()
        if len(planned) == 1:
            single, planned = planned[0], []
        root = ("root", single or "")
        places[root] = QPointF(0, 0)
        for i, name in enumerate(planned):
            places[("root", name)] = self.point(i / len(planned), 150)
            links.append((root, ("root", name)))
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
        self.places, self.links, self.reach = places, links, radius if groups else 150
        self.rings = (radius, radius + 112) if two else (radius,) if groups else (150,)
        for key, p in places.items():
            self.now.setdefault(key, QPointF(0, 0) if key[0] == "host" and not self.still else p)
        self.now = {k: v for k, v in self.now.items() if k in places}
        if self.still or not self.isVisible() or len(places) > MANY:   # nothing moves before the window is on screen
            self.now = dict(places)
        if self.fitted:
            self.fit()
        if not self.still and self.isVisible() and not self.timer.isActive():
            self.last = time.monotonic()
            self.timer.start(33)
        self.redraw()

    @staticmethod
    def point(turn, radius):
        angle = turn * 2 * math.pi - math.pi / 2
        return QPointF(math.cos(angle) * radius * WIDE, math.sin(angle) * radius)

    def fit(self):
        """Show everything."""
        xs, ys = [p.x() for p in self.places.values()] or [0], [p.y() for p in self.places.values()] or [0]
        wide, high = max(max(xs) - min(xs) + 260, 420), max(max(ys) - min(ys) + 190, 300)
        self.zoom = min(1.25, self.width() / wide, self.height() / high)
        self.shift = QPointF(-(max(xs) + min(xs)) / 2 * self.zoom, -(max(ys) + min(ys)) / 2 * self.zoom)
        self.fitted = True
        self.redraw()

    def tick(self):
        now = time.monotonic()
        passed = min(.5, now - self.last)
        self.phase = (self.phase + passed * .6) % 1
        part = 1 - .84 ** (passed / .033)   # by time, so a slow computer does not slow it down
        self.last, moving = now, False
        for key, goal in self.places.items():
            step = goal - self.now[key]
            if abs(step.x()) + abs(step.y()) > .5:
                self.now[key] += step * part
                moving = True
            elif self.now[key] != goal:
                self.now[key] = goal
                self.picture = None
        if moving:
            self.picture = None
        elif not self.busy:
            self.timer.stop()
        self.timer.setInterval(33 if moving else 60)
        self.update()

    # Drawing

    def paintEvent(self, _):
        self.tones = surface.Tones(self)
        self.ground = mix(self.tones.window, QColor("black"), .30) if self.tones.dark else self.tones.top
        scale = self.devicePixelRatioF()
        if self.picture is None or self.picture.size() != self.size() * scale or self.seen != (self.tones.accent, self.tones.text):
            self.seen = self.tones.accent, self.tones.text
            self.picture = QPixmap(self.size() * scale)
            self.picture.setDevicePixelRatio(scale)
            self.picture.fill(Qt.GlobalColor.transparent)
            p = QPainter(self.picture)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.draw(p)
            p.end()
        p = QPainter(self)
        p.drawPixmap(0, 0, self.picture)
        if self.busy:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.look_from_above(p)
            self.draw_busy(p)

    def look_from_above(self, p):
        p.translate(self.width() / 2 + self.shift.x(), self.height() / 2 + self.shift.y())
        p.scale(self.zoom, self.zoom)

    def draw(self, p):
        t, box = self.tones, QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        frame = surface.outline(box, surface.CARD + 2, surface.CARD_CUT + 6)
        p.fillPath(frame, self.ground)
        p.save()
        p.setClipPath(frame)
        self.look_from_above(p)
        glow(p, QPointF(), self.reach * 2.1, t.accent, .20 if t.dark else .16)
        self.draw_rings(p)
        self.dots = []
        many = len(self.places) > MANY
        far = many and self.zoom < FAR
        if many:        # thousands of bent and shaded links take seconds. From far away they are one surface anyway.
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            p.setPen(QPen(faint(t.accent, .20), 0))
            p.drawLines([QLineF(self.now[a], self.now[b]) for a, b in self.links[::len(self.links) // MANY + 1 if far else 1]])
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
        else:
            for a, b in self.links:
                self.draw_link(p, a, b)
        near = QRectF(-self.width() / 2, -self.height() / 2, self.width(), self.height()).translated(-self.shift)
        near = QRectF(near.topLeft() / self.zoom, near.size() / self.zoom).adjusted(-200, -200, 200, 200)
        if far:
            self.draw_points(p)
        for key in self.places:
            if key[0] == "host" and not far and (not many or near.contains(self.now[key])):
                self.draw_host(p, key[1], self.now[key])
        for key in self.places:
            if key[0] == "root":
                self.draw_root(p, key[1], self.now[key])
        p.restore()
        line = QLinearGradient(box.topLeft(), box.bottomLeft())
        line.setColorAt(0, t.shine)
        line.setColorAt(min(1., 26 / max(1, box.height())), t.edge)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(line, 1))
        p.drawPath(frame)
        self.draw_legend(p)

    def draw_rings(self, p):
        """Rings like those of a radar, so that the eye has something to measure with."""
        accent, last = self.tones.accent, self.rings[-1]
        p.setBrush(Qt.BrushStyle.NoBrush)
        for r, strength in [(last * k / 4, .07) for k in (1, 2, 3)] + [(r, .15) for r in self.rings] + [(last + 96, .10)]:
            p.setPen(QPen(faint(accent, strength), 1 / self.zoom))
            p.drawEllipse(QPointF(), r * WIDE, r)
        p.setPen(QPen(faint(accent, .22), 1 / self.zoom))
        for i in range(96):
            turn = i / 96 * 2 * math.pi
            x, y, long = math.cos(turn), math.sin(turn), 12 if i % 8 == 0 else 5
            p.drawLine(QPointF(x * (last + 96) * WIDE, y * (last + 96)), QPointF(x * (last + 96 + long) * WIDE, y * (last + 96 + long)))

    def curve(self, a, b):
        """The way of a link, bent a little to one side."""
        start, end = self.now[a], self.now[b]
        way = end - start
        return start, (start + end) / 2 + QPointF(-way.y(), way.x()) * .07, end

    def draw_link(self, p, a, b):
        start, bend, end = self.curve(a, b)
        path = QPainterPath(start)
        path.quadTo(bend, end)
        light = QLinearGradient(start, end)
        light.setColorAt(0, faint(self.tones.accent, .75))
        light.setColorAt(1, faint(self.tones.accent, .20))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(light, 1.2))
        p.drawPath(path)

    def draw_points(self, p):
        """Thousands of hosts, seen from far away. Those with the most serious reports lie on top."""
        points = {rank: [] for rank in ("left out", None, *reversed(SEVERITY))}
        for (kind, name), at in self.now.items():
            if kind == "host":
                h = self.recon.hosts[name]
                points[self.recon.severity(name) or (None if h["state"] == "live" and h["chosen"] else "left out")].append(at)
                self.dots.append((at, name))
        for rank, places in points.items():
            color = self.tones.quiet if rank == "left out" else QColor(SEVERITY[rank][0]) if rank else self.tones.accent
            p.setPen(QPen(color, max(24, 3.2 / self.zoom), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPoints(places)

    def draw_busy(self, p):
        """Lights that run to the hosts that are being tested now."""
        links = {b: (a, b) for a, b in self.links}
        for i, name in enumerate(self.busy):
            key = ("host", name)
            if key not in self.now:
                continue
            at = self.now[key]
            if self.still or key not in links:
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(faint(self.tones.accent, .7), 1.6))
                p.drawEllipse(at, 20, 20)
                continue
            part = (self.phase + i * .381) % 1
            start, bend, end = self.curve(*links[key])
            spot = start * (1 - part) ** 2 + bend * (2 * part * (1 - part)) + end * part ** 2
            glow(p, spot, 13, self.tones.accent, .9)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(mix(self.tones.accent, QColor("white"), .6))
            p.drawEllipse(spot, 2.2, 2.2)
            if part < .4:       # the last light has arrived
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(faint(self.tones.accent, .8 * (1 - part / .4)), 1.6))
                p.drawEllipse(at, 14 + 34 * part, 14 + 34 * part)

    def tag(self, p, at, text, color, factor=.9, weight=None):
        """Text on a patch of background, so that lines do not run through it."""
        p.setFont(surface.sized(factor, weight))
        box = p.fontMetrics().boundingRect(text).toRectF()
        box = QRectF(at.x() - box.width() / 2 - 6, at.y() - box.height() / 2 - 1, box.width() + 12, box.height() + 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(faint(self.ground, .80))
        p.drawRoundedRect(box, 6, 6)
        p.setPen(color)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def draw_root(self, p, name, at):
        t = self.tones
        size = 21 if at.isNull() or self.places[("root", name)].isNull() else 15
        glow(p, at, size * 3.4, t.accent, .75)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(faint(t.accent, .5), 1.2))
        p.drawEllipse(at, size + 7, size + 7)
        fill = QRadialGradient(at - QPointF(size, size) * .4, size * 2)
        fill.setColorAt(0, mix(t.accent, QColor("white"), .55))
        fill.setColorAt(.55, t.accent)
        fill.setColorAt(1, mix(t.accent, QColor("black"), .35))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(fill)
        p.drawEllipse(at, size, size)
        surface.line_icon(p, "briefcase" if not name else "network" if name[0].isdigit() or ":" in name else "world", QRectF(at.x() - size * .62, at.y() - size * .62, size * 1.24, size * 1.24), t.ink)
        text = name or self.recon.space.scope.client
        p.setFont(surface.sized(1.05, 600))
        self.tag(p, at + QPointF(0, size + 24), p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, 230), t.loud, 1.05, 600)

    def draw_host(self, p, name, at):
        t, h = self.tones, self.recon.hosts[name]
        away = math.atan2(at.y(), at.x())
        out = QPointF(math.cos(away), math.sin(away))
        worst = self.recon.severity(name)
        live = h["state"] == "live" and h["chosen"]
        color = QColor(SEVERITY[worst][0]) if worst else t.accent
        ports = sorted(h["ports"].items(), key=lambda x: int(x[0]))
        shown = ports[:7]
        for i, (port, info) in enumerate(shown):
            turn = away + (i - (len(shown) - 1) / 2) * min(.52, 2.6 / len(shown))
            way = QPointF(math.cos(turn), math.sin(turn))
            dot = at + way * 40
            p.setPen(QPen(faint(t.text, .20), 1))
            p.drawLine(at + way * 13, dot)
            hit = next((i["severity"] for i in self.recon.issues_of(name) if i["port"] == port), None)
            point = QColor(SEVERITY[hit][0]) if hit else t.accent if info.get("url") else t.quiet
            if hit or info.get("url"):
                glow(p, dot, 11, point, .7)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(point)
            p.drawEllipse(dot, 3.6, 3.6)
            if self.zoom > .5:
                p.setFont(surface.sized(.74))
                p.setPen(t.soft)
                text = port if i < 6 or len(ports) <= 7 else f"+{len(ports) - 6}"
                far = dot + QPointF(way.x() * (9 + p.fontMetrics().horizontalAdvance(text) / 2), way.y() * 15)
                p.drawText(QRectF(far.x() - 24, far.y() - 9, 48, 18), Qt.AlignmentFlag.AlignCenter, text)
        if live:
            glow(p, at, 34 if worst else 28, color, .8 if worst else .5)
            fill = QRadialGradient(at - QPointF(5, 6), 22)
            fill.setColorAt(0, mix(color, QColor("white"), .45) if worst else mix(self.ground, color, .75))
            fill.setColorAt(1, mix(color, QColor("black"), .12) if worst else mix(self.ground, color, .22))
            p.setPen(QPen(mix(color, QColor("white"), .35) if worst else color, 1.4))
            p.setBrush(fill)
        else:  # hollow and dashed: it will not be tested
            p.setPen(QPen(t.quiet, 1.4, Qt.PenStyle.DashLine))
            p.setBrush(self.ground)
        p.drawEllipse(at, 12, 12)
        if worst:
            p.setFont(surface.sized(.86, 700))
            p.setPen(QColor(SEVERITY[worst][1]))
            p.drawText(QRectF(at.x() - 12, at.y() - 12, 24, 24), Qt.AlignmentFlag.AlignCenter, worst[0].upper())
        if name == self.selected:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(t.loud, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for quarter in range(4):
                p.drawArc(QRectF(at.x() - 19, at.y() - 19, 38, 38), (quarter * 90 + 22) * 16, 46 * 16)
        parent = self.recon.parent(name)
        short = name.removesuffix("." + parent) if name != parent else name
        factor = min(1.1, .86 / min(1, self.zoom))      # names stay readable when the map is zoomed out
        p.setFont(surface.sized(factor))
        short = p.fontMetrics().elidedText(short, Qt.TextElideMode.ElideMiddle, 130)
        half = p.fontMetrics().horizontalAdvance(short) / 2 + 6
        gap = 19 + min(half / max(abs(out.x()), .01), 10 / max(abs(out.y()), .01))   # just clear of the mark
        self.tag(p, at - out * gap, short, t.loud if name == self.selected else t.text if live else t.quiet, factor, 600 if name == self.selected else None)
        self.dots.append((at, name))

    def draw_legend(self, p):
        """What the points mean, or what the map waits for."""
        t = self.tones
        p.setFont(surface.sized(.84))
        x, y = 20., self.height() - 24.
        if not self.recon or not self.recon.hosts:
            p.setPen(t.quiet)
            p.drawText(QPointF(x, y + 5), "The map fills in as the scan finds things.")
            return
        for color, text, needed in ((t.accent, "Web server", True), (t.quiet, "Other open port", True), (None, "Not tested", True)):
            if color:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color)
                p.drawEllipse(QPointF(x + 4, y), 3.6, 3.6)
            else:
                p.setPen(QPen(t.quiet, 1.2, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(x + 4, y), 5, 5)
            p.setPen(t.quiet)
            p.drawText(QPointF(x + 15, y + 5), text)
            x += p.fontMetrics().horizontalAdvance(text) + (38 if self.width() > 340 else 26)

    # Mouse

    def at(self, pos):
        """The host under the pointer. The target is larger than the mark."""
        spot = (QPointF(pos) - QPointF(self.width() / 2, self.height() / 2) - self.shift) / self.zoom
        near = min(((d := at - spot).x() ** 2 + d.y() ** 2, name) for at, name in self.dots) if self.dots else (1e9, "")
        return near[1] if near[0] < 24 ** 2 else ""

    def tip(self, name):
        h = self.recon.hosts[name]
        ports = ", ".join(sorted(h["ports"], key=int)[:12])
        issues = [i["severity"] for i in self.recon.issues_of(name)]
        found = ", ".join(f"{issues.count(s)} {s}" for s in SEVERITY if s in issues)
        rows = [name, STATES[h["state"]], ports and f"Open ports: {ports}", found and f"Reported: {found}"]
        return "\n".join(filter(None, rows))

    def closer(self, factor, spot=None):
        """Zoom, and keep what is under spot where it is. Without a spot, that is the middle."""
        new = min(4.0, max(min(.05, self.zoom), self.zoom * factor))
        spot = spot or QPointF()
        self.shift = spot - (spot - self.shift) * (new / self.zoom)
        self.zoom, self.fitted = new, False
        self.redraw()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag, self.moved = event.position(), False

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            step = event.position() - self.drag
            if self.moved or abs(step.x()) + abs(step.y()) > 4:
                self.shift += step
                self.drag, self.moved, self.fitted = event.position(), True, False
                self.redraw()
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

    def wheelEvent(self, event):
        self.closer(1.0015 ** event.angleDelta().y(), event.position() - QPointF(self.width() / 2, self.height() / 2))

    def resizeEvent(self, _):
        for i, b in enumerate(self.tools):
            b.setGeometry(self.width() - 16 - (len(self.tools) - i) * 44 + 6, 16, 38, 38)
        if self.fitted:
            self.fit()
        else:
            self.redraw()
