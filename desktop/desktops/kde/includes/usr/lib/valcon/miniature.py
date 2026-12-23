"""A small drawing of the desktop. It shows what a theme or a setting does before it is chosen."""
import configparser
import dataclasses

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImageIOHandler, QImageReader, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPixmap

from surface import faint, line_icon

BAR, TITLE, STRIP = 68, 42, 200     # as on a real screen: the side bar, a window's title, the strip that a hidden bar leaves
SEVERITY = ("#DC3C3D", 300), ("#F18A59", 240), ("#FBB315", 330), ("#4C8FD6", 200), ("#8E9BAD", 270)


@dataclasses.dataclass(frozen=True)
class Colors:
    window: QColor
    text: QColor
    muted: QColor
    accent: QColor
    ink: QColor     # on the accent color

    @classmethod
    def now(cls, palette):
        """The colors that the desktop has now."""
        role = QPalette.ColorRole
        return cls(*(palette.color(QPalette.ColorGroup.Active, r) for r in (role.Window, role.WindowText, role.PlaceholderText, role.Highlight, role.HighlightedText)))

    @classmethod
    def of_scheme(cls, scheme):
        """Those of a color scheme, like ValconDark."""
        file = configparser.RawConfigParser(strict=False, delimiters=("=",))
        file.optionxform = str
        file.read(f"/usr/share/color-schemes/{scheme}.colors")
        return cls(*(QColor(*map(int, file[f"Colors:{group}"][key].split(",")[:3])) for group, key in (
            ("Window", "BackgroundNormal"), ("Window", "ForegroundNormal"), ("Window", "ForegroundInactive"),
            ("Selection", "BackgroundNormal"), ("Selection", "ForegroundNormal"))))

APPS = ("world", "terminal-2", "folder", "radar-2", "sparkles", "settings")


@dataclasses.dataclass(frozen=True)
class Desk:
    """What the drawing shows."""
    colors: Colors
    bar: str = "dock"       # its shape and place: dock, full, left or right
    hides: bool = True
    snapped: bool = True
    gap: int = 12
    workspaces: int = 4
    windows: int = 3
    pointer: bool = False   # at the edge, where a hidden bar comes out
    wide: int = 1920        # how many pixels the screen has across; with fewer, everything is larger


def draw(size, scale, desk, wallpaper):
    """The desktop as a picture of this size."""
    picture = QPixmap(size * scale)
    picture.setDevicePixelRatio(scale)
    paint = QPainter(picture)
    paint.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    paint.scale(size.width() / desk.wide, size.width() / desk.wide)
    paint.setPen(Qt.PenStyle.NoPen)
    _Drawing(paint, desk, QRectF(0, 0, desk.wide, desk.wide * size.height() / size.width())).draw(wallpaper)
    paint.end()
    return picture


def theme(name, size, scale=1.):
    """The desktop in one of Valcon's themes, like "dark"."""
    scheme = "Valcon" + name.capitalize()
    return draw(size, scale, Desk(Colors.of_scheme(scheme), hides=False, windows=1, wide=1280),
                QPixmap(f"/usr/share/wallpapers/{scheme}/contents/screenshot.jpg"))


