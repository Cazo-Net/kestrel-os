"""Small shared widgets of Valcon Recon, made from the parts that all of Valcon's windows share."""
import math

from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QLinearGradient, QPainter, QPixmap, QRadialGradient, QTextOption
from PySide6.QtWidgets import QFrame, QPlainTextEdit, QStyle, QWidget

from valcon_apps import ui
from valcon_apps.ui import SEVERITY, surface    # a severity is always shown with its word or first letter too, never by its color alone

KINDS = {"": (1, None, "text"), "big": (1.9, 600, "loud"), "heading": (1.25, 600, "loud"), "strong": (1, 600, "loud"), "muted": (1, None, "soft"),
         "small": (.88, None, "quiet")}


def label(text="", kind="", selectable=False):
    """Text from tools is untrusted, so labels never read it as HTML."""
    factor, weight, tone = KINDS[kind]
    w = surface.words(text, factor, weight, tone)
    if selectable:
        w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    return w


def card(*parts):
    return ui.Card(*parts, margins=(16, 13, 16, 15), gap=6)


def button(text, action, main=False):
    return ui.button(text, action, main=main)


class Code(QPlainTextEdit):
    """An address or a tool's answer, letter by letter. It breaks anywhere, because an address has no spaces, and shows all of its lines."""

    def __init__(self, text):
        super().__init__(text)
        self.setReadOnly(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        font = ui.font("fixed")
        font.setPointSizeF(font.pointSizeF() * .84)
        self.setFont(font)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTabChangesFocus(True)
        self.viewport().setAutoFillBackground(False)
        self.document().setDocumentMargin(0)
        self.setViewportMargins(12, 9, 12, 9)

    def text(self):
        return self.toPlainText()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        block, high = self.document().begin(), 0
        while block.isValid():      # another script can need higher lines than the font says
            high += self.blockBoundingRect(block).height()
            block = block.next()
        self.setFixedHeight(math.ceil(high) + 20)

    def event(self, event):
        if event.type() == QEvent.Type.Paint:       # of the widget itself. The text is drawn on its viewport, which is smaller.
            paint = QPainter(self)
            paint.setRenderHint(QPainter.RenderHint.Antialiasing)
            paint.fillPath(surface.outline(QRectF(self.rect()), 9, 0), surface.faint(surface.Tones(self).text, .07))
            paint.end()
            return True
        return super().event(event)


class Step(QWidget):
    """One step of a scan: what it has found, and how far it is."""

    def __init__(self, title, tool, does):
        super().__init__()
        self.title, self.tool = title, tool
        self.number, self.note, self.state, self.percent, self.phase = "0", tool, "idle", None, 0.
        self.setToolTip(f"{tool}: {does}")
        self.setMinimumSize(84, 92)
        self.large, self.middle, self.small = surface.sized(1.85, 600), surface.sized(1, 500), surface.sized(.84)
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.move)

    def say(self, number, note, state, percent=None):
        self.number, self.note, self.state, self.percent = str(number), note, state, percent
        self.setAccessibleName(f"{self.title}: {number}. {note}")
        moving = state == "running" and percent is None and self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self)
        if moving and not self.timer.isActive():
            self.timer.start()
        elif not moving:
            self.timer.stop()
        self.update()

    def move(self):
        self.phase = (self.phase + .012) % 1
        self.update(self.track().toAlignedRect().adjusted(0, -2, 0, 2))

    def track(self):
        return QRectF(18, self.height() - 15, self.width() - 36, 3)

    def paintEvent(self, _event):
        paint, tones = QPainter(self), surface.Tones(self)
        running, failed = self.state == "running", self.state == "failed"
        box = QRectF(self.rect())
        if running:
            surface.sheet(paint, box.adjusted(5, 5, -5, -5), tones, 10, 12, warm=.17)
        inside = box.adjusted(18, 10, -14, 0)
        paint.setFont(self.large)
        measure = QFontMetrics(self.large)
        paint.setPen(tones.loud if self.number != "0" or running else tones.quiet)
        paint.drawText(inside, Qt.AlignmentFlag.AlignTop, self.number)
        wide = measure.horizontalAdvance(self.number)
        paint.setFont(self.middle)
        paint.setPen(tones.soft)
        room = inside.adjusted(wide + 9, measure.ascent() - QFontMetrics(self.middle).ascent(), 0, 0)
        paint.drawText(room, Qt.AlignmentFlag.AlignTop, QFontMetrics(self.middle).elidedText(self.title, Qt.TextElideMode.ElideRight, round(room.width())))
        paint.setFont(self.small)
        paint.setPen(ui.warning() if failed else tones.soft if running else tones.quiet)
        note = inside.adjusted(0, measure.height() - 1, 0, 0)
        paint.drawText(note, Qt.AlignmentFlag.AlignTop, QFontMetrics(self.small).elidedText(self.note, Qt.TextElideMode.ElideRight, round(note.width())))
        track = self.track()
        paint.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint.fillPath(surface.outline(track, 1.5, 0), surface.faint(tones.text, .10))
        part = {"done": 1, "running": (self.percent or 0) / 100}.get(self.state, 0)
        if running and self.percent is None:      # nobody knows how long it takes, so a light runs along
            light = QLinearGradient(track.topLeft(), track.topRight())
            middle = -.2 + 1.4 * self.phase
            for at, strength in ((middle - .2, 0), (middle, 1), (middle + .06, 0)):
                if 0 <= at <= 1:
                    light.setColorAt(at, surface.faint(tones.accent, strength))
            paint.fillPath(surface.outline(track, 1.5, 0), light)
        elif part:
            track.setWidth(max(3., track.width() * part))
            paint.fillPath(surface.outline(track, 1.5, 0), surface.faint(tones.accent, 1 if running else .55))


_glows = {}


def glow(paint, at, radius, color, strength=1.):
    """Light around a point. It is made once for each color, because a gradient takes long without 3D graphics."""
    key = QColor(color).rgb()
    if key not in _glows:
        pix = QPixmap(128, 128)
        pix.fill(Qt.GlobalColor.transparent)
        fade = QRadialGradient(64, 64, 64)
        for k in range(9):
            fade.setColorAt(k / 8, surface.faint(QColor(color), (1 - k / 8) ** 2.4))
        p = QPainter(pix)
        p.fillRect(pix.rect(), fade)
        p.end()
        _glows[key] = pix
    paint.save()
    paint.setOpacity(paint.opacity() * strength)
    paint.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    paint.drawPixmap(QRectF(at.x() - radius, at.y() - radius, 2 * radius, 2 * radius), _glows[key], QRectF(0, 0, 128, 128))
    paint.restore()


def mark(severity):
    """A lit point in the color of a severity, for lists."""
    pix = QPixmap(40, 40)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    middle, color = QRectF(pix.rect()).center(), QColor(SEVERITY[severity][0])
    glow(p, middle, 20, color, .8)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawEllipse(middle, 8.5, 8.5)
    p.end()
    return QIcon(pix)
