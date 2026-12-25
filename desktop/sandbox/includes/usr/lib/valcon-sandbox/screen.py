"""The sandbox's screen, keyboard and mouse: a small client for QEMU's VNC over a socket.

What comes in here is written by the machine that holds the hostile file, so sizes are checked and
only plain pictures are asked for. There is no clipboard: messages about one are read past.
"""
import struct

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPixmap
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QWidget

RAW, POINTER, SIZE, KEYS = 0, -239, -223, -258
LARGEST = 8192
BUTTONS = {Qt.MouseButton.LeftButton: 1, Qt.MouseButton.MiddleButton: 2, Qt.MouseButton.RightButton: 4}


class BrokenPicture(Exception):
    pass


class Screen(QWidget):
    ready = Signal()
    ended = Signal(str)

    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, False)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.image = None
        self.data = bytearray()
        self.pressed = set()
        self.buttons = 0
        self.seen = False
        self.steps = None
        self.socket = QLocalSocket(self)
        self.socket.readyRead.connect(self._read)
        self.socket.disconnected.connect(lambda: self.ended.emit(""))

    def connect_to(self, path):
        self.steps = self._talk()
        self.wanted = next(self.steps)
        self.socket.connectToServer(path)

    def leave(self):
        self.socket.blockSignals(True)
        self.socket.abort()

    # What the machine sends. The talk asks for a number of bytes with yield and gets them.
    def _read(self):
        self.data += self.socket.readAll().data()
        try:
            while len(self.data) >= self.wanted:
                part = bytes(memoryview(self.data)[:self.wanted])
                del self.data[:self.wanted]
                self.wanted = self.steps.send(part)
        except (BrokenPicture, struct.error, StopIteration):
            self.leave()
            self.ended.emit("The sandbox sent a picture that makes no sense, so it was closed.")

    def _talk(self):
        yield 12
        self._send(b"RFB 003.008\n")
        kinds = yield (yield 1)[0]
        if 1 not in kinds:
            raise BrokenPicture
        self._send(b"\1")
        if (yield 4) != bytes(4):
            raise BrokenPicture
        self._send(b"\1")
        width, height = struct.unpack(">HH", (yield 4))
        yield 16
        yield from self._skip(4096)
        self._resize(width, height)
        self._send(struct.pack(">BxxxBBBBHHHBBBxxx", 0, 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
        self._send(struct.pack(">BxH4i", 2, 4, RAW, POINTER, SIZE, KEYS))
        self._ask(False)
        while True:
            kind = (yield 1)[0]
            if kind == 0:
                yield from self._picture()
                self._ask(True)
            elif kind == 1:
                yield 3
                yield struct.unpack(">H", (yield 2))[0] * 6
            elif kind == 3:
                yield 3
                yield from self._skip(1 << 20)
            elif kind != 2:    # 2 is the bell
                raise BrokenPicture

    def _skip(self, most):
        length = struct.unpack(">I", (yield 4))[0]
        if length > most:
            raise BrokenPicture
        yield length

    def _picture(self):
        for _ in range(struct.unpack(">xH", (yield 3))[0]):
            x, y, width, height, coding = struct.unpack(">HHHHi", (yield 12))
            if coding == SIZE:
                self._resize(width, height)
            elif coding == POINTER:
                if width > 256 or height > 256:
                    raise BrokenPicture
                colors = yield width * height * 4
                mask = yield (width + 7) // 8 * height
                self._pointer(x, y, width, height, colors, mask)
            elif coding == RAW:
                if x + width > self.image.width() or y + height > self.image.height():
                    raise BrokenPicture
                colors = yield width * height * 4
                if width and height:
                    painter = QPainter(self.image)
                    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                    painter.drawImage(x, y, QImage(colors, width, height, width * 4, QImage.Format.Format_RGB32))
                    painter.end()
                    self.update(self._place(QRect(x, y, width, height)))
                    self._first()
            elif coding != KEYS:
                raise BrokenPicture

    def _first(self):
        """Tell once when the machine shows a window. Before that its screen is black, or black with a line of text."""
        if not self.seen:
            small = self.image.scaled(48, 30, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            light = [y for x in range(48) for y in range(30) if small.pixelColor(x, y).lightness() > 12]
            if len(light) > 48 * 30 // 2 or any(y >= 10 for y in light):    # a theme can be black, but its text is in the middle
                self.seen = True
                self.ready.emit()

    def _resize(self, width, height):
        if not 0 < width <= LARGEST or not 0 < height <= LARGEST:
            raise BrokenPicture
        self.image = QImage(width, height, QImage.Format.Format_RGB32)
        self.image.fill(QColor(0, 0, 0))
        self.update()

    def _pointer(self, x, y, width, height, colors, mask):
        if not width or not height:
            self.setCursor(Qt.CursorShape.BlankCursor)
            return
        picture = QImage(colors, width, height, width * 4, QImage.Format.Format_RGB32).convertToFormat(QImage.Format.Format_ARGB32)
        shape = QImage(mask, width, height, (width + 7) // 8, QImage.Format.Format_Mono)
        for row in range(height):
            for column in range(width):
                if not shape.pixelIndex(column, row):
                    picture.setPixelColor(column, row, QColor(0, 0, 0, 0))
        self.setCursor(QCursor(QPixmap.fromImage(picture), min(x, width - 1), min(y, height - 1)))

    # What the user sends
    def _send(self, data):
        self.socket.write(data)

    def _ask(self, only_changes):
        self._send(struct.pack(">BBHHHH", 3, only_changes, 0, 0, self.image.width(), self.image.height()))

    def _key(self, event, down):
        if event.isAutoRepeat():
            return
        code = event.nativeScanCode() - 8
        if 0 < code < 256 and self.image and self.socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
            self.pressed.add(code) if down else self.pressed.discard(code)
            self._send(struct.pack(">BBHII", 255, 0, down, 0, scancode(code)))

    def keyPressEvent(self, event):
        self._key(event, 1)

    def keyReleaseEvent(self, event):
        self._key(event, 0)

    def focusNextPrevChild(self, _next):
        return False    # Tab belongs to the sandbox

    def focusOutEvent(self, _event):
        for code in self.pressed:
            self._send(struct.pack(">BBHII", 255, 0, 0, 0, scancode(code)))
        self.pressed.clear()

    def _mouse(self, position, extra=0):
        frame = self._frame()
        if not self.image or not frame.width() or self.steps is None:
            return
        x = min(max((position.x() - frame.x()) * self.image.width() / frame.width(), 0), self.image.width() - 1)
        y = min(max((position.y() - frame.y()) * self.image.height() / frame.height(), 0), self.image.height() - 1)
        self._send(struct.pack(">BBHH", 5, self.buttons | extra, int(x), int(y)))

    def mouseMoveEvent(self, event):
        self._mouse(event.position())

    def mousePressEvent(self, event):
        self.buttons |= BUTTONS.get(event.button(), 0)
        self._mouse(event.position())

    def mouseReleaseEvent(self, event):
        self.buttons &= ~BUTTONS.get(event.button(), 0)
        self._mouse(event.position())

    mouseDoubleClickEvent = mousePressEvent

    def wheelEvent(self, event):
        self.turned = getattr(self, "turned", 0) + event.angleDelta().y()
        while abs(self.turned) >= 120:
            self._mouse(event.position(), 8 if self.turned > 0 else 16)
            self._mouse(event.position())
            self.turned -= 120 if self.turned > 0 else -120

    # Drawing
    def _frame(self):
        """Where the picture goes: in the middle, as large as fits, never larger than it is sharp."""
        if not self.image:
            return QRectF()
        scale = min(self.width() / self.image.width(), self.height() / self.image.height())
        if 1 <= scale < 1.02:
            scale = 1
        width, height = self.image.width() * scale, self.image.height() * scale
        return QRectF(round((self.width() - width) / 2), round((self.height() - height) / 2), width, height)

    def _place(self, part):
        frame = self._frame()
        scale = frame.width() / self.image.width()
        return QRectF(frame.x() + part.x() * scale, frame.y() + part.y() * scale, part.width() * scale, part.height() * scale).toAlignedRect().adjusted(-2, -2, 2, 2)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(event.rect(), QColor(0, 0, 0))
        if self.image:
            frame = self._frame()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, frame.width() != self.image.width())
            painter.drawImage(frame, self.image)


# Linux numbers the keys of the main block like the keyboard's own codes. The others need the extended code.
EXTENDED = {96: 0x9C, 97: 0x9D, 98: 0xB5, 99: 0xB7, 100: 0xB8, 102: 0xC7, 103: 0xC8, 104: 0xC9, 105: 0xCB, 106: 0xCD, 107: 0xCF, 108: 0xD0,
            109: 0xD1, 110: 0xD2, 111: 0xD3, 125: 0xDB, 126: 0xDC, 127: 0xDD}


def scancode(code):
    return EXTENDED.get(code, code)
