"""What Valcon's windows are made of: lit cards, tiles, buttons, switches and pictures of light.

Colors come from the desktop's palette, so every theme and accent color works. Nothing here moves
while nobody touches it, and nothing needs 3D graphics.
"""
import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontMetrics, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPalette, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QSizePolicy, QWidget

LIGHT = "/usr/share/valcon/light/"
LINES = "/usr/share/valcon/lines/"
CARD, CARD_CUT = 14, 22             # how round a card's corners are, and how much its last one is cut
SMALL, SMALL_CUT = 9, 11            # the same for buttons and other small parts
Role = QPalette.ColorRole


def mix(a, b, part):
    """part of color b over color a."""
    return QColor.fromRgbF(*(x + (y - x) * part for x, y in zip(a.getRgbF()[:3], b.getRgbF()[:3])))


def faint(color, opacity):
    color = QColor(color)
    color.setAlphaF(opacity)
    return color


class Tones:
    """The colors of a window, all made from its palette."""

    def __init__(self, widget):
        colors = widget.palette()
        self.window, self.text = colors.color(Role.Window), colors.color(Role.WindowText)
        self.accent, self.ink = colors.color(Role.Highlight), colors.color(Role.HighlightedText)
        self.dark = self.window.lightness() < 128
        self.loud = mix(self.text, QColor("white" if self.dark else "black"), .55)     # for large words
        self.soft = mix(self.window, self.text, .68)
        self.quiet = mix(self.window, self.text, .52)
        paper = colors.color(Role.Base)
        self.top = self.over(.062) if self.dark else paper
        self.bottom = self.over(.026) if self.dark else mix(paper, self.window, .3)
        self.edge = self.over(.115 if self.dark else .14)
        self.shine = self.over(.26) if self.dark else paper      # where light falls on an upper edge

    def over(self, part):
        """The text's color at this strength over the window's."""
        return mix(self.window, self.text, part)


def outline(box, radius=CARD, cut=CARD_CUT):
    """A rectangle with round corners and one cut corner, Valcon's sign, at the lower right."""
    left, top, right, bottom = box.left(), box.top(), box.right(), box.bottom()
    path = QPainterPath(QPointF(left + radius, top))
    path.lineTo(right - radius, top)
    path.quadTo(right, top, right, top + radius)
    if cut:
        soft = cut * .24        # the two bends of the cut are not sharp either
        path.lineTo(right, bottom - cut - soft)
        path.quadTo(right, bottom - cut, right - soft * .72, bottom - cut + soft * .72)
        path.lineTo(right - cut + soft * .72, bottom - soft * .72)
        path.quadTo(right - cut, bottom, right - cut - soft, bottom)
    else:
        path.lineTo(right, bottom - radius)
        path.quadTo(right, bottom, right - radius, bottom)
    path.lineTo(left + radius, bottom)
    path.quadTo(left, bottom, left, bottom - radius)
    path.lineTo(left, top + radius)
    path.quadTo(left, top, left + radius, top)
    return path


def sheet(paint, box, tones, radius=CARD, cut=CARD_CUT, lift=0., warm=0., focus=False):
    """A lit card. lift makes it brighter, as under the pointer. warm lets the accent color shine from its top."""
    box = QRectF(box).adjusted(.5, .5, -.5, -.5)
    path = outline(box, radius, cut)
    paint.setRenderHint(QPainter.RenderHint.Antialiasing)
    fill = QLinearGradient(box.topLeft(), box.bottomLeft())
    fill.setColorAt(0, mix(mix(tones.top, tones.text, lift), tones.accent, warm))
    fill.setColorAt(1, mix(mix(tones.bottom, tones.text, lift), tones.accent, warm * .35))
    paint.fillPath(path, fill)
    line = QLinearGradient(box.topLeft(), box.bottomLeft())
    reach = min(1., 26 / max(box.height(), 1))
    line.setColorAt(0, mix(tones.shine, tones.accent, min(1, warm * 4)))
    line.setColorAt(reach, mix(tones.edge, tones.accent, min(1, warm * 2.4)))
    line.setColorAt(1, mix(tones.edge, tones.accent, min(1, warm * 1.6)))
    paint.setBrush(Qt.BrushStyle.NoBrush)
    paint.setPen(QPen(tones.accent if focus else line, 1))
    paint.drawPath(path)


_light = {}


def light(name, tones, height, scale=1.):
    """A picture of light in the accent color. Its file holds only how bright each point is."""
    key = name, tones.accent.rgb(), tones.dark, height, scale
    if key not in _light:
        picture = QImage(LIGHT + name + ".webp").convertToFormat(QImage.Format.Format_Grayscale8)
        if picture.isNull():
            return QPixmap()
        shades = QImage(picture.constBits(), picture.width(), picture.height(), picture.bytesPerLine(), QImage.Format.Format_Indexed8)
        hot = QColor("#FFF4DC") if tones.dark else mix(tones.accent, tones.text, .35)
        table = []
        for i in range(256):
            part = i / 255
            table.append(faint(mix(tones.accent, hot, max(0., (part - .60) / .40) ** 1.3), min(1., part * 1.06)).rgba())
        shades.setColorTable(table)
        ready = shades.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        ready = ready.scaledToHeight(round(height * scale), Qt.TransformationMode.SmoothTransformation)
        ready.setDevicePixelRatio(scale)
        _light[key] = QPixmap.fromImage(ready)
    return _light[key]


