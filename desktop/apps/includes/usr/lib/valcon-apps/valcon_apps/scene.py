"""The falcon in lines of light, for windows that say one thing at a time.

A Scene paints it behind a column of words and a strip of facts. The falcon is also the progress bar: its
lines light up toward the head. Everything is plain QPainter, so it needs no graphics card. Nothing is
painted while nothing changes, and if the user has turned animations off, everything is in place at once.
"""
import os
import random
import re
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRect, QRectF, QSize, Qt, QVariantAnimation
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics, QImage, QLinearGradient, QPainter, QPainterPath, QPalette, QPolygonF,
                           QTransform)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QScrollArea,
                               QSizePolicy, QStyle, QVBoxLayout, QWidget)

from valcon_apps.awake import Awake
from valcon_apps.job import Job

FALCON = Path("/usr/share/valcon/falcon.txt")
AS_ROOT = "/usr/bin/pkexec"
WIDTH, HEIGHT = 1120, 720  # the window that the sizes below are for; they grow with it
STRIP, EDGE = 132, 44  # the height of the strip, and the space around everything
Align, Policy, Weight, Role = Qt.AlignmentFlag, QSizePolicy.Policy, QFont.Weight, QPalette.ColorRole
SMALLEST = {"giant": .6, "title": .7, "value": .75}  # these stay on one line, and get smaller where it is short
KINDS = {  # size, weight, width, and how strong the color is
    "giant": (92, Weight.ExtraLight, 75, 1),
    "title": (40, Weight.Light, 100, 1),
    "value": (20, Weight.Medium, 100, 1),
    "lead": (17, Weight.Normal, 100, .82),
    "strong": (14, Weight.DemiBold, 100, 1),
    "plain": (14, Weight.Normal, 100, 1),
    "note": (13, Weight.Normal, 100, 0),
}


def tone(name):
    """The colors of the user's theme: ground is the desk behind the windows, and a number is that much text over it."""
    p = QApplication.palette()
    text, window = p.color(Role.WindowText), p.color(Role.Window)
    ground = window.darker(170 if window.lightness() < 128 else 105)
    if name in ("accent", "ink", "quiet", "panel", "ground"):
        return {"accent": p.color(Role.Highlight), "ink": p.color(Role.HighlightedText),
                "quiet": p.color(Role.PlaceholderText), "panel": window, "ground": ground}[name]
    return mix(ground, text, name)


