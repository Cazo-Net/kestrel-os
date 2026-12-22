"""Space: the picture the store lives in. It paints stars, apps, pictures and the way between them.

Everything is plain QPainter, so it needs no graphics card. Time decides where things are, not
the number of frames, so a slow computer shows fewer frames and never takes longer. When nothing
moves, nothing is painted. If the user has turned animations off, everything is at its place at once.
"""
import math
import random
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPalette, QPen, QPixmap, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QAbstractButton, QApplication, QLineEdit, QStyle, QWidget

HERE = Path(__file__).parent
AMBER, INK = QColor("#FF9A1F"), QColor("#0A0B0D")
TEXT, QUIET = QColor("#DDE2E7"), QColor("#8D969F")
HOME = ((.115, .27, 66, .9), (.255, .125, 40, .5), (.405, .175, 30, .34), (.655, .12, 46, .55), (.865, .22, 78, .95), (.07, .50, 38, .45),
        (.93, .50, 44, .5), (.20, .60, 52, .75), (.80, .585, 48, .7))
Flag = Qt.AlignmentFlag


def out(t):
    """Fast at first, then a long and soft arrival."""
    return 1 - (1 - t) ** 4


def across(t):
    """A soft start and a soft arrival."""
    return t * t * t * (t * (6 * t - 15) + 10)


def between(v, low, high):
    t = min(1, max(0, (v - low) / (high - low)))
    return t * t * (3 - 2 * t)


class Glide:
    """A number on its way to another."""
    still = False

    def __init__(self, value=0.):
        self.a = self.b = float(value)
        self.start, self.long, self.curve = 0., 0., out

    def to(self, value, ms, now, curve=across, wait=0):
        self.a, self.b = self.at(now), float(value)
        self.start, self.long, self.curve = now + wait / 1000, 0 if Glide.still else ms / 1000, curve
        return self

    def set(self, value):
        self.a = self.b = float(value)

    def at(self, now):
        if self.a == self.b or self.long <= 0 or now >= self.start + self.long:
            return self.b
        return self.a if now <= self.start else self.a + (self.b - self.a) * self.curve((now - self.start) / self.long)

    def moving(self, now):
        return self.a != self.b and self.long > 0 and now < self.start + self.long


class Body:
    """An app somewhere in space. depth is 0 far away, 1 at its place, and above 1 behind us."""

    def __init__(self, app, icon, x, y, size, light=1., named=True):
        self.app, self.icon, self.named = app, icon, named
        self.x, self.y, self.size, self.light, self.depth, self.words = Glide(x), Glide(y), Glide(size), Glide(light), Glide(0), Glide(1)
        self.hit = None

    def parts(self):
        return self.x, self.y, self.size, self.light, self.depth, self.words


class Pressed(QAbstractButton):
    def keyPressEvent(self, event):
        if event.isAutoRepeat():  # a key that is held down must not press what appears later
            event.accept()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):  # Qt only does this in dialogs
            self.click()
        else:
            super().keyPressEvent(event)


class Button(Pressed):
    """A real button, so that the keyboard and screen readers work, painted to fit in."""

    def __init__(self, space, text, action, main=False):
        super().__init__(space)
        self.main, self.alpha = main, Glide(0)
        self.setText(text)
        self.setAccessibleName(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda: action())
        self.hide()

    def fit(self):
        self.setFont(self.parent().type(1.12 if self.main else 1, QFont.Weight.DemiBold if self.main else QFont.Weight.Normal))
        m = self.fontMetrics()
        self.resize(m.horizontalAdvance(self.text()) + (64 if self.main else 16), m.height() + (22 if self.main else 12))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.alpha.at(self.parent().now()))
        lit = self.underMouse() or self.hasFocus()
        w, h = self.width(), self.height()
        if self.main:
            c = 11
            shape = QPainterPath()
            shape.addPolygon(QPolygonF([QPointF(0, 0), QPointF(w, 0), QPointF(w, h - c), QPointF(w - c, h), QPointF(0, h)]))
            p.fillPath(shape, AMBER.lighter(112) if lit else AMBER)
            p.setPen(INK)
        else:
            p.setPen(TEXT if lit else QUIET)
        p.setFont(self.font())
        p.drawText(self.rect(), Flag.AlignCenter, self.text())
        if self.hasFocus():
            p.fillRect(QRectF(8, h - 3, w - 16 - (11 if self.main else 0), 1), INK if self.main else AMBER)


