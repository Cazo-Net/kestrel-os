"""The moving picture of the traffic: programs on the left, other computers on the right, and what flows between them."""
import html
import math
import time

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QStyle, QToolTip, QWidget

from valcon_apps import ui
from valcon_apps.ui import Role

from .model import size

ROW = 40               # height of one program or computer
LINGER = 20            # seconds that something stays after its last packet
GLIDE = .35            # seconds for a move to a new place
FRAME = 50             # milliseconds between two pictures while something moves
SPARK = 9              # radius of a moving dot with its glow
MORE = ("more",)       # and not text, which could be the name of a computer


class Node:
    """A program or a computer in the picture."""

    def __init__(self, key, born):
        self.key, self.born, self.y, self.start, self.aim = key, born, None, 0.0, 0.0
        self.title, self.note, self.icon, self.warn, self.stack = "", "", "", False, 0.0


class Strand:
    """What flows one way between a program and a computer."""

    def __init__(self, left, right, way):
        self.left, self.right, self.way = left, right, way   # way 0: received
        self.rate, self.width, self.phase, self.ends = 0.0, 0.0, 0.0, (0.0, 0.0)
        self.talks = []


def strength(rate):
    """From 0 for nothing to 1 for 100 MB/s, in equal steps for each ten times more."""
    return min(1.0, math.log10(1 + rate / 200) / 5.7) if rate > 0 else 0.0