def mix(a, b, share):
    return QColor(*(round(x + (y - x) * share) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def typeface(kind, unit):
    size, weight, width, _ = KINDS[kind]
    font = QFont(QApplication.font())
    font.setPixelSize(max(1, round(size * unit)))
    font.setWeight(weight)
    # Only if the font has a narrow drawing of its own. Squeezed letters look wrong.
    if width < 100 and any("Condensed" in style for style in QFontDatabase.styles(font.family())):
        font.setStretch(width)
    return font


def cut(box, corner, both=False):
    """A box with its lower right corner cut off, or its upper right and lower left ones."""
    left, top, right, foot = box.left(), box.top(), box.right(), box.bottom()
    if both:
        return QPolygonF([QPointF(left, top), QPointF(right - corner, top), QPointF(right, top + corner), QPointF(right, foot),
                          QPointF(left + corner, foot), QPointF(left, foot - corner)])
    return QPolygonF([QPointF(left, top), QPointF(right, top), QPointF(right, foot - corner), QPointF(right - corner, foot),
                      QPointF(left, foot)])


def outline():
    """The falcon of the logo, as a path that is 1736 high and stands on its head. Its file uses only M, m, l, c and z."""
    path, at = QPainterPath(), QPointF()
    path.setFillRule(Qt.FillRule.WindingFill)
    for kind, numbers in re.findall("([Mmlcz])([^Mmlcz]*)", FALCON.read_text()):
        numbers = [float(n) for n in numbers.split()]
        points = [QPointF(x, y) for x, y in zip(numbers[::2], numbers[1::2])]
        if kind == "z":
            path.closeSubpath()
            at = path.currentPosition()
        elif kind == "c":
            for a, b, c in zip(points[::3], points[1::3], points[2::3]):
                path.cubicTo(at + a, at + b, at + c)
                at += c
        elif kind == "l":
            for point in points:
                at += point
                path.lineTo(at)
        else:
            at = points[0] if kind == "M" else at + points[0]
            path.moveTo(at)
    return path


class Scene(QWidget):
    """Black with fine lines, the falcon at the right, a column at the left and a strip at the foot."""
    bird = None  # its outline, which all scenes share

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMinimumSize(880, 580)
        self.unit, self.rows, self.box, self.pictures, self.texts = 1., [], QRect(), {}, []
        self.light, self.wind = Moving(self, 1.), Moving(self, 1.)
        self.top, self.column, self.strip, self.sheet = QWidget(self), QWidget(self), None, None
        self.head, self.words = QHBoxLayout(self.top), QVBoxLayout(self.column)
        for layout in (self.head, self.words):
            layout.setContentsMargins(0, 0, 0, 0)

    def fill(self, *parts, strip=None):
        """Replace what stands in the column, from the top down, and the strip. A number is that much space.
        The first Main button or Field gets the keyboard."""
        self.close_sheet()
        by_keys = getattr(self.focusWidget(), "ringed", False)
        self.setFocus()  # or Qt gives the keyboard to the next part when the one that has it goes
        clear(self.words)
        parts = [Gap(part) if isinstance(part, (int, float)) else part for part in parts]
        for part in parts:
            self.words.addWidget(part, alignment=Align.AlignLeft if isinstance(part, QAbstractButton) else Align(0))
            part.show()  # or it has no place until the next turn of the event loop
        self.words.addStretch(1)
        self.set_strip(strip)
        first = next((part for part in parts if isinstance(part, (Main, Field)) and part.isEnabled()), self)
        first.setFocus(Qt.FocusReason.TabFocusReason if by_keys else Qt.FocusReason.OtherFocusReason)

    def set_strip(self, strip):
        if self.strip and self.strip is not strip:
            self.strip.hide()
            self.strip.deleteLater()
        self.strip = strip
        if strip:
            strip.setParent(self)
            strip.setVisible(not self.sheet)
        self.place()

    def open_sheet(self, title, body):
        """Show more to read over the left of the scene. body is a widget, or a list of texts for Page."""
        self.close_sheet()
        back = self.focusWidget()
        self.sheet = Sheet(self, title, body if isinstance(body, QWidget) else Page(body), back)
        self.place()
        self.column.hide()
        if self.strip:
            self.strip.hide()
        self.sheet.show()
        self.sheet.body.setFocus()

    def close_sheet(self):
        if self.sheet:
            sheet, self.sheet = self.sheet, None
            sheet.hide()
            sheet.deleteLater()
            self.column.show()
            if self.strip:
                self.strip.show()
            if sheet.back:
                sheet.back.setFocus()

    def come(self, _page="", token=""):
        """Come to the front, because the app was started again. See single.py."""
        if token:
            os.environ["XDG_ACTIVATION_TOKEN"] = token  # the desktop's permission for that
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def show_progress(self, share, fast=False):
        """Light this share of the falcon, from 0 to 1. The wind behind it blows when all of it shines."""
        self.light.to(share, 0 if fast else 900)
        self.wind.to(share == 1, 0 if fast else 1400)

    # Places and sizes.

    def showEvent(self, event):
        super().showEvent(event)
        self.place()

    def resizeEvent(self, _event):
        self.unit = max(.8, min(self.width() / WIDTH, self.height() / HEIGHT))
        self.pictures.clear()
        self.place()

    def place(self):
        u, w, h = self.unit, self.width(), self.height()
        for part in self.findChildren(QWidget):
            if hasattr(part, "fit"):
                part.fit(u)
        edge = round(EDGE * u)
        self.top.setGeometry(edge, round(24 * u), w - 2 * edge, round(34 * u))
        self.head.setSpacing(round(28 * u))
        first = round((74 if self.head.count() else 46) * u)
        foot = h - round((STRIP + 2 * EDGE) * u) if self.strip else h - edge
        self.column.setGeometry(edge, first, round(w * .37), foot - first)
        if self.strip:
            self.strip.setGeometry(edge, h - round((STRIP + EDGE) * u), w - 2 * edge, round(STRIP * u))
        if self.sheet:
            self.sheet.setGeometry(0, 0, min(w, max(round(660 * u), round(w * .58))), h)
        if self.isVisible():
            self.make_room()
        self.update()

    def make_room(self):
        """Keep the words off the falcon, and its wind off the words."""
        if not self.pictures:
            self.draw()
        x, width, gap, self.texts = self.column.x(), self.column.width(), 16 * self.unit, []
        for part in [self.words.itemAt(n).widget() for n in range(self.words.count() - 1)]:
            self.words.activate()
            top = self.column.y() + part.y()
            if isinstance(part, Words):
                falcon = min((left for y, _, left, *_ in self.rows if top <= y <= top + part.height()), default=self.width())
                part.keep_within(min(width, round(falcon - gap - x)))
                self.words.activate()
            self.texts.append((top, top + part.height(), x + (part.span() if isinstance(part, Words) else part.width()) + gap))

    # The picture. Its parts are drawn once for each size, and only put together when it is shown.

    def draw(self):
        ratio, u, w, h = self.devicePixelRatioF(), self.unit, self.width(), self.height()
        Scene.bird = Scene.bird or outline()
        self.pitch = pitch = max(5, round(6.7 * u))
        # The bird reaches from above the window down to the strip, and out of the window at the right.
        scale = (h - (STRIP + EDGE - 92) * u) / 1700
        right = max(w + 42 * u, w * .29 + 2374 * scale)
        shape = QTransform.fromTranslate(right, -92 * u).scale(scale, -scale).translate(-2427, -1708).map(Scene.bird)
        whole = shape.boundingRect()
        self.box = box = whole.toAlignedRect() & self.rect()
        size = QSize(round(box.width() * ratio), round(box.height() * ratio))
        mask, lines = blank(size, ratio), blank(size, ratio)
        p = QPainter(mask)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(-box.topLeft())
        p.fillPath(shape, Qt.GlobalColor.white)
        p.end()
        accent, ground = tone("accent"), tone("ground")
        glow = QLinearGradient(whole.topLeft(), whole.bottomRight())
        for at, color in ((0, mix(ground, accent, .38)), (.4, accent), (.68, mix(accent, QColor("white"), .38)), (1, mix(ground, accent, .5))):
            glow.setColorAt(at, color)
        p = QPainter(lines)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(-box.topLeft())
        alpha, dice, middle = mask.convertToFormat(QImage.Format.Format_Alpha8), random.Random(4), whole.center().y()
        self.rows = []
        for y in range(0, box.bottom(), pitch):
            thick = pitch * (.56 - .3 * min(1, abs(y - middle) / whole.height() * 1.7))
            p.fillRect(QRectF(box.left(), y, box.width(), thick), glow)
            row = bytes(alpha.constScanLine(min(size.height() - 1, round((y + thick / 2) * ratio))))[:size.width()]
            if row.strip(b"\0"):
                self.rows.append((y, thick, box.left() + (len(row) - len(row.lstrip(b"\0"))) / ratio,
                                  box.left() + len(row.rstrip(b"\0")) / ratio, dice.random(), dice.random()))
        p.resetTransform()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(0, 0, mask)
        p.end()
        self.pictures = {"lines": lines}

    def painted(self, name, color):
        """The bird in one color. It is only needed while some of its lines are dark."""
        if name not in self.pictures:
            self.pictures[name] = image = QImage(self.pictures["lines"])
            p = QPainter(image)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            p.fillRect(QRect(0, 0, self.box.width() + 1, self.box.height() + 1), color)
            p.end()
        return self.pictures[name]

    def paintEvent(self, event):
        if not self.pictures:
            self.draw()
        light, wind, ratio, u, box = self.light.value, self.wind.value, self.devicePixelRatioF(), self.unit, self.box
        accent, ground = tone("accent"), tone("ground")
        p = QPainter(self)
        p.fillRect(event.rect(), ground)
        for y in range(0, self.height(), self.pitch):
            p.fillRect(QRectF(0, y, self.width(), 1), tone(.055))
        if light < 1:
            p.drawImage(box.topLeft(), self.painted("dark", mix(ground, accent, .17)))
            hot = self.painted("hot", mix(accent, tone(1), .72))
        else:
            self.pictures.pop("dark", None)
            self.pictures.pop("hot", None)

        def copy(image, left, y, right, thick):
            p.drawImage(QRectF(left, y - 1, right - left, thick + 2), image,
                        QRectF((left - box.left()) * ratio, (y - 1 - box.top()) * ratio, (right - left) * ratio, (thick + 2) * ratio))
        for y, thick, left, right, early, luck in self.rows:
            # Each line runs at its own speed, and all of them arrive together.
            part = light + (early - .5) * light * (1 - light) if light < 1 else 1
            end = left + (right - left) * part
            if part > 0:
                copy(self.pictures["lines"], left - 1, y, end, thick)
            if 0 < light < 1:
                copy(hot, max(left, end - 16 * u), y, end, thick)
            if wind and early < .8:
                far = max([left - (30 + 330 * luck ** 3) * u * wind, *(right for top, foot, right in self.texts if top <= y <= foot)])
                fade = QLinearGradient(far, 0, left, 0)
                for at, strength in ((0, 0), (1, .5 * wind)):
                    color = QColor(accent)
                    color.setAlphaF(strength)
                    fade.setColorAt(at, color)
                p.fillRect(QRectF(far, y + thick / 2 - .5 * u, left - far, max(1, .9 * u)), fade)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.PaletteChange or self.isMinimized():
            self.pictures.clear()  # a game should have the memory
            self.update()
        super().changeEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.sheet:
            self.close_sheet()
        else:
            super().keyPressEvent(event)


def blank(size, ratio):
    image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    return image


class Moving(QVariantAnimation):
    """A number that goes softly to a new value and repaints its scene on the way."""

    def __init__(self, scene, value):
        super().__init__(scene)
        self.value, self.goal, self.last = value, value, 0
        self.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.valueChanged.connect(self.step)

    def to(self, goal, ms):
        goal = float(goal)
        if goal == self.goal:
            return
        self.goal = goal
        self.stop()
        if not ms or not self.parent().isVisible() or not animated(self.parent()):
            return self.step(goal)
        self.setDuration(ms)
        self.setStartValue(self.value)
        self.setEndValue(goal)
        self.start()

    def step(self, value):
        # 30 times a second is enough, and leaves more of the processor to the work that is shown.
        if value is not None and (value == self.goal or time.monotonic() - self.last > .03):
            self.value, self.last = value, time.monotonic()
            self.parent().update()


def animated(widget):
    return bool(widget.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, widget))


def clear(layout):
    while layout.count():
        if part := layout.takeAt(0).widget():
            part.hide()
            part.deleteLater()


class Stage(Scene):
    """A scene that can also run a job, with the falcon as its progress bar."""

    def __init__(self):
        super().__init__()
        self.job, self.log = None, []
        self.awake = Awake(QApplication.applicationDisplayName())

    def work(self, command, steps, done, secret="", note="You can keep working. Leave this window open.", strip=None):
        """Run command. steps are its titles, each with a short name and about how long it takes compared to the others.
        A strip stays as it is; without one, it shows the steps. done gets the exit code and all that the command said."""
        self.steps, self.done, self.at, self.log, self.now = steps, done, 0, [], 0
        first = "Waiting for your password" if command[0] == AS_ROOT else steps[0][0]
        self.percent, self.title, self.note = Words("0%", "giant"), Words(first, "lead"), Words(note, "note")
        self.states = [] if strip or len(steps) < 2 else [Words("Next", "note") for _ in steps]
        if self.states:
            strip = Strip(*((f"Step {n}", Words(name, "value"), state) for n, ((_, name, _), state) in enumerate(zip(steps, self.states), 1)))
        self.fill(self.percent, 10, self.title, 4, self.note, 20, Link("Show what happens", self.show_log), strip=strip)
        self.show_progress(0, fast=True)
        self.job = Job(self, command, secret)
        self.job.said.connect(self.log.append)
        self.job.stepped.connect(self.step)
        self.job.told.connect(self.tell)
        self.job.ended.connect(self.end)
        self.job.begin()

    def step(self, title):
        self.awake.hold(title)
        self.log.append("== " + title)
        self.title.say(title)
        number = next((n for n, step in enumerate(self.steps) if step[0] == title), None)
        if number is None:  # it undoes what it did, because something went wrong
            return
        for state in self.states[:number]:
            state.say("Done")
        self.now = number
        self.tell(0, "Starting")

    def tell(self, share, text):
        weights = [weight for _, _, weight in self.steps]
        self.at = max(self.at, (sum(weights[:self.now]) + weights[self.now] * share) / sum(weights))
        self.percent.say(f"{min(99, int(self.at * 100))}%")
        self.show_progress(min(.995, self.at))
        (self.states[self.now] if self.states else self.note).say(text, accent=bool(self.states))

    def end(self, code):
        job, self.job = self.job, None
        job.deleteLater()
        self.awake.let_go()
        self.show_progress(1)
        self.done(code, "\n".join(self.log))

    def failed(self, text, back):
        """Say why the job did not work. The falcon stays dark until the user goes back."""
        self.fill(Words("That didn't work", "title"), 14, Words(text.strip().splitlines()[-1], "lead"), 26,
                  Main("Back", lambda: (self.show_progress(1), back())), 12, Link("Show what happened", self.show_log))
        self.show_progress(0)

    def show_log(self):
        body = QPlainTextEdit("\n".join(self.log), readOnly=True)
        body.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        body.setFrameShape(QFrame.Shape.NoFrame)
        body.viewport().setAutoFillBackground(False)
        body.setAccessibleName("What happens")
        if self.job:
            self.job.said.connect(body.appendPlainText)
        self.open_sheet("What happens", body)
        body.verticalScrollBar().setValue(body.verticalScrollBar().maximum())

    def closeEvent(self, event):
        """Stopping halfway leaves software half installed, so the window stays until the job ends."""
        if self.job:
            self.close_sheet()
            self.note.say("This can't stop halfway. You can minimize the window.", accent=True)
            event.ignore()


class Gap(QWidget):
    def __init__(self, size):
        super().__init__()
        self.size_ = size

    def fit(self, unit):
        self.setFixedHeight(round(self.size_ * unit))


class Words(QLabel):
    """Text in one of KINDS. It is always shown as it is, never as HTML."""

    def __init__(self, text, kind="plain", accent=False):
        super().__init__()
        self.kind, self.accent, self.unit, self.natural = kind, accent, 1., 0
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(kind not in SMALLEST)
        self.say(text, accent)

    def say(self, text, accent=False):
        self.full, self.accent = text, accent
        self.shorten()
        palette = self.palette()
        palette.setColor(Role.WindowText, tone("accent" if accent else KINDS[self.kind][3] or "quiet"))
        self.setPalette(palette)

    def shorten(self):
        """Write a word that is wider than its place smaller. If that is not enough, end it with dots."""
        if self.wordWrap():
            return self.setText(self.full)
        face, room = typeface(self.kind, self.unit), max(1, self.contentsRect().width())
        self.natural = QFontMetrics(face).horizontalAdvance(self.full) + 2
        face.setPixelSize(max(1, int(face.pixelSize() * min(1, max(SMALLEST.get(self.kind, 1), room / self.natural)))))
        self.setFont(face)
        self.setMinimumWidth(1)
        self.setText(self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight, room))
        self.setAccessibleName(self.full)
        self.setToolTip(self.full.replace("<", "‹") if self.text() != self.full else "")  # it would show HTML

    def sizeHint(self):
        size = super().sizeHint()
        return size if self.wordWrap() else QSize(self.natural, size.height())

    def measure(self, width):
        return self.fontMetrics().boundingRect(0, 0, width, 99999, Qt.TextFlag.TextWordWrap, self.text())

    def span(self):
        """How wide the text is, without the empty rest of its lines."""
        return self.measure(self.contentsRect().width()).width()

    def keep_within(self, room):
        """Use no more than this width, and less if that takes no more lines: then no word stands alone on the last one."""
        if self.wordWrap():
            height, low = self.measure(room).height(), room // 2
            while room - low > 4:
                middle = (room + low) // 2
                room, low = (room, middle) if self.measure(middle).height() > height else (middle, low)
        self.setContentsMargins(0, 0, max(0, self.width() - room), 0)

    def fit(self, unit):
        self.unit = unit
        face = typeface(self.kind, unit)
        self.setFont(face)
        self.updateGeometry()
        if self.kind == "giant":  # without the empty space that fonts keep above and below
            self.setFixedHeight(round(1.16 * face.pixelSize()))
        self.shorten()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.shorten()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            self.say(self.full, self.accent)
        super().changeEvent(event)


