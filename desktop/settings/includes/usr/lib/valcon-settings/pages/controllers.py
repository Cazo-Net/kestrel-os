"""Game controllers: try every button, see the battery, and what to do when one does nothing."""
import contextlib

from PySide6.QtCore import QPointF, QRectF, QSize, QSocketNotifier, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import QWidget

from pages.bluetooth import look
from system import as_admin, later
from widgets import Page, Row, Switch, button, over

controllers = later("controllers")     # with evdev, which takes a while to load


class Drawing(QWidget):
    """A controller whose sticks and buttons move and light up as they are used."""

    def __init__(self, controller):
        super().__init__()
        self.controller, self.state, self.node, self.listener = controller, None, None, None
        self.setAccessibleName(f"The buttons of {controller.name}")

    def sizeHint(self):
        return QSize(460, 280 if self.controller.gamepad else 22 * self.controller.rows[0] + 30 * self.controller.rows[1] + 8)

    minimumSizeHint = sizeHint

    def showEvent(self, event):
        super().showEvent(event)
        if self.node:
            return
        with contextlib.suppress(OSError):   # just unplugged: the page notices by itself
            self.node = controllers.evdev.InputDevice(self.controller.path)
            self.state = controllers.State(self.controller, self.node)
            self.listener = QSocketNotifier(self.node.fd, QSocketNotifier.Type.Read, self)
            self.listener.activated.connect(self.hear)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.leave()

    def leave(self):
        if self.listener:
            self.listener.setEnabled(False)
            self.listener = None
        if self.node:
            self.node.close()
            self.node = None

    def hear(self):
        try:
            for event in self.node.read():
                self.state.take(event)
        except BlockingIOError:
            return
        except OSError:
            self.leave()
        self.update()

    def paintEvent(self, _event):
        if not self.state:
            return
        paint = QPainter(self)
        paint.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.accent, self.quiet = self.palette().color(QPalette.ColorRole.Highlight), over(self, 0.13)
        self.line = QPen(over(self, 0.32), 1.5)
        if self.controller.gamepad:
            self.paint_gamepad(paint)
        else:
            self.paint_other(paint)

    def shape(self, paint, place, on, words=""):
        """A button: lit while it is pressed."""
        paint.setPen(Qt.PenStyle.NoPen if on else self.line)
        paint.setBrush(self.accent if on else Qt.BrushStyle.NoBrush)
        if place.width() == place.height():
            paint.drawEllipse(place)
        else:
            paint.drawRoundedRect(place, 6, 6)
        if words:
            paint.setPen(self.palette().color(QPalette.ColorRole.HighlightedText if on else QPalette.ColorRole.WindowText))
            paint.drawText(place, Qt.AlignmentFlag.AlignCenter, words)

    def bar(self, paint, place, part):
        paint.setPen(Qt.PenStyle.NoPen)
        paint.setBrush(self.quiet)
        paint.drawRoundedRect(place, 6, 6)
        paint.setBrush(self.accent)
        paint.setClipRect(QRectF(place.left(), place.top(), place.width() * part, place.height()))
        paint.drawRoundedRect(place, 6, 6)
        paint.setClipping(False)

    def paint_gamepad(self, paint):
        state, down = self.state, self.state.down
        body = QPainterPath(QPointF(130, 62))
        body.lineTo(330, 62)
        body.cubicTo(445, 62, 480, 276, 415, 276)
        body.cubicTo(380, 276, 372, 240, 325, 240)
        body.lineTo(135, 240)
        body.cubicTo(88, 240, 80, 276, 45, 276)
        body.cubicTo(-20, 276, 15, 62, 130, 62)
        paint.fillPath(body, over(self, 0.05))
        ecodes = controllers.ecodes
        for right, left_edge, shoulder in ((False, 40, ecodes.BTN_TL), (True, 310, ecodes.BTN_TR)):
            self.bar(paint, QRectF(left_edge, 6, 110, 18), state.trigger(right))
            self.shape(paint, QRectF(left_edge, 32, 110, 20), shoulder in down)
        for right, x, y, press in ((False, 95, 115, ecodes.BTN_THUMBL), (True, 295, 190, ecodes.BTN_THUMBR)):
            self.shape(paint, QRectF(x - 36, y - 36, 72, 72), False)
            across, along = state.stick(right)
            paint.setPen(Qt.PenStyle.NoPen)
            paint.setBrush(self.accent if press in down or max(abs(across), abs(along)) > 0.2 else over(self, 0.5))
            paint.drawEllipse(QPointF(x + across * 24, y + along * 24), 13, 13)
        across, along = state.cross()
        for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            wide, high = (26, 20) if x else (20, 26)
            self.shape(paint, QRectF(165 + x * 24 - wide / 2, 190 + y * 24 - high / 2, wide, high), (x and x == across) or (y and y == along))
        for (x, y), on, letter in zip(((1, 0), (0, 1), (-1, 0), (0, -1)), state.faces(), self.controller.letters):
            self.shape(paint, QRectF(365 + x * 27 - 13, 115 + y * 27 - 13, 26, 26), on, letter)
        for x, code in ((180, ecodes.BTN_SELECT), (217, ecodes.BTN_MODE), (252, ecodes.BTN_START)):
            size = 26 if code == ecodes.BTN_MODE else 14
            self.shape(paint, QRectF(x, 115 - size / 2, 26 if size > 14 else 28, size), code in down)

    def paint_other(self, paint):
        """A wheel, a flight stick and the like: a bar for each axis, and the buttons with their numbers."""
        for i, code in enumerate(controllers.plain(self.state.axes)[:8]):
            self.bar(paint, QRectF(4 + i % 4 * 114, 6 + i // 4 * 22, 104, 12), self.state.part(code))
        for i, code in enumerate(self.state.keys[:30]):
            self.shape(paint, QRectF(4 + i % 15 * 30, 22 * self.controller.rows[0] + 8 + i // 15 * 30, 24, 24), code in self.state.down, str(i + 1))


class Controllers(Page):
    name, title, icon = "controllers", "Controllers", "input-gamepad-symbolic"
    also = ("gamepad", "joystick")
    note = "Game controllers, wheels and flight sticks."
    words = "game controller gamepad joystick xbox playstation dualsense dualshock nintendo switch steam wheel test drift"
    more = (("kcm_gamecontroller", "The numbers behind each stick and button"),)
    again = 2

    def build(self):
        trouble = self.card()
        self.silent = trouble.row("", "", button("Open Bluetooth", lambda: self.window_.open("bluetooth")))
        self.adapter = trouble.row("The Xbox wireless adapter does not work here", "Valcon has no driver for it. Connect the controller "
                                   "with a cable, or over Bluetooth.")
        self.switch_2 = trouble.row("Controllers for the Nintendo Switch 2 do not work in most games", "Linux has no driver for them. Steam has its "
                                    "own: connect the controller with a cable and turn on Steam's own controller settings below.")
        self.held = trouble.row("Security mode keeps a USB device off", "A controller that is plugged in while it is on does not start.",
                                button("Open Security", lambda: self.window_.open("security")))
        self.own, self.shown, self.quiet_ones = self.card(), None, set()
        self.none = self.card("Connect a controller")
        self.none.row("With a cable", "Plug it in. Most work at once.")
        self.none.row("Over Bluetooth", "Xbox: hold the small button at the top until the light blinks fast. PlayStation: hold Create, or "
                      "Share, and the PS button. Nintendo, but not Switch 2: hold the small button at the top or between the rails.",
                      button("Open Bluetooth", lambda: self.window_.open("bluetooth")), words="pair wireless")
        self.steam = self.card("Steam").row(
            "Steam's own controller settings", "Lets Steam change what buttons do, and use motion and touchpads. Most games don't need it. While it is on, "
            "every program that you run, also a game, can type and click in your other windows. Start Steam again after a change.",
            Switch(), words="steam input remap buttons gyro motion touchpad layout uinput virtual")
        self.steam.control.chosen.connect(lambda on: self.do(lambda: as_admin("controllers", "on" if on else "off")))

    def rows_of(self, found):
        for one in found:
            battery = f", battery {one.battery}" if one.battery else ""
            shake = button("Vibrate", lambda path=one.path: self.do(lambda: controllers.shake(path))) if one.shakes else None
            first = "At first it moves the mouse. Hold its Start button for a second to try it here, and again to go back." if one.mouse else \
                "Press buttons and move the sticks to try them."
            row = Row(one.name, f"Connected by {one.way}{battery}. {first}", shake)
            row.lines.addSpacing(10)
            row.lines.addWidget(Drawing(one), 0, Qt.AlignmentFlag.AlignLeft)
            if shake:
                row.line.setAlignment(shake, Qt.AlignmentFlag.AlignTop)
            yield row

    def load(self):
        found = controllers.connected()
        paired = []
        with contextlib.suppress(Exception):   # no Bluetooth here: then nothing can hang on it
            paired = look()[1]
        return {"found": found, "silent": controllers.silent(found, paired), "adapter": controllers.adapter(), "switch_2": controllers.switch_2(),
                "held": controllers.held_back(), "steam": controllers.steam_may()}

    def show_state(self, state):
        # A controller needs a moment after connecting, so only what stays silent for two looks counts.
        stuck = sorted(self.quiet_ones & set(state["silent"]))
        self.quiet_ones = set(state["silent"])
        self.silent.set_available(stuck)
        if stuck:
            self.silent.title.setText(f"{stuck[0]} is connected, but sends nothing")
            self.silent.set_note("Its own software is probably too old. Update it on an Xbox, or on Windows with the Xbox Accessories app. "
                                 "Then remove it from Bluetooth here and add it again. A cable works right away." if "xbox" in stuck[0].lower()
                                 else "Remove it from Bluetooth and add it again. A cable usually works right away.")
        self.adapter.set_available(state["adapter"])
        self.switch_2.set_available(state["switch_2"])
        self.held.set_available(state["held"])
        self.steam.control.show_value(state["steam"])
        if state["found"] != self.shown:
            self.shown = state["found"]
            self.own.replace_rows(self.rows_of(self.shown))
        self.none.set_available(not state["found"])
