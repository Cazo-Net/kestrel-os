"""A small drawing of the desktop. It shows what a theme or a setting does before it is chosen."""
import configparser
import dataclasses

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImageIOHandler, QImageReader, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPixmap

from surface import faint, line_icon

BAR, GAP, TITLE = 60, 12, 42     # as on a real screen: the bar, the space around it, a window's title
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



@dataclasses.dataclass(frozen=True)
class Desk:
    """What the drawing shows."""
    colors: Colors
    dock: str = "bottom"    # the edge of the bar: bottom, left or right
    dock_hides: bool = False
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


def theme(details, size, scale=1.):
    """The desktop in one of Valcon's themes, as valcon-desktop's themes() describes it."""
    return draw(size, scale, Desk(Colors.of_scheme(details["scheme"]), windows=1, wide=1280),
                QPixmap(f"/usr/share/wallpapers/{details['wallpaper']}/contents/screenshot.jpg"))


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

    def draw(self, wallpaper):
        desk, screen = self.desk, self.screen
        self.wallpaper(wallpaper)
        room = QRectF(screen)
        if desk.windows < 2 or not desk.dock_hides:     # only what stays takes room from the windows
            room.adjust(*{"bottom": (0, 0, 0, -BAR - GAP), "left": (BAR + GAP, 0, 0, 0), "right": (0, 0, -BAR - GAP, 0)}[desk.dock])
        self.arrange(room)
        if not desk.dock_hides or desk.pointer:
            self.bar()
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

    def lines(self, x, y, *parts, high=8):
        """Bars that stand for words: (width, color, opacity)."""
        for wide, color, strength in parts:
            self.paint.fillRect(QRectF(x, y, wide, high), faint(color, strength))
            x += wide + 12

    # The bar

    def piece(self, long, at):
        """One of the three pieces of the bar: at its beginning (0), middle (.5) or end (1)."""
        wide, high, edge = self.screen.width(), self.screen.height(), self.desk.dock
        if edge == "bottom":
            box = QRectF(GAP + (wide - long - 2 * GAP) * at, high - BAR - GAP, long, BAR)
        else:
            box = QRectF(GAP if edge == "left" else wide - BAR - GAP, GAP + (high - long - 2 * GAP) * at, BAR, long)
        self.round(box, 16, self.colors.window, faint(self.colors.text, .2))
        return box

    def bar(self):
        """The falcon and the applications, the clock, and the status icons."""
        upright, colors, apps = self.desk.dock != "bottom", self.colors, (self.globe, self.prompt, self.folder, self.radar, self.sliders)

        def places(box, cell, count):
            for i in range(count):
                along = 6 + cell * (i + .5)
                yield QPointF(box.center().x(), box.y() + along) if upright else QPointF(box.x() + along, box.center().y())

        at, *others = places(self.piece(60 * (len(apps) + 1) + 12, 0), 60, len(apps) + 1)
        self.icon("falcon", at.x() - 18, at.y() - 18, 36, QColor("#FF9A1F") if colors.window.lightnessF() < .5 else colors.accent)
        for draw, at in zip(apps, others):
            draw(at)
        middle = self.piece(90 if upright else 180, .5).center()
        self.lines(middle.x() - 22, middle.y() - 13, (44, colors.text, .9), high=9)
        self.lines(middle.x() - (20 if upright else 50), middle.y() + 5, (40 if upright else 100, colors.muted, .9), high=6)
        for name, at in zip(("shield-check", "bell", "wifi", "volume", "power"), places(self.piece(5 * 40 + 12, 1), 40, 5)):
            self.icon(name, at.x() - 11, at.y() - 11, 22, faint(colors.text, .9))

    def round(self, box, radius, color, line=None):
        shape = QPainterPath()
        shape.addRoundedRect(box, radius, radius)
        self.paint.fillPath(shape, color)
        if line:
            self.paint.strokePath(shape, QPen(line, 1.5))

    def tile(self, at, *drawings):
        """An application's icon, as in icons/apps.py: drawings in two colors on a dark tile."""
        self.round(QRectF(at.x() - 20, at.y() - 20, 40, 40), 9, QColor("#36312C"), QColor(255, 255, 255, 36))
        for name, color in drawings:
            self.icon(name, at.x() - 14, at.y() - 14, 28, QColor(color))

    def globe(self, at):
        self.round(QRectF(at.x() - 20, at.y() - 20, 40, 40), 20, QColor("#FF6A2B"))
        self.round(QRectF(at.x() - 11, at.y() - 9, 22, 22), 11, QColor("#7542E5"))

    def prompt(self, at):
        self.tile(at, ("terminal-2", "#EFE8DE"))

    def folder(self, at):
        self.tile(at)
        self.round(QRectF(at.x() - 13, at.y() - 11, 13, 9), 3, QColor("#D6A56A"))
        self.round(QRectF(at.x() - 13, at.y() - 6, 26, 17), 3, QColor("#EFE8DE"))

    def radar(self, at):
        self.tile(at, ("radar-2", "#D6A56A"))

    def sliders(self, at):
        self.tile(at, ("settings", "#EFE8DE"))

    def pointer(self):
        screen, size = self.screen, self.desk.wide / 18
        x, y = {
            "left": (8, screen.height() * .3), "right": (screen.width() - size * .75, screen.height() * .3),
            "bottom": (screen.width() * .22, screen.height() - size * 1.1)}[self.desk.dock]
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
            if many:
                self.terminal(part(.055, .1, .5, .72))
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

    def window(self, box, icon, front=False):
        """An empty window. Returns the place for what is in it."""
        colors, paint = self.colors, self.paint
        self.round(box, 14, colors.window)
        head = QPainterPath()
        head.addRoundedRect(box, 14, 14)
        paint.save()
        paint.setClipPath(head, Qt.ClipOperation.IntersectClip)
        paint.fillRect(QRectF(box.x(), box.y(), box.width(), TITLE), faint(colors.text, .06))
        if front:       # the light that marks the active window
            wide = box.width() * .5
            light = QLinearGradient(box.center().x() - wide / 2, 0, box.center().x() + wide / 2, 0)
            for place, strength in ((0, 0), (.5, 1), (1, 0)):
                light.setColorAt(place, faint(colors.accent, strength))
            paint.fillRect(QRectF(box.center().x() - wide / 2, box.y(), wide, 5), light)
        paint.restore()
        self.icon(icon, box.x() + 16, box.y() + 11, 20, colors.accent if front else colors.text)
        self.lines(box.center().x() - 55, box.y() + 18, (110, colors.text, .8 if front else .5), high=7)
        for i in range(3):
            self.round(QRectF(box.right() - 30 - i * 32, box.y() + 16, 10, 10), 5, faint(colors.text, .5))
        paint.strokePath(head, QPen(faint(colors.text, .32 if front else .2), max(1.5, 1 / paint.transform().m11())))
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