class Press(QAbstractButton):
    """A button painted to stand on a scene. It is a real one, so that the keyboard and screen readers work."""

    def __init__(self, text, action=None, name=""):
        """name is for screen readers, where the text alone does not say enough."""
        super().__init__()
        self.setText(text)
        self.setAccessibleName(name)
        self.unit, self.ringed = 1., False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(Policy.Fixed, Policy.Fixed)
        if action:
            self.clicked.connect(lambda: action())

    def fit(self, unit):
        self.unit = unit
        self.setFont(self.face())
        self.setFixedSize(self.sizeHint())

    def face(self):
        return typeface("plain", self.unit)

    def width_of_text(self):
        return self.fontMetrics().horizontalAdvance(self.text())

    def lit(self):
        return self.isEnabled() and (self.underMouse() or self.ringed)

    def focusInEvent(self, event):
        """Show where the keyboard is, but only to those who use it."""
        self.ringed = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        self.ringed = False
        super().focusOutEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.isAutoRepeat():
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(self.font())
        self.paint(p, self.unit, QRectF(self.rect()))


class Main(Press):
    """The one thing to do here: amber, with the cut corner."""

    def face(self):
        font = typeface("lead", self.unit)
        font.setWeight(Weight.DemiBold)
        return font

    def sizeHint(self):
        return QSize(round(self.width_of_text() + 60 * self.unit), round(48 * self.unit))

    def paint(self, p, u, box):
        accent = tone("accent")
        color = accent.lighter(112) if self.lit() else accent if self.isEnabled() else mix(tone("ground"), accent, .3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(cut(box, 13 * u))
        p.setPen(tone("ink"))
        p.drawText(box, Align.AlignCenter, self.text())
        if self.ringed:
            p.fillRect(QRectF(box.left() + 14 * u, box.bottom() - 7 * u, box.width() - 34 * u, max(1, u)), tone("ink"))


class Link(Press):
    """Something else that can be done, in quiet words."""

    def sizeHint(self):
        return QSize(round(self.width_of_text() + 2 * self.unit), round(30 * self.unit))

    def paint(self, p, u, box):
        p.setPen(tone(1) if self.lit() else tone("quiet"))
        p.drawText(box, Align.AlignVCenter | Align.AlignLeft, self.text())
        if self.ringed:
            p.fillRect(QRectF(0, box.bottom() - 4 * u, box.width(), max(1, u)), tone("accent"))


class Pick(Press):
    """One of several values in a row. The chosen one is amber."""

    def __init__(self, text, name, chosen=False, action=None):
        super().__init__(text, name=name)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setChecked(chosen)
        if action:
            self.toggled.connect(lambda on: on and action())

    def sizeHint(self):
        return QSize(round(max(38 * self.unit, self.width_of_text() + 18 * self.unit)), round(30 * self.unit))

    def paint(self, p, u, box):
        chosen = self.isChecked()
        p.setPen(Qt.PenStyle.NoPen if chosen else tone(1 if self.lit() else .22))
        p.setBrush(tone("accent") if chosen else Qt.BrushStyle.NoBrush)
        p.drawPolygon(cut(box.adjusted(.5, .5, -.5, -.5), 7 * u))
        p.setPen(tone("ink") if chosen else tone(.82))
        p.drawText(box, Align.AlignCenter, self.text())
        if chosen and self.ringed:
            p.fillRect(QRectF(6 * u, box.bottom() - 5 * u, box.width() - 18 * u, max(1, u)), tone("ink"))


class Switch(Press):
    """On or off, with its words beside it."""

    def __init__(self, text, on=False, action=None):
        super().__init__(text)
        self.setCheckable(True)
        self.setChecked(on)
        if action:
            self.toggled.connect(action)

    def sizeHint(self):
        return QSize(round(self.width_of_text() + 50 * self.unit), round(30 * self.unit))

    def paint(self, p, u, box):
        track, on = QRectF(0, box.center().y() - 9 * u, 36 * u, 18 * u), self.isChecked()
        p.fillRect(track, tone("accent") if on else tone(.2))
        p.fillRect(QRectF(track.left() + (21 if on else 3) * u, track.top() + 3 * u, 12 * u, 12 * u), tone("ink") if on else tone(.6))
        p.setPen(tone(1))
        p.drawText(box.adjusted(48 * u, 0, 0, 0), Align.AlignVCenter | Align.AlignLeft, self.text())
        if self.ringed:
            p.fillRect(QRectF(48 * u, box.bottom() - 4 * u, box.width() - 50 * u, max(1, u)), tone("accent"))


class Field(QLineEdit):
    """A line to type in."""

    def __init__(self, name, secret=False, size=(380, 46)):
        super().__init__()
        self.size_, self.kind = size, "lead" if size[1] > 40 else "plain"
        self.setAccessibleName(name)
        self.setPlaceholderText(name)
        self.setFrame(False)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        if secret:
            self.setEchoMode(QLineEdit.EchoMode.Password)

    def fit(self, unit):
        palette = QPalette(QApplication.palette())
        palette.setColor(Role.Base, QColor(0, 0, 0, 0))
        palette.setColor(Role.Text, tone(1))
        self.setPalette(palette)
        self.setFont(typeface(self.kind, unit))
        side = round(self.size_[1] * .3 * unit)
        self.setTextMargins(side, 0, side, 0)
        self.setFixedSize(round(self.size_[0] * unit), round(self.size_[1] * unit))

    def paintEvent(self, event):
        p = QPainter(self)
        box = QRectF(self.rect())
        p.fillRect(box, tone(.055))
        p.setPen(tone("accent") if self.hasFocus() else tone(.42 if self.underMouse() else .2))
        p.drawRect(box.adjusted(.5, .5, -.5, -.5))
        p.end()
        super().paintEvent(event)


class Strip(QWidget):
    """Facts or controls beside each other. Each cell is a name and what stands below it. A tuple stands in one row."""

    def __init__(self, *cells):
        super().__init__()
        self.unit, self.cells = 1., []
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        for name, *parts in cells:
            cell = QWidget()
            box = QVBoxLayout(cell)
            for part in (Words(name, "note"), *parts):
                if isinstance(part, tuple):
                    part = Side(*part)
                box.addWidget(part, alignment=Align.AlignLeft if isinstance(part, QAbstractButton) else Align(0))
            box.addStretch(1)
            row.addWidget(cell, 1)
            self.cells.append(cell)

    def fit(self, unit):
        self.unit = unit
        for cell in self.cells:
            cell.layout().setContentsMargins(round(20 * unit), round(16 * unit), round(12 * unit), round(10 * unit))
            cell.layout().setSpacing(round(6 * unit))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tone("panel"))
        p.drawPolygon(cut(QRectF(self.rect()), 15 * self.unit, both=True))
        for cell in self.cells[1:]:
            p.fillRect(QRectF(cell.x(), 0, 1, self.height()), tone(.14))