_lines = {}


def line_icon(paint, name, box, color):
    """One of Valcon's line drawings, in any color."""
    size, scale = QSize(round(box.width()), round(box.height())), paint.device().devicePixelRatioF()
    key = name, size.width(), color.rgba(), scale
    if key not in _lines:
        file = f"{LINES}{name}.line.svg"
        # Names without a drawing of their own are looked up in the icon theme.
        picture = (QIcon(file) if os.path.exists(file) else QIcon.fromTheme(name)).pixmap(size, scale)
        tint = QPainter(picture)
        tint.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        tint.fillRect(picture.rect(), color)
        tint.end()
        _lines[key] = picture
    paint.drawPixmap(box.topLeft(), _lines[key])


def sized(factor, weight=None):
    font = QFont(QApplication.font())
    font.setPointSizeF(font.pointSizeF() * factor)
    if weight:
        font.setWeight(QFont.Weight(weight))
    return font


def words(text="", factor=1., weight=None, tone="text", wrap=True):
    """A label. Names of networks, devices and files come from outside, so nothing is read as HTML."""
    label = Words(tone)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(text)
    label.setWordWrap(wrap)
    if factor != 1 or weight:
        label.setFont(sized(factor, weight))
    return label


class Words(QLabel):
    """A label that takes its color from the window's tones, also after a change of theme."""

    def __init__(self, tone):
        super().__init__()
        self.tone = tone
        self.recolor()

    def recolor(self):
        color = getattr(Tones(QApplication.instance()), self.tone)
        colors = self.palette()
        if colors.color(Role.WindowText) != color:
            colors.setColor(Role.WindowText, color)
            self.setPalette(colors)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == event.Type.ApplicationPaletteChange:
            self.recolor()


class Button(QAbstractButton):
    """A button. The main one of a window is filled with the accent color, and the card below it glows."""

    def __init__(self, text, action=None, icon="", main=False):
        super().__init__()
        self.setText(text)
        self.icon_name, self.main = icon, main
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFont(sized(1, 600 if main else 500))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        if action:
            self.clicked.connect(lambda: action())

    def sizeHint(self):
        measure = QFontMetrics(self.font())
        return QSize(measure.horizontalAdvance(self.text()) + 38 + (24 if self.icon_name else 0), 38)

    def paintEvent(self, _event):
        paint = QPainter(self)
        tones = Tones(self)
        paint.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            paint.setOpacity(.42)
        box = QRectF(self.rect())
        lift = -.10 if self.isDown() else .08 if self.underMouse() else 0
        if self.main:
            path = outline(box, SMALL, SMALL_CUT)
            fill = QLinearGradient(box.topLeft(), box.bottomLeft())
            fill.setColorAt(0, mix(tones.accent, QColor("white"), .20 + max(lift, 0)))
            fill.setColorAt(1, mix(tones.accent, QColor("black" if lift < 0 else "white"), abs(lift)))
            paint.fillPath(path, fill)
            ink = tones.ink
        else:
            sheet(paint, box, tones, SMALL, SMALL_CUT, .045 + max(lift, -.03) * .6)
            ink = tones.loud
        if self.hasFocus():
            paint.setPen(QPen(tones.loud if self.main else tones.accent, 1.5))
            paint.setBrush(Qt.BrushStyle.NoBrush)
            paint.drawPath(outline(box.adjusted(1.5, 1.5, -1.5, -1.5), SMALL - 1, SMALL_CUT))
        if self.icon_name:
            line_icon(paint, self.icon_name, QRectF(box.left() + 14, box.center().y() - 9, 18, 18), ink)
            box.setLeft(box.left() + 24)
        paint.setPen(ink)
        paint.setFont(self.font())
        paint.drawText(box, Qt.AlignmentFlag.AlignCenter, self.text())


class Tag(QLabel):
    """A few words in a small frame, in the accent color."""

    def __init__(self, text):
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFont(sized(.82, 600))
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(QFontMetrics(self.font()).horizontalAdvance(self.text()) + 24, 25)

    def paintEvent(self, _event):
        paint = QPainter(self)
        tones = Tones(self)
        paint.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = outline(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 8, 8)
        paint.fillPath(path, faint(tones.accent, .15))
        paint.setPen(QPen(faint(tones.accent, .55), 1))
        paint.drawPath(path)
        paint.setPen(tones.accent if tones.dark else mix(tones.accent, tones.text, .45))
        paint.setFont(self.font())
        paint.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