class Stream(QWidget):
    chosen = Signal(object, object)   # a program and a computer's name, or None for one of them

    def __init__(self):
        super().__init__()
        self.nodes, self.strands = ({}, {}), {}   # programs and computers by key; strands by (program, computer, way)
        self.count, self.moved, self.last = 0, 0.0, 0.0
        self.pick = (None, None)      # the program and the computer that the user selected
        self.busy = False             # whether the computer has more important things to do than moving pictures
        self.scene = None
        self.sparks = {}
        self.setMouseTracking(True)
        self.setMinimumHeight(ROW * 4)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName("Picture of the traffic. The table below has the same content.")
        self.clock = QTimer(self, interval=FRAME)
        self.clock.timeout.connect(self.frame)

    def sizeHint(self):
        return QSize(760, ROW * 7)

    # What to show

    def show_talks(self, talks, beat, words):
        """Take over the talks of the last seconds. words(talk) gives a computer's name, the text below it and whether to warn."""
        room = max(3, self.height() // ROW)
        fresh = [(t, h) for t in talks if t.past and beat - t.past[-1][0] < LINGER and (h := self.heat(t, beat)) > 0]
        sums = ({}, {})
        for t, h in fresh:
            for side, key in enumerate((t.app, t.name)):
                sums[side][key] = sums[side].get(key, 0) + h
        keep = tuple(self.best(side, sums[side], room) for side in (0, 1))
        for strand in self.strands.values():
            strand.rate, strand.talks = 0.0, []
        seen, hidden = set(), (set(), set())
        for t, h in fresh:
            keys = []
            for side, key in enumerate((t.app, t.name)):
                if key not in keep[side]:
                    hidden[side].add(key)
                    key = MORE
                node = self.nodes[side].get(key)
                if node is None:
                    self.count += 1
                    node = self.nodes[side][key] = Node(key, self.count)
                if side == 0 and key != MORE:
                    node.title, node.icon = t.app.title, t.app.icon
                elif key != MORE:
                    node.title, node.note, node.warn = words(t)
                keys.append(key)
            for way in (0, 1):
                strand = self.strands.setdefault((*keys, way), Strand(*keys, way))
                strand.rate += t.now[way]
                strand.talks.append(t)
                seen.add((*keys, way))
        for key in [k for k in self.strands if k not in seen]:
            del self.strands[key]
        for side in (0, 1):
            used = {k[side] for k in self.strands}
            for key in [k for k in self.nodes[side] if k not in used]:
                del self.nodes[side][key]
            if MORE in self.nodes[side]:
                self.nodes[side][MORE].title = f"{len(hidden[side])} more"
                self.nodes[side][MORE].note = ("programs", "computers")[side]
        for key, node in self.nodes[0].items():
            rates = [sum(s.rate for (left, _, w), s in self.strands.items() if left == key and w == way) for way in (0, 1)]
            node.note = f"{size(sum(rates), '/s')}" if any(rates) else "quiet"
        self.arrange()
        self.wake()

    @staticmethod
    def heat(talk, beat):
        """How much it matters: recent traffic counts more, and even a single packet counts a little."""
        return sum((40 + received + sent) * .8 ** (beat - b) for b, received, sent in list(talk.past)[-LINGER:] if beat - b < LINGER)

    def best(self, side, sums, room):
        """Those with the most traffic. Those that are already there stay a little longer, so that the picture is calm."""
        if len(sums) <= room:
            return set(sums)
        return set(sorted(sums, key=lambda k: sums[k] * (1.5 if k in self.nodes[side] else 1), reverse=True)[:room - 1])

    def arrange(self):
        """Give everyone a row. A computer goes near the programs that talk to it, so that few strands cross."""
        height = self.height()
        left = sorted(self.nodes[0].values(), key=lambda n: (n.key == MORE, n.born))
        rows = {n.key: i for i, n in enumerate(left)}

        def near(node):
            ends = [rows[a] for (a, b, _) in self.strands if b == node.key]
            return node.key == MORE, sum(ends) / len(ends), node.born
        now = time.monotonic()
        for nodes in (left, sorted(self.nodes[1].values(), key=near)):
            for i, node in enumerate(nodes):
                node.aim = height * (i + .5) / len(nodes)
                node.start = node.aim if node.y is None else node.y
                if abs(node.aim - node.start) > .5:
                    self.moved = now
        for s in self.strands.values():
            s.width = 1.5 + 20 * strength(s.rate)
        most = max((sum(s.width for k, s in self.strands.items() if k[side] == key) for side in (0, 1) for key in self.nodes[side]), default=0)
        scale = min(1, (ROW - 8) / most) if most else 1
        for s in self.strands.values():
            s.width *= scale
        self.place(now)

    def progress(self, now):
        """How far a move has come, slower at its end."""
        part = min(1.0, (now - self.moved) / GLIDE) if self.moving_allowed() else 1.0
        return 1 - (1 - part) ** 3

    def place(self, now):
        """Where everything is at this moment."""
        at = self.progress(now)
        for nodes in self.nodes:
            for n in nodes.values():
                n.y = n.start + (n.aim - n.start) * at
        ends = {}
        for side in (0, 1):
            for key, node in self.nodes[side].items():
                mine = sorted((k for k in self.strands if k[side] == key), key=lambda k: (self.nodes[1 - side][k[1 - side]].y, k[2]))
                node.stack = sum(self.strands[k].width for k in mine)
                y = node.y - node.stack / 2
                for k in mine:
                    ends[(k, side)] = y + self.strands[k].width / 2
                    y += self.strands[k].width
        for k, s in self.strands.items():
            s.ends = ends[(k, 0)], ends[(k, 1)]
        self.scene = None

    def select(self, app, name):
        self.pick = (app, name)
        self.scene = None
        self.update()

    def lit(self, strand):
        app, name = self.pick
        return (app is None or strand.left == app or any(t.app is app for t in strand.talks)) and \
               (name is None or strand.right == name or any(t.name == name for t in strand.talks))

    # Moving

    def moving_allowed(self):
        return not self.busy and self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self) > 0

    def wake(self):
        now = time.monotonic()
        moves = self.moving_allowed() and (any(s.rate for s in self.strands.values()) or now - self.moved < GLIDE)
        if moves and self.isVisible():
            if not self.clock.isActive():
                self.last = now
                self.clock.start()
        else:
            self.clock.stop()
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self.wake()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.clock.stop()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.arrange()

    def frame(self):
        if not self.window().windowHandle() or not self.window().windowHandle().isExposed():
            self.clock.stop()   # minimized. The next second starts it again
            return
        now = time.monotonic()
        passed, self.last = min(.2, now - self.last), now
        for s in self.strands.values():
            if s.rate:
                s.phase = (s.phase + passed * (.12 + .5 * strength(s.rate))) % 1
        if now - self.moved < GLIDE + .1:
            self.place(now)
            self.update()
        else:
            self.update(self.middle())   # only what moves, so that the desktop has little to draw

    # Drawing

    def sides(self):
        """Where the strands begin and end."""
        w = self.width()
        return min(190, w * .27), w - min(240, w * .33)

    def middle(self):
        a, b = self.sides()
        return QRect(round(a) - SPARK, 0, round(b - a) + 2 * SPARK, self.height())

    def color(self, way):
        return QColor(self.palette().color(Role.Highlight) if way == 0 else ui.blend(.6))

    def path(self, s, shift=0.0):
        a, b = self.sides()
        y, z, third = s.ends[0] + shift, s.ends[1] + shift, (b - a) / 3
        path = QPainterPath(QPointF(a, y))
        path.cubicTo(QPointF(a + third, y), QPointF(b - third, z), QPointF(b, z))
        return path

    def spark(self, way):
        """A dot of light."""
        if way not in self.sparks:
            ratio, r = self.devicePixelRatioF(), SPARK
            pixmap = QPixmap(round(2 * r * ratio), round(2 * r * ratio))
            pixmap.setDevicePixelRatio(ratio)
            pixmap.fill(Qt.GlobalColor.transparent)
            glow = QRadialGradient(QPointF(r, r), r)
            for at, alpha in ((0, 1), (.27, 1), (.38, .35), (1, 0)):
                color = self.color(way)
                color.setAlphaF(alpha)
                glow.setColorAt(at, color)
            p = QPainter(pixmap)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow)
            p.drawEllipse(QPointF(r, r), r, r)
            p.end()
            self.sparks[way] = pixmap
        return self.sparks[way]

    def paintEvent(self, _event):
        ratio = self.devicePixelRatioF()
        if self.scene is None or self.scene.deviceIndependentSize().toSize() != self.size():
            self.scene = QPixmap(self.size() * ratio)
            self.scene.setDevicePixelRatio(ratio)
            self.scene.fill(Qt.GlobalColor.transparent)
            p = QPainter(self.scene)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.paint_scene(p)
            p.end()
        p = QPainter(self)
        p.drawPixmap(0, 0, self.scene)
        if not self.clock.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)   # without it the dots jump from pixel to pixel
        a, b = self.sides()
        for s in self.strands.values():
            if not s.rate or not self.lit(s):
                continue
            spark, dots = self.spark(s.way), 1 + round(6 * strength(s.rate))
            for i in range(dots):
                t = (s.phase + i / dots) % 1
                t = 1 - t if s.way == 0 else t   # what is received comes from the right
                y = s.ends[0] + (s.ends[1] - s.ends[0]) * t * t * (3 - 2 * t)
                p.drawPixmap(QPointF(a + (b - a) * t - SPARK, y - SPARK), spark)

    def paint_scene(self, p):
        if not self.strands:
            p.setPen(self.palette().color(Role.PlaceholderText))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Nothing talks to the network at the moment")
            return
        a, b = self.sides()
        for s in sorted(self.strands.values(), key=lambda s: s.width, reverse=True):
            color = self.color(s.way)
            color.setAlphaF((.34 if s.rate else .14) * (1 if self.lit(s) else .3))
            p.setPen(QPen(color, max(1.0, s.width - 1), Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawPath(self.path(s))
        for side, nodes in enumerate(self.nodes):
            for n in nodes.values():
                lit = any(self.lit(s) for k, s in self.strands.items() if k[side] == n.key)
                self.paint_node(p, n, side, a if side == 0 else b, 1 if lit else .4)

    def paint_node(self, p, n, side, x, opacity):
        p.setOpacity(opacity)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.palette().color(Role.Highlight))
        p.drawRect(QRectF(x - 4 if side == 0 else x + 1, n.y - max(8.0, n.stack) / 2 - 1, 3, max(8.0, n.stack) + 2))
        area = QRectF(4, n.y - ROW / 2, x - 16, ROW) if side == 0 else QRectF(x + 12, n.y - ROW / 2, self.width() - x - 14, ROW)
        if side == 0 and n.key != MORE:
            ui.program_icon(n.icon).paint(p, QRect(4, round(n.y) - 12, 24, 24))
        if side == 0:
            area.setLeft(area.left() + 32)
        for text, kind, role, top in ((n.title, "strong", Role.WindowText, True), (n.note, "note", Role.PlaceholderText, False)):
            p.setFont(ui.font(kind))
            m = p.fontMetrics()
            p.setPen(ui.warning() if n.warn and not top else self.palette().color(role))
            shown = m.elidedText(text, Qt.TextElideMode.ElideMiddle if side and top else Qt.TextElideMode.ElideRight, int(area.width()))
            y = n.y - 1 - m.descent() if top else n.y + 1 + m.ascent()
            p.drawText(QPointF(area.left(), y if n.note else n.y + m.ascent() / 2 - 1), shown)
        p.setOpacity(1)

    # The pointer

    def under(self, spot):
        """The program, the computer, or both ends of the strand at a place in the picture."""
        a, b = self.sides()
        if a <= spot.x() <= b:
            t = (spot.x() - a) / (b - a)
            near = [(abs(s.ends[0] + (s.ends[1] - s.ends[0]) * t * t * (3 - 2 * t) - spot.y()) - s.width / 2, k) for k, s in self.strands.items()]
            distance, key = min(near, default=(99, None))
            return key[:2] if distance < 5 else None
        side = int(spot.x() > b)
        for key, n in self.nodes[side].items():
            if abs(n.y - spot.y()) < ROW / 2:
                return (key, None) if side == 0 else (None, key)
        return None

    def mouseMoveEvent(self, event):
        found = self.under(event.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if found and MORE not in found else Qt.CursorShape.ArrowCursor)
        if not found or found[0] is None and found[1] is None:
            QToolTip.hideText()
            return
        mine = [(k, s) for k, s in self.strands.items() if all(f is None or f == k[i] for i, f in enumerate(found))]
        names = [self.nodes[i][f] for i, f in enumerate(found) if f is not None]
        rates = [sum(s.rate for k, s in mine if k[2] == way) for way in (0, 1)]
        title = " and ".join(f"{n.title} {n.note}" if n.key == MORE else n.title for n in names)
        text = html.escape(f"{title}\n{size(rates[0], '/s')} received, {size(rates[1], '/s')} sent").replace("\n", "<br>")
        QToolTip.showText(event.globalPosition().toPoint(), f"<p style='white-space:pre'>{text}</p>", self)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            found = self.under(event.position())
            if found is None or MORE not in found:
                self.chosen.emit(*(found or (None, None)))

    def restyle(self):
        self.scene = None
        self.sparks = {}
        self.update()