class Hit(Pressed):
    """The place of an app or a picture that can be clicked. The space paints what is seen there."""

    def __init__(self, space, name, action):
        super().__init__(space)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda: action())

    def paintEvent(self, _event):
        pass

    def event(self, e):
        if e.type() in (QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.parent().update()  # its words are wider than this button
        return super().event(e)

    def lit(self):
        return self.underMouse() or self.hasFocus()


class Shot:
    """A picture of an app. Until it has arrived, its place is a dark panel of the right shape."""

    def __init__(self, width, height):
        self.size, self.full, self.fitted, self.light = QSize(width, height), None, None, Glide(0)


class Space(QWidget):
    """Paints one place at a time: home, results, app, about or install. The window decides which."""
    typed, entered, chosen, leave = Signal(str), Signal(), Signal(object), Signal()
    main, about, owned, remove, stop, watch = Signal(), Signal(), Signal(), Signal(), Signal(), Signal()
    further = Signal(int)

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMinimumSize(760, 600)
        look = QPalette(QApplication.palette())
        for role, color in ((QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.PlaceholderText, QUIET), (QPalette.ColorRole.WindowText, TEXT),
                            (QPalette.ColorRole.Base, QColor(0, 0, 0, 0)), (QPalette.ColorRole.Highlight, AMBER), (QPalette.ColorRole.HighlightedText, INK)):
            look.setColor(role, color)
        self.setPalette(look)
        Glide.still = not self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self)
        self.clock = time.monotonic
        self.place, self.bodies, self.leaving, self.hero, self.shots = "home", [], [], None, []
        self.words, self.reason, self.note, self.panel, self.rolled = "", "", "", None, 0
        self.done = self.failed = False
        self.sky = self.world = None
        self.travel, self.dawn, self.field, self.lift, self.words_end = Glide(0), Glide(1), Glide(0), Glide(0), 0
        self.ring, self.ringlight, self.flare, self.gallery, self.slide, self.caption = Glide(0), Glide(0), Glide(1), Glide(0), Glide(0), Glide(0)
        dice = random.Random(11)
        self.stars = [(dice.uniform(-1, 1), dice.uniform(-1, 1), dice.random(), dice.choice((0, 0, 1, 2))) for _ in range(230)]

        self.find = QLineEdit(self)
        self.find.setFrame(False)
        self.find.setPalette(look)
        self.find.setAccessibleName("What do you want to install?")
        self.find.setAlignment(Flag.AlignHCenter)
        self.find.textEdited.connect(self.typed)
        self.find.returnPressed.connect(self.entered)
        self.go = Button(self, "Install", self.main.emit, main=True)
        self.back = Button(self, "Back", self.leave.emit)
        self.more = Button(self, "About this app", self.about.emit)
        self.mine = Button(self, "My apps", self.owned.emit)
        self.drop = Button(self, "Remove", self.remove.emit)
        self.halt = Button(self, "Stop", self.stop.emit)
        self.work = Button(self, "", self.watch.emit)
        self.row = [Button(self, "", lambda n=n: self.row_does[n]()) for n in range(4)]
        self.row_does = []
        self.buttons = [self.go, self.back, self.more, self.mine, self.drop, self.halt, self.work, *self.row]
        self.timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)

    # Time.

    def now(self):
        return self.clock()

    def glides(self):
        yield from (self.travel, self.dawn, self.field, self.lift, self.ring, self.ringlight, self.flare, self.gallery, self.slide, self.caption)
        yield from (b.alpha for b in self.buttons)
        yield from (s.light for s in self.shots)
        for b in (*self.bodies, *self.leaving):
            yield from b.parts()

    def wake(self):
        """Paint until everything has arrived."""
        if not self.timer.isActive():
            self.timer.start()
        self.tick()

    def tick(self):
        now = self.now()
        self.leaving = [b for b in self.leaving if b.depth.moving(now) or b.light.moving(now)]
        for b in self.buttons:
            b.setVisible(b.alpha.b > 0 or b.alpha.moving(now))
        self.find.setGeometry(self.find_rect(now))
        self.update()
        if not any(g.moving(now) for g in self.glides()):
            self.timer.stop()
            self.set_hits()

    # Sizes and places.

    def type(self, scale=1., weight=QFont.Weight.Normal):
        f = QFont(QApplication.font())
        f.setPointSizeF(f.pointSizeF() * scale)
        f.setWeight(weight)
        return f

    def find_rect(self, now):
        f = self.field.at(now)
        w, h = min(self.width() * .56, 620), self.find.fontMetrics().height() + 18
        y = self.height() * .41 * (1 - f) + 20 * f - (h + 30) * self.lift.at(now)
        return QRect(round((self.width() - w) / 2), round(y), round(w), h)

    def resizeEvent(self, _event):
        self.find.setFont(self.type(1.75, QFont.Weight.Light))
        w, h, ratio = self.width(), self.height(), self.devicePixelRatioF()
        if self.sky is None or self.sky.size() != self.size() * ratio:
            self.sky = QPixmap(str(HERE / "sky.webp")).scaled(self.size() * ratio, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                                              Qt.TransformationMode.SmoothTransformation)
            self.sky = self.sky.copy(0, 0, round(w * ratio), round(h * ratio))
            self.sky.setDevicePixelRatio(ratio)
            self.world = QPixmap(str(HERE / "planet.webp"))
            self.world = self.world.scaledToWidth(round(max(w, h * 1.5) * ratio), Qt.TransformationMode.SmoothTransformation)
            self.world.setDevicePixelRatio(ratio)
        self.arrange()

    def arrange(self):
        """Put everything at its place at once, for a new size."""
        now = self.now()
        for b, (x, y, size, light) in zip(self.bodies, self.slots()):
            if b is not self.hero:
                b.x.set(x), b.y.set(y), b.size.set(size), b.light.set(light)
        if self.hero:
            x, y, size = self.hero_slot()
            self.hero.x.set(x), self.hero.y.set(y), self.hero.size.set(size)
        for s in self.shots:
            if s.full is not None:
                self.fit_shot(s)
        if self.panel:
            self.place_panel()
        self.set_buttons()
        self.find.setGeometry(self.find_rect(now))
        self.set_hits()

    def slots(self):
        """Where the apps of this place go: x, y, size, light."""
        w, h = self.width(), self.height()
        if self.place == "home":
            k = min(1.5, max(.8, min(w / 1120, h / 740)))
            return [(x * w, y * h, s * k, a) for x, y, s, a in HOME]
        sides = self.sides()
        middle, reach = w / 2, w / 2 - 90
        out_ = [(middle, h * .43, 128, 1.)]
        for n in range(sides):
            x = reach * (n + 1) / sides * .98
            for row in (0, 1):
                for side in (-1, 1):
                    lift = (-.035, .03, -.02)[n] * h * side * (1 if row else -1)
                    out_.append((middle + side * x, h * (.33 if row == 0 else .68) + lift, (68, 56, 50)[n], (.95, .8, .7)[n]))
        out_.append((middle, h * .82, 60, .85))
        return out_

    def per_screen(self):
        """How many apps one screenful of results holds."""
        return 2 + 4 * self.sides()

    def sides(self):
        return 1 if self.width() < 900 else 2 if self.width() < 1500 else 3

    def new_body(self, app, icon):
        """An app that was not on the screen, on its way from far away."""
        b = Body(app, icon, *self.slots()[0])
        b.depth.to(1, 900, self.now(), out)
        self.bodies.append(b)
        return b

    def shot_rect(self, n):
        """Picture 0 is in the middle. The others wait beside it, further away. n can lie between two."""
        w, h = self.width(), self.height()
        top, foot = self.find_rect_top() + 14, h - 150
        tall = foot - top
        wide = min(w * .66, tall * 1.84)
        tall = wide / 1.84
        s = 1 - .28 * min(1, abs(n))
        x = w / 2 + n * (wide * .86 + 26)
        return QRectF(x - wide * s / 2, (top + foot) / 2 - tall * s / 2, wide * s, tall * s)

    def find_rect_top(self):
        return 20 + self.find.fontMetrics().height() + 18

    def in_row(self):
        """Whether the app stands in a row below its pictures or its facts, not in the middle."""
        return bool(self.shots) or self.place == "about"

    def hero_slot(self):
        w, h = self.width(), self.height()
        if self.place == "install":
            return w / 2, h * .40, 118
        if self.in_row():
            r = self.shot_rect(0)
            return r.left() + 40, r.bottom() + 66, 80
        return w / 2, h * .36, 150

    def set_buttons(self):
        w, h = self.width(), self.height()
        for b in self.buttons:
            b.fit()
        middle = lambda b, y: b.move(round((w - b.width()) / 2), round(y))
        line = round(20 + (self.find.fontMetrics().height() + 18 - self.back.height()) / 2)
        self.back.move(20, line)
        self.mine.move(w - 20 - self.mine.width(), line)
        self.work.move(20, h - 16 - self.work.height())
        shown = [b for b in self.row if b.text()]
        x = (w - sum(b.width() + 12 for b in shown) + 12) / 2
        for b in shown:
            b.move(round(x), h - 16 - b.height())
            x += b.width() + 12
        if self.place in ("app", "about") and self.in_row():
            r = self.shot_rect(0)
            x = r.right()
            for b in (self.go, self.more, self.drop):
                if b is not self.drop or b.alpha.b:
                    b.move(round(x - b.width()), round(r.bottom() + 66 - b.height() / 2))
                    x = b.x() - 14
            self.words_end = x
        elif self.place == "install":
            middle(self.go, h * .40 + 222)
            middle(self.halt, h * .40 + 206)
        else:
            middle(self.go, h * .36 + 195)
            middle(self.more, self.go.geometry().bottom() + 14)
            middle(self.drop, self.more.geometry().bottom() + 2)

    # Going from place to place.

    def fly(self, far, ms=1100):
        self.travel.to(self.travel.b + far, ms, self.now(), out)

    def pass_by(self, keep=None, past=True):
        """Everything here goes behind us, or falls back into the distance."""
        now = self.now()
        for b in self.bodies:
            if b is not keep:
                b.depth.to(2.7 if past else .25, 620 if past else 460, now, across)
                b.light.to(0, 420, now, across)
                self.leaving.append(b)
        self.bodies = [keep] if keep else []

    def come(self, apps, icons, past=True, stay=False):
        """New apps come forward out of the dark, the nearest one first. With stay, those already here only move."""
        now = self.now()
        here = {b.app["key"]: b for b in self.bodies} if stay else {}
        keys = {a["key"] for a in apps}
        old, self.bodies = self.bodies, []
        for b in old:
            if b.app["key"] not in keys or not stay:
                b.depth.to(2.7 if past and not stay else .25, 620, now, across)
                b.light.to(0, 420, now, across)
                self.leaving.append(b)
        for n, (app, icon, slot) in enumerate(zip(apps, icons, self.slots())):
            b = here.get(app["key"])
            if b:
                for glide, value in zip((b.x, b.y, b.size, b.light), slot):
                    glide.to(value, 700, now, across)
            else:
                b = Body(app, icon, *slot, named=self.place != "home")
                b.depth.set(.12 if past else 2.2)
                b.depth.to(1, 1000, now, out, wait=60 + 45 * n)
            self.bodies.append(b)
        self.set_hits()

    def settle(self, place, field, dawn, *buttons):
        """What every change of place does: lights, the field, and which buttons there are."""
        now = self.now()
        self.timer.setInterval(16)
        self.place = place
        self.field.to(field, 650, now)
        self.lift.to(place == "install", 500, now)
        self.find.setEnabled(place != "install")
        self.dawn.to(dawn, 1100, now, out)
        if place not in ("app", "about"):
            self.gallery.to(0, 400, now)
            self.caption.to(0, 260, now)
        if place != "install":
            self.ringlight.to(0, 300, now)
        if place != "about":
            self.close_panel()
        if place != "results":
            self.set_row()
        for b in self.buttons:
            if b is not self.work and b not in self.row:
                b.alpha.to(1 if b in buttons else 0, 350, now)

    def show_home(self, apps, icons):
        self.settle("home", 0, 1, self.mine)
        self.hero, self.shots, self.note = None, [], ""
        self.fly(-.12)
        self.come(apps, icons, past=False)
        self.set_buttons()
        self.wake()

    def show_results(self, apps, icons, past=True, note="", owned=False):
        stay = self.place == "results"
        self.settle("results", 1, .12, self.back, *([] if owned else [self.mine]))
        self.hero, self.shots, self.note = None, [], note
        self.fly(.22 if past else -.18, 900)
        self.come(apps, icons, past, stay)
        self.set_buttons()
        self.wake()

    def set_row(self, *what):
        """The quiet words at the bottom: pairs of text and what a click does."""
        self.row_does = [does for _, does in what]
        for n, b in enumerate(self.row):
            b.setText(what[n][0] if n < len(what) else "")
            b.setAccessibleName(b.text())
            b.alpha.to(n < len(what), 300, self.now())
        self.set_buttons()

    def set_work(self, text):
        """The words in the corner about an install that goes on while the user looks elsewhere."""
        if text != self.work.text() or bool(text) != bool(self.work.alpha.b):
            if text:
                self.work.setText(text)
                self.work.setAccessibleName(text)
            self.work.alpha.to(bool(text), 300, self.now())
            self.set_buttons()
            self.wake()

    def show_app(self, body, sizes, word="Install", owned=False):
        """Fly to one app. Its pictures come up in front of us, and the app itself goes below them."""
        now = self.now()
        new = self.place not in ("about", "app") or self.hero is not body
        if new:
            self.shots, self.hero = [Shot(*size) for size in sizes], body
            self.pass_by(keep=body)
            self.fly(.3)
            for glide, late, ms in ((self.gallery, 260, 1000), (self.caption, 620, 500)):
                glide.set(0)
                glide.to(1, ms, now, out, wait=late)
            self.slide.set(0)
        elif self.shots:
            self.gallery.to(1, 700, now, out)
        self.settle("app", 1, -.1, self.back, self.more, self.go, *([self.drop] if owned else []))
        self.go.setText(word)
        self.more.setText("About this app")
        self.drop.setText("Remove")
        self.move_hero(850)
        body.light.to(1, 850, now, across)
        body.words.to(0, 200, now)
        if new:
            for b in (self.go, self.more, self.drop):
                if b.alpha.b:
                    b.alpha.set(0)
                    b.alpha.to(1, 400, now, wait=700)
        self.set_buttons()
        self.set_hits()
        self.wake()

    def move_hero(self, ms):
        for glide, value in zip((self.hero.x, self.hero.y, self.hero.size), self.hero_slot()):
            glide.to(value, ms, self.now(), across)

    def set_shot(self, number, picture):
        """A picture has arrived, or could not be had. Without any, the app moves to the middle."""
        if number >= len(self.shots):
            return
        if picture is None:
            self.shots[number].size = None
            if all(s.size is None for s in self.shots):
                self.shots = []
                if self.place == "app":
                    self.move_hero(700)
                    self.set_buttons()
        else:
            s = self.shots[number]
            s.full, s.size = picture, picture.size()
            self.fit_shot(s)
            s.light.to(1, 350, self.now())
        self.wake()

    def fit_shot(self, s):
        ratio = self.devicePixelRatioF()
        s.fitted = QPixmap.fromImage(s.full.scaled((self.shot_rect(0).size() * ratio).toSize(), Qt.AspectRatioMode.KeepAspectRatio,
                                                   Qt.TransformationMode.SmoothTransformation))

    def seen_shots(self):
        return [s for s in self.shots if s.size is not None]

    def show_panel(self, panel):
        """Put the facts about the app where its pictures were."""
        self.close_panel()
        self.settle("about", 1, -.1, self.back, self.more, self.go, *([self.drop] if self.drop.alpha.b else []))
        self.gallery.to(0, 350, self.now())
        self.more.setText("Close")
        self.panel = panel
        panel.setParent(self)
        self.set_buttons()
        self.move_hero(500)
        self.place_panel()
        panel.show()
        self.wake()

    def place_panel(self):
        self.panel.setGeometry(self.shot_rect(0).toRect())

    def close_panel(self):
        if self.panel:
            self.panel.hide()
            self.panel.deleteLater()
            self.panel = None

    def turn(self, step):
        """Show the next picture, or the one before."""
        to = max(0, min(len(self.seen_shots()) - 1, round(self.slide.b) + step))
        if self.place == "app" and to != self.slide.b:
            self.slide.to(to, 560, self.now(), out)
            self.wake()

    def show_install(self, body, words="Installing", part=0., can_stop=False):
        now = self.now()
        if self.hero is not body:
            self.hero = body
            self.pass_by(keep=body)
        body.words.to(0, 200, now)
        self.words, self.reason, self.done, self.failed = words, "", False, False
        self.settle("install", 1, -.04 + .7 * part, self.back, *([self.halt] if can_stop else []))
        self.move_hero(1100)
        self.ring.set(part)
        self.flare.set(1)
        self.ringlight.set(0)
        self.ringlight.to(1, 700, now, wait=600)
        self.set_buttons()
        self.set_hits()
        self.fly(.1)
        self.wake()

    def progress(self, part):
        """How far the install really is, from 0 to 1. We travel and the sun rises exactly as far."""
        now = self.now()
        if part > self.ring.b:
            self.timer.setInterval(33)  # half as many frames, to leave the processor to the install
            self.travel.to(self.travel.b + (part - self.ring.b) * .5, 700, now, out)
            self.ring.to(part, 600, now, out)
            self.dawn.to(-.04 + .7 * part, 900, now, out)
            self.wake()

    def arrived(self, words="Ready", opens=True):
        """It is installed: the ring closes, and a star lights up."""
        now = self.now()
        self.progress(1)
        self.timer.setInterval(16)
        self.ring.to(1, 500, now, across)
        self.flare.set(0)
        self.flare.to(1, 1700, now, out, wait=420)
        self.dawn.to(.8, 2200, now, out)
        self.words, self.done = words, True
        self.halt.alpha.to(0, 200, now)
        if opens:
            self.go.setText("Open")
            self.go.alpha.to(1, 600, now, wait=900)
            self.go.show()
            self.go.setFocus()
        self.set_buttons()
        self.wake()

    def fail(self, words, reason):
        """It really did not work. Say so here, in the same calm way."""
        now = self.now()
        self.words, self.reason, self.failed = words, reason, True
        self.dawn.to(-.1, 900, now, out)
        self.halt.alpha.to(0, 200, now)
        self.go.setText("Try again")
        self.go.alpha.to(1, 400, now)
        self.go.show()
        self.go.setFocus()
        self.set_buttons()
        self.wake()

    def set_hits(self):
        """Lay a real button over every app that is shown."""
        for b in (*self.leaving, *self.bodies):
            if b.hit and (b in self.leaving or b is self.hero):
                b.hit.deleteLater()
                b.hit = None
        for b in self.bodies:
            if b is self.hero:
                continue
            if b.hit is None:
                b.hit = Hit(self, f"{b.app['name']}. {b.app['summary']}", lambda b=b: self.chosen.emit(b))
                b.hit.show()
            half = b.size.b / 2 + 10
            b.hit.setGeometry(round(b.x.b - half), round(b.y.b - half), round(2 * half), round(2 * half + (34 if b.named else 0)))

    # Painting.

    def paintEvent(self, _event):
        now = self.now()
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.drawPixmap(0, 0, self.sky)
        self.paint_stars(p, now)
        self.paint_world(p, now)
        self.paint_find(p, now)
        self.paint_shots(p, now)
        self.paint_ring(p, now)
        for b in sorted((*self.leaving, *self.bodies), key=lambda b: b.depth.at(now)):
            self.paint_body(p, b, now)
        if self.hero:
            self.paint_words(p, now)
        if self.note and self.place == "results":
            self.paint_note(p)

    def paint_stars(self, p, now):
        w, h, far = self.width(), self.height(), self.travel.at(now)
        reach = max(w, h) * .32
        groups = [[] for _ in range(9)]
        for x, y, z, kind in self.stars:
            d = (z - far) % 1 + .06
            sx, sy = w / 2 + x * reach / d, h * .44 + y * reach / d
            if 0 <= sx < w and 0 <= sy < h:
                near = between(1.06 - d, 0, .3) * between(d, .06, .16)
                groups[min(8, int(near * 3) * 3 + kind)].append(QPointF(sx, sy))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for n, points in enumerate(groups):
            if points:
                color = QColor(("#E8ECF2", "#BFD2F0", "#FFD9A8")[n % 3])
                color.setAlphaF((.22, .5, .85)[n // 3])
                p.setPen(QPen(color, (1.1, 1.5, 2.1)[n // 3], Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawPoints(points)

    def paint_world(self, p, now):
        up = self.dawn.at(now)
        if up > -.05:
            size = self.world.deviceIndependentSize()
            p.drawPixmap(QPointF((self.width() - size.width()) / 2, self.height() - size.height() * (.08 + .92 * up)), self.world)

    def paint_find(self, p, now):
        r = QRectF(self.find_rect(now))
        f = self.field.at(now)
        long = r.width() * (1 - .35 * f)
        p.fillRect(QRectF(r.center().x() - long / 2, r.bottom() + 2, long, 1), QColor(255, 255, 255, 36))
        if f < .6:
            p.setOpacity(1 - between(f, 0, .5))
            p.setFont(self.find.font())
            p.setPen(TEXT)
            p.drawText(QRectF(0, r.top() - r.height() - 6, self.width(), r.height()), Flag.AlignCenter, "What do you want to install?")
            p.setOpacity(1)
        if self.find.hasFocus():
            text = min(long, max(60, self.find.fontMetrics().horizontalAdvance(self.find.text()) + 24))
            p.fillRect(QRectF(r.center().x() - text / 2, r.bottom() + 2, text, 1.4), AMBER)

    def paint_body(self, p, b, now):
        s = b.depth.at(now)
        light = b.light.at(now) * between(s, .1, .75) * (1 - between(s, 1.25, 2.5))
        if light <= .01:
            return
        x, y, w, h = b.x.at(now), b.y.at(now), self.width(), self.height()
        x, y = w / 2 + (x - w / 2) * s, h * .44 + (y - h * .44) * s
        lit = b.hit is not None and b.hit.lit()
        half = b.size.at(now) * s / 2
        p.setOpacity(1 if lit else light)
        p.drawPixmap(QRectF(x - half, y - half, 2 * half, 2 * half), b.icon, QRectF(b.icon.rect()))
        words = b.words.at(now) * light * between(s, .8, .98) * (1 - between(s, 1.02, 1.2))
        if words > .01 and (b.named or lit):
            big = b.size.b >= 100
            p.setOpacity(1 if lit else words)
            wide = 330 if big else 172
            for scale in (1.7, 1.45, 1.25) if big else (1.02,):  # a long name gets smaller letters before it is cut
                p.setFont(self.type(scale, QFont.Weight.Medium if big else QFont.Weight.Normal))
                m = p.fontMetrics()
                if m.horizontalAdvance(b.app["name"]) <= wide:
                    break
            p.setPen(TEXT)
            top = y + half + (16 if big else 9)
            p.drawText(QRectF(x - wide / 2, top, wide, m.height()), Flag.AlignCenter, m.elidedText(b.app["name"], Qt.TextElideMode.ElideRight, wide))
            if big or lit:
                p.setFont(self.type(1 if big else .9))
                p.setPen(QUIET)
                p.drawText(QRectF(x - wide / 2, top + m.height() + 2, wide, 44), Flag.AlignHCenter | Flag.AlignTop | Qt.TextFlag.TextWordWrap, b.app["summary"])
        p.setOpacity(1)

    def paint_shots(self, p, now):
        g = self.gallery.at(now)
        if g <= .01 or not self.shots:
            return
        middle, shots = self.slide.at(now), self.seen_shots()
        for at in sorted(range(len(shots)), key=lambda at: -abs(at - middle)):
            n, s = at - middle, shots[at]
            if abs(n) > 1.9:
                continue
            r, near = self.shot_rect(n), .55 + .45 * g
            eye = QPointF(self.width() / 2, self.height() * .44)
            c = eye + (r.center() - eye) * near
            fit = QSizeF(s.size).scaled(r.size() * near, Qt.AspectRatioMode.KeepAspectRatio)
            box = QRectF(c.x() - fit.width() / 2, c.y() - fit.height() / 2, fit.width(), fit.height())
            if near == 1 and n == 0:
                box = QRectF(box.toRect())  # at rest it is drawn pixel for pixel
            p.setOpacity(between(g, 0, .9))
            p.fillRect(box, QColor("#0C0E11"))
            if s.fitted is not None:
                p.setOpacity(between(g, 0, .9) * s.light.at(now))
                p.drawPixmap(box, s.fitted, QRectF(s.fitted.rect()))
                p.setOpacity(between(g, 0, .9))
            p.fillRect(box, QColor(4, 5, 7, round(175 * min(1, abs(n)))))
            p.setPen(QPen(QColor(255, 255, 255, 40), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(box)
        p.setOpacity(1)

    def paint_ring(self, p, now):
        light = self.ringlight.at(now)
        if light <= .01 or not self.hero:
            return
        c, part, r = QPointF(self.hero.x.at(now), self.hero.y.at(now)), self.ring.at(now), 104.
        done = self.done
        flare = self.flare.at(now) if done else 0
        ring = light * (1 - between(flare, 0, .55)) if done else light
        # Light gathers behind the app as it gets closer.
        glow = QRadialGradient(c, 190)
        for at, a in ((0, 70), (.35, 34), (.7, 8), (1, 0)):
            glow.setColorAt(at, QColor(255, 154, 31, round(a * part * light)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(c, 190, 190)
        if done and flare < 1:
            self.paint_flare(p, c, r, flare)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if ring <= .01:
            return
        p.setOpacity(ring)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1.5))
        p.drawEllipse(c, r, r)
        if part > 0 and not (self.failed and part < .01):
            p.setPen(QPen(QUIET if self.failed else AMBER, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), 90 * 16, -round(part * 360 * 16))
            turn = math.radians(part * 360 - 90)
            head = QPointF(c.x() + r * math.cos(turn), c.y() + r * math.sin(turn))
            star = QRadialGradient(head, 15)
            for at, color in ((0, QColor(255, 246, 228, 255)), (.16, QColor(255, 214, 150, 230)), (.4, QColor(255, 154, 31, 70)), (1, QColor(255, 154, 31, 0))):
                star.setColorAt(at, color)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(star)
            p.drawEllipse(head, 15, 15)
        p.setOpacity(1)

    @staticmethod
    def paint_flare(p, c, r, t):
        wide = r + 330 * t
        halo = QColor(255, 190, 110)
        halo.setAlphaF(.75 * (1 - t) ** 1.6)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(halo, 2.4 * (1 - t) + .4))
        p.drawEllipse(c, wide, wide)
        shine = (1 - t) ** 2.2
        ball = QRadialGradient(c, 230)
        for at, a in ((0, 225), (.3, 95), (1, 0)):
            ball.setColorAt(at, QColor(255, 206, 140, round(a * shine)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ball)
        p.drawEllipse(c, 230, 230)
        for dx, dy in ((420, 1.5), (1.5, 240)):
            ray = QRadialGradient(QPointF(0, 0), 1)
            ray.setColorAt(0, QColor(255, 240, 215, round(230 * shine)))
            ray.setColorAt(1, QColor(255, 190, 110, 0))
            p.save()
            p.translate(c)
            p.scale(dx, dy)
            p.setBrush(ray)
            p.drawEllipse(QPointF(0, 0), 1, 1)
            p.restore()

    def paint_note(self, p):
        p.setFont(self.type(1 if self.bodies else 1.25))
        p.setPen(QUIET if self.bodies else TEXT)
        top = self.find_rect_top() + 14 if self.bodies else self.height() * .40
        p.drawText(QRectF(self.width() / 2 - 320, top, 640, 3 * p.fontMetrics().height()), Flag.AlignHCenter | Flag.AlignTop | Qt.TextFlag.TextWordWrap, self.note)

    # Keys, wheel and clicks that no button takes.

    def keyPressEvent(self, event):
        """Typing always goes to the field, wherever the focus is."""
        if event.text().isprintable() and event.text().strip() and self.find.isEnabled() and not event.modifiers() & (
                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier):
            self.find.setFocus()
            self.find.setText(event.text() if self.place != "results" else self.find.text() + event.text())
            self.typed.emit(self.find.text())
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event):
        self.rolled += event.angleDelta().y() or -event.angleDelta().x()
        if abs(self.rolled) >= 120:
            step, self.rolled = (-1 if self.rolled > 0 else 1), 0
            self.turn(step) if self.place == "app" else self.further.emit(step)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.BackButton:
            self.leave.emit()
        elif self.place == "app":
            for step in (-1, 1):
                if self.shot_rect(step).contains(event.position()):
                    self.turn(step)

    def paint_words(self, p, now):
        app = self.hero.app
        say = self.caption.at(now)
        if self.place == "app" or say > .01:
            big, small = self.type(1.9, QFont.Weight.Medium), self.type(1.02)
            m = QFontMetricsF(big)
            p.setOpacity(say)
            if self.in_row():
                r = self.shot_rect(0)
                left, top = r.left() + 98, r.bottom() + 66 - (m.height() + QFontMetricsF(small).height() + 2) / 2
                wide, where = self.words_end - left, Flag.AlignLeft
            else:
                wide = min(620, self.width() - 80)
                left, top, where = (self.width() - wide) / 2, self.height() * .36 + 95, Flag.AlignHCenter
            for scale in (1.6, 1.35):  # as among the results: smaller letters before the name is cut
                if QFontMetricsF(big).horizontalAdvance(app["name"]) > wide:
                    big = self.type(scale, QFont.Weight.Medium)
            top += (m.height() - QFontMetricsF(big).height()) / 2
            m = QFontMetricsF(big)
            for text, f, color, y in ((app["name"], big, TEXT, top), (app["summary"], small, QUIET, top + m.height() + 2)):
                p.setFont(f)
                p.setPen(color)
                p.drawText(QRectF(left, y, wide, QFontMetricsF(f).height()), where | Flag.AlignVCenter,
                           p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, round(wide)))
        light = self.ringlight.at(now)
        if self.place == "install" and light > .01:
            y = self.height() * .40 + 104 + 24
            p.setOpacity(light)
            f = self.type(1.7, QFont.Weight.Medium)
            p.setFont(f)
            p.setPen(TEXT)
            p.drawText(QRectF(0, y, self.width(), QFontMetricsF(f).height()), Flag.AlignCenter, app["name"])
            y += QFontMetricsF(f).height() + 2
            p.setFont(self.type(1.05))
            p.setPen(QUIET)
            line = self.words if self.done or self.failed or not self.ring.b else f"{self.words}  {math.floor(self.ring.at(now) * 100)} %"
            p.drawText(QRectF(0, y, self.width(), p.fontMetrics().height()), Flag.AlignCenter, line)
            if self.reason:
                p.drawText(QRectF(self.width() / 2 - 280, y + p.fontMetrics().height() + 2, 560, 2 * p.fontMetrics().height()),
                           Flag.AlignHCenter | Flag.AlignTop | Qt.TextFlag.TextWordWrap, self.reason)
        p.setOpacity(1)