class Side(QWidget):
    """Parts beside each other."""

    def __init__(self, *parts, gap=6):
        super().__init__()
        self.gap = gap
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        for part in parts:
            if isinstance(part, Words):
                part.setWordWrap(False)
            row.addWidget(part)
        row.addStretch(1)

    def fit(self, unit):
        self.layout().setSpacing(round(self.gap * unit))


class Sheet(QWidget):
    """A panel with more to read. Escape or Back closes it."""

    def __init__(self, scene, title, body, back):
        super().__init__(scene)
        self.unit, self.body, self.back = 1., body, back
        box = QVBoxLayout(self)
        box.addWidget(Words(title, "title"))
        box.addWidget(body, 1)
        box.addWidget(Link("Back", scene.close_sheet), alignment=Align.AlignLeft)

    def fit(self, unit):
        self.unit = unit
        self.layout().setContentsMargins(*(round(n * unit) for n in (EDGE, 34, EDGE, 24)))
        self.layout().setSpacing(round(18 * unit))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = cut(QRectF(self.rect()).adjusted(-2, -2, -1, 2), 64 * self.unit)
        p.setPen(tone("accent"))
        p.setBrush(tone("panel"))
        p.drawPolygon(shape)


class Page(QScrollArea):
    """Texts below each other: a string is a heading, a pair is a title with what it means, and a widget stays one."""

    def __init__(self, texts):
        super().__init__()
        inside = QWidget()
        box = QVBoxLayout(inside)
        for number, text in enumerate(texts):
            if isinstance(text, str):
                box.addWidget(Gap(18 if number else 0))
                box.addWidget(Words(text, "value", accent=True))
                box.addWidget(Gap(4))
            elif isinstance(text, QWidget):
                box.addWidget(text, alignment=Align.AlignLeft)
            else:
                for part, kind in zip(text, ("strong", "plain")):
                    if part:
                        box.addWidget(Words(part, kind))
                box.addWidget(Gap(10))
        box.addStretch(1)
        self.setWidget(inside)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for part in (inside, self.viewport()):
            part.setAutoFillBackground(False)

    def fit(self, unit):
        self.widget().layout().setContentsMargins(0, 0, round(24 * unit), 0)
        self.widget().layout().setSpacing(round(2 * unit))