class Hero(QWidget):
    """The large card at the top of a window, with a picture of light at its right."""

    def __init__(self, picture, height=264):
        super().__init__()
        self.picture = picture
        self.setMinimumHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _event):
        paint = QPainter(self)
        tones = Tones(self)
        box = QRectF(self.rect())
        sheet(paint, box, tones, CARD + 4, CARD_CUT + 10)
        picture = light(self.picture, tones, self.height(), self.devicePixelRatioF())
        if not picture.isNull():
            wide = picture.width() / picture.devicePixelRatio()
            paint.save()
            paint.setClipPath(outline(box.adjusted(1, 1, -1, -1), CARD + 3, CARD_CUT + 10))
            if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
                paint.scale(-1, 1)
                paint.translate(-box.width(), 0)
            paint.setOpacity(1 if tones.dark else .8)
            paint.drawPixmap(QPointF(box.right() - wide, 0), picture)
            paint.restore()
        for button in self.findChildren(Button):
            if button.main and button.isEnabled() and tones.dark:   # the light it throws on the card
                place = QRectF(button.geometry())
                for k in range(9, 0, -1):
                    paint.fillPath(outline(place.adjusted(-k, -k + 2, k, k + 2), SMALL + k, SMALL_CUT), faint(tones.accent, .020))


class Tile(QAbstractButton):
    """A card that opens something: a drawing, a name and what there is to know about it."""

    def __init__(self, icon, title, action=None):
        super().__init__()
        self.icon_name, self.title, self.state, self.alarm = icon, title, "", False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(title)
        self.setMinimumSize(150, 108)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.big, self.small = sized(1.02, 600), sized(.88)
        if action:
            self.clicked.connect(lambda: action())

    def sizeHint(self):
        return QSize(190, 108)

    def say(self, state, alarm=False):
        self.state, self.alarm = state, alarm
        self.setAccessibleDescription(state)
        self.setToolTip(state)
        self.update()

    def paintEvent(self, _event):
        paint = QPainter(self)
        tones = Tones(self)
        box = QRectF(self.rect())
        sheet(paint, box, tones, lift=.035 if self.underMouse() else 0, warm=.10 if self.alarm else 0, focus=self.hasFocus())
        badge(paint, QRectF(16, 15, 34, 34), self.icon_name, tones, self.alarm)
        inside = box.adjusted(16, 0, -14, -13)
        paint.setFont(self.small)
        paint.setPen(tones.quiet)
        measure = QFontMetrics(self.big)
        paint.drawText(inside.adjusted(0, 0, 0, -measure.height() - 1), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, self.title)
        paint.setFont(self.big)
        paint.setPen(tones.loud)
        paint.drawText(inside, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft,
                       measure.elidedText(self.state, Qt.TextElideMode.ElideRight, round(inside.width())))


def badge(paint, box, icon, tones, on=False, size=19):
    """A drawing on a small square of its own. on fills the square with the accent color."""
    paint.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = outline(box, 9, 9)
    if on:
        fill = QLinearGradient(box.topLeft(), box.bottomLeft())
        fill.setColorAt(0, mix(tones.accent, QColor("white"), .18))
        fill.setColorAt(1, tones.accent)
        paint.fillPath(path, fill)
    else:
        paint.fillPath(path, faint(tones.accent, .13 if tones.dark else .16))
    line_icon(paint, icon, QRectF(round(box.center().x() - size / 2), round(box.center().y() - size / 2), size, size),
              tones.ink if on else tones.accent if tones.dark else mix(tones.accent, tones.text, .45))


class Toggle(QAbstractButton):
    """A tile that turns something on and off, and shows it by its color."""
    chosen = Signal(bool)

    def __init__(self, icon, title):
        super().__init__()
        self.icon_name, self.title, self.note = icon, title, ""
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(title)
        self.setMinimumSize(170, 64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.big, self.small = sized(1, 600), sized(.86)
        self.clicked.connect(self.chosen)

    def sizeHint(self):
        return QSize(190, 64)

    def show_value(self, on):
        self.setChecked(bool(on))

    def set_note(self, note):
        self.note = note
        self.setAccessibleDescription(note)
        self.update()

    def paintEvent(self, _event):
        paint = QPainter(self)
        tones = Tones(self)
        if not self.isEnabled():
            paint.setOpacity(.5)
        on = self.isChecked()
        box = QRectF(self.rect())
        sheet(paint, box, tones, lift=.035 if self.underMouse() else 0, warm=.16 if on else 0, focus=self.hasFocus())
        badge(paint, QRectF(14, box.center().y() - 17, 34, 34), self.icon_name, tones, on)
        inside = box.adjusted(60, 0, -12, 0)
        note = self.note or ("On" if on else "Off")
        measure, small = QFontMetrics(self.big), QFontMetrics(self.small)
        top = round((box.height() - measure.height() - small.height()) / 2)
        paint.setFont(self.big)
        paint.setPen(tones.loud)
        paint.drawText(inside.adjusted(0, top, 0, 0), Qt.AlignmentFlag.AlignTop, measure.elidedText(self.title, Qt.TextElideMode.ElideRight, round(inside.width())))
        paint.setFont(self.small)
        paint.setPen(tones.soft if on else tones.quiet)
        paint.drawText(inside.adjusted(0, top + measure.height(), 0, 0), Qt.AlignmentFlag.AlignTop,
                       small.elidedText(note, Qt.TextElideMode.ElideRight, round(inside.width())))