def cover(file, size):
    """A picture from a file that covers this size. Reading it small keeps large photos quick."""
    reader = QImageReader(str(file))
    reader.setAutoTransform(True)
    turned = bool(reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90)
    full = reader.size()
    if full.isValid():
        reader.setScaledSize(full.scaled(size.transposed() if turned else size, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    image = reader.read()
    if image.isNull():
        return QPixmap()
    image = image.scaled(size, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    return QPixmap.fromImage(image.copy((image.width() - size.width()) // 2, (image.height() - size.height()) // 2, size.width(), size.height()))


def icon(paint, name, box, color):
    """A line drawing in a small drawing. It is made in its final size, because it would get blurred on the way."""
    place = paint.transform().mapRect(box)
    if place.width() < 1:
        return
    paint.save()
    paint.resetTransform()
    line_icon(paint, name, place, color)
    paint.restore()


class _Drawing:
    """Draws in the pixels of a real screen. The painter makes them small."""

    def __init__(self, paint, desk, screen):
        self.paint, self.desk, self.colors, self.screen = paint, desk, desk.colors, screen
        self.edge = desk.bar if desk.bar in ("left", "right") else "bottom"

    def draw(self, wallpaper):
        desk, screen = self.desk, self.screen
        self.wallpaper(wallpaper)
        dock = desk.bar == "dock"
        low, wide = BAR * (.95 if dock else .7), 700 if dock else screen.width()      # at the bottom it is flatter
        bar, room = {"left": (QRectF(0, 0, BAR, screen.height()), screen.adjusted(BAR, 0, 0, 0)),
                     "right": (QRectF(screen.width() - BAR, 0, BAR, screen.height()), screen.adjusted(0, 0, -BAR, 0)),
                     "bottom": (QRectF((screen.width() - wide) / 2, screen.height() - low, wide, low - (12 if dock else 0)), screen.adjusted(0, 0, 0, -low))}[self.edge]
        self.arrange(screen if desk.hides else room)     # only a bar that stays takes room from the windows
        if desk.pointer or not desk.hides:
            self.side(bar) if self.edge != "bottom" else self.low(bar, dock)
        else:
            self.strip()
        if desk.pointer:
            self.pointer()

    def wallpaper(self, picture):
        screen = self.screen
        if picture.isNull():
            self.paint.fillRect(screen, self.colors.window)
            return
        ratio = screen.width() / screen.height()        # what doesn't fit is left out at both sides
        wide, high = min(picture.width(), picture.height() * ratio), min(picture.height(), picture.width() / ratio)
        self.paint.drawPixmap(screen, picture, QRectF((picture.width() - wide) / 2, (picture.height() - high) / 2, wide, high))

    def icon(self, name, x, y, size, color):
        icon(self.paint, name, QRectF(x, y, size, size), color)

    def cut(self, box, corner, color):
        """A box without its lower right corner."""
        path = QPainterPath(box.topLeft())
        path.lineTo(box.topRight())
        path.lineTo(box.right(), box.bottom() - corner)
        path.lineTo(box.right() - corner, box.bottom())
        path.lineTo(box.bottomLeft())
        self.paint.fillPath(path, color)

    def lines(self, x, y, *parts, high=8):
        """Bars that stand for words: (width, color, opacity)."""
        for wide, color, strength in parts:
            self.paint.fillRect(QRectF(x, y, wide, high), faint(color, strength))
            x += wide + 12

    # The bar

    def side(self, box):
        colors = self.colors
        self.paint.fillRect(box, colors.window)
        self.paint.fillRect(QRectF(box.right() - 1.5 if self.edge == "left" else box.x(), 0, 1.5, box.height()), faint(colors.text, .16))
        cell = QRectF(box.x(), box.y(), BAR, BAR)
        self.icon("valcon", cell.center().x() - 23, cell.center().y() - 23, 46, colors.accent)
        cell = QRectF(cell.x(), cell.bottom(), BAR, 63)
        for name in ("home", *APPS):
            if cell.bottom() > box.bottom() - 330:
                break
            here = name == "home"
            if here:
                self.cut(cell, 16, colors.accent)
            middle = cell.center().x()
            self.icon(name, middle - 12, cell.y() + 8, 24, colors.ink if here else colors.muted)
            self.lines(middle - 17, cell.y() + 42, (34, colors.ink if here else colors.muted, .9 if here else .55), high=6)
            cell.translate(0, 66)
        self.workspaces(box, True)
        x, y = box.center().x() - 15, box.bottom() - 104        # the clock
        for below in (0, 28):
            self.lines(x, y + below, (30, colors.text, .92), high=18)
        self.lines(x - 5, y + 66, (40, colors.muted, .6), high=6)

    def low(self, box, dock):
        """The bar at the bottom edge, floating or all along it."""
        colors, middle = self.colors, box.center().y()
        if dock:
            shape = QPainterPath()
            shape.addRoundedRect(box, 18, 18)
            self.paint.fillPath(shape, colors.window)
            self.paint.strokePath(shape, QPen(faint(colors.text, .2), 1.5))
        else:
            self.paint.fillRect(box, colors.window)
            self.paint.fillRect(QRectF(0, box.y(), box.width(), 1.5), faint(colors.text, .16))
        x = box.x() + 18
        for name in ("valcon", *APPS):
            size = 42 if name == "valcon" else 32
            self.icon(name, x, middle - size / 2, size, colors.accent if name in ("valcon", "folder") else colors.text)
            x += size + 32
        if not dock:
            self.workspaces(box, False)
        self.lines(box.right() - 92, middle - 9, (64, colors.text, .92), high=18)

    def workspaces(self, box, upright):
        size, step, many = 12, 17, self.desk.workspaces
        across = min(many, 5)
        x = box.center().x() - (across * step - 5) / 2 if upright else box.right() - 340
        y = box.bottom() - 235 if upright else box.center().y() - ((many + across - 1) // across * step - 5) / 2
        for i in range(many):
            self.paint.fillRect(QRectF(x + i % across * step, y + i // across * step, size, size),
                                faint(self.colors.muted, .5) if i else self.colors.accent)

    def strip(self):
        thick, screen = 5, self.screen
        x, y = (screen.width() - STRIP) / 2, (screen.height() - STRIP) / 2
        self.paint.fillRect({"left": QRectF(0, y, thick, STRIP), "right": QRectF(screen.width() - thick, y, thick, STRIP),
                             "bottom": QRectF(x, screen.height() - thick, STRIP, thick)}[self.edge], self.colors.accent)

    def pointer(self):
        screen, size = self.screen, self.desk.wide / 18
        x, y = {"left": (8, screen.height() * .55), "right": (screen.width() - size * .75, screen.height() * .55),
                "bottom": (screen.width() * .55, screen.height() - size * 1.1)}[self.edge]
        shape = QPainterPath(QPointF(x, y))
        for across, down in ((0, 1), (.24, .77), (.41, 1.12), (.56, 1.05), (.39, .71), (.7, .71)):
            shape.lineTo(x + across * size, y + down * size)
        shape.closeSubpath()
        self.paint.setPen(QPen(QColor("#101214"), size * .07, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        self.paint.setBrush(QColor("white"))
        self.paint.drawPath(shape)

    # What is on the screen

    def arrange(self, room):
        wide, high, many = room.width(), room.height(), self.desk.windows

        def part(x, y, w, h):
            return QRectF(room.x() + wide * x, room.y() + high * y, wide * w, high * h)

        if many < 2:
            self.home(room)
            if many:
                self.terminal(part(.055, .41, .47, .52))
        elif self.desk.snapped:
            gap = self.desk.gap
            half, low = (wide - 3 * gap) / 2, (high - 3 * gap) / 2
            right = room.x() + half + 2 * gap
            self.terminal(QRectF(room.x() + gap, room.y() + gap, half, high - 2 * gap))
            if many == 2:
                self.graph(QRectF(right, room.y() + gap, half, high - 2 * gap))
            else:
                self.findings(QRectF(right, room.y() + gap, half, low))
                self.graph(QRectF(right, room.y() + low + 2 * gap, half, low))
        else:
            self.graph(part(.47, .10, .44, .48))
            if many > 2:
                self.findings(part(.40, .44, .42, .46))
            self.terminal(part(.09, .22, .46, .56))

    def home(self, room):
        """The empty desktop: the clock, and the field that finds everything."""
        colors, paint = self.colors, self.paint
        x, y, wide = room.x() + 70, room.y() + 70, room.width() * .42
        font = QFont()
        font.setPixelSize(150)
        font.setWeight(QFont.Weight.Light)
        paint.setFont(font)
        paint.setPen(colors.text)
        paint.drawText(QPointF(x - 8, y + 114), "20:29")
        paint.setPen(Qt.PenStyle.NoPen)
        self.lines(x, y + 156, (230, colors.text, .8), high=14)
        field = QRectF(x, room.bottom() - 136, wide, 66)
        paint.fillRect(field, faint(colors.window, .95))
        paint.setPen(QPen(faint(colors.text, .3), 2))
        paint.drawRect(field)
        paint.setPen(Qt.PenStyle.NoPen)
        self.icon("search", field.x() + 22, field.y() + 19, 28, colors.accent)
        self.lines(field.x() + 72, field.y() + 29, (field.width() * .5, colors.muted, .8))

    def window(self, box, icon, front=False):
        """An empty window. Returns the place for what is in it."""
        colors, paint = self.colors, self.paint
        paint.fillRect(box, colors.window)
        paint.fillRect(QRectF(box.x(), box.y(), box.width(), TITLE), faint(colors.text, .035))
        wide = min(180, box.width() * .4)
        tab = QPainterPath(box.topLeft())
        tab.lineTo(box.x() + wide, box.y())
        tab.lineTo(box.x() + wide + 22, box.y() + TITLE)
        tab.lineTo(box.x(), box.y() + TITLE)
        paint.fillPath(tab, colors.accent if front else faint(colors.text, .09))
        ink = colors.ink if front else colors.text
        self.icon(icon, box.x() + 16, box.y() + 11, 20, ink)
        self.lines(box.x() + 46, box.y() + 18, (wide - 70, ink, .8 if front else .6), high=7)
        for i in range(3):
            paint.fillRect(QRectF(box.right() - 26 - i * 34, box.y() + 16, 10, 10), faint(colors.text, .5))
        paint.setBrush(Qt.BrushStyle.NoBrush)
        paint.setPen(QPen(colors.accent if front else faint(colors.text, .2), max(1.5, 1 / paint.transform().m11())))
        paint.drawRect(box)
        paint.setPen(Qt.PenStyle.NoPen)
        inside = box.adjusted(22, TITLE + 22, -22, -22)
        paint.save()
        paint.setClipRect(inside)
        return inside

    def terminal(self, box):
        colors, inside = self.colors, self.window(box, "terminal-2", front=True)
        x, y = inside.x(), inside.y()
        self.icon("valcon", x, y - 4, 96, colors.accent)
        self.paint.fillRect(QRectF(x + 116, y + 2, 2.5, 84), colors.accent)
        for i, (wide, strength) in enumerate(((190, .95), (150, .6), (170, .6))):
            self.lines(x + 138, y + 10 + i * 28, (wide, colors.text, strength))
        for i, said in enumerate(((90, 70, 130), (), (260,), (180, 60), (220, 90), ())):
            y = inside.y() + 120 + i * 34
            if y > inside.bottom() - 20:
                break
            if len(said) in (1, 2):         # what a command wrote
                self.lines(x, y, *((wide, colors.muted if k else colors.text, .55) for k, wide in enumerate(said)))
            else:                           # a prompt, and the command after it
                self.paint.fillRect(QRectF(x, y - 8, 84, 24), colors.accent)
                self.lines(x + 100, y, *((wide, colors.text, .9) for wide in said or (12,)), high=8 if said else 10)
        self.paint.restore()

    def findings(self, box):
        colors, inside = self.colors, self.window(box, "radar-2")
        self.lines(inside.x(), inside.y(), (170, colors.text, .9), high=14)
        for i, (color, wide) in enumerate(SEVERITY):
            row = QRectF(inside.x(), inside.y() + 36 + i * 52, inside.width(), 44)
            self.paint.fillRect(row, faint(colors.text, .045))
            self.paint.fillRect(QRectF(row.x(), row.y(), 4, row.height()), QColor(color))
            self.paint.fillRect(QRectF(row.x() + 20, row.y() + 13, 62, 18), QColor(color))
            self.lines(row.x() + 100, row.y() + 18, (wide, colors.text, .6))
        self.paint.restore()

    def graph(self, box):
        colors, inside, paint = self.colors, self.window(box, "activity"), self.paint
        self.lines(inside.x(), inside.y(), (120, colors.text, .9), high=14)
        top = inside.y() + 40
        high = min(inside.bottom() - top, inside.width() * .5)
        for i in range(4):
            paint.fillRect(QRectF(inside.x(), top + high * i / 3, inside.width(), 1.5), faint(colors.text, .12))
        values = .2, .32, .25, .5, .42, .7, .55, .82, .6, .74, .5, .66, .9, .72
        line = QPainterPath(QPointF(inside.x(), top + high * (1 - values[0])))
        for i, value in enumerate(values[1:], 1):
            line.lineTo(inside.x() + inside.width() * i / (len(values) - 1), top + high * (1 - value))
        below = QPainterPath(line)
        below.lineTo(inside.right(), top + high)
        below.lineTo(inside.x(), top + high)
        fade = QLinearGradient(0, top, 0, top + high)
        fade.setColorAt(0, faint(colors.accent, .35))
        fade.setColorAt(1, faint(colors.accent, .02))
        paint.fillPath(below, fade)
        paint.setPen(QPen(colors.accent, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        paint.drawPath(line)
        paint.setPen(Qt.PenStyle.NoPen)
        paint.restore()
