#!/usr/bin/python3
"""The screen's client against a machine that sends nonsense. Needs PySide6, no display."""
import os
import struct
import sys
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.dont_write_bytecode = True
for place in ("/usr/lib/valcon-sandbox", os.path.join(os.path.dirname(os.path.realpath(__file__)), "../includes/usr/lib/valcon-sandbox")):
    sys.path.insert(0, place)

from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication

from screen import KEYS, POINTER, RAW, SIZE, Screen, scancode

app = QApplication([])
HELLO = b"RFB 003.008\n" + b"\1\1" + bytes(4) + struct.pack(">HH", 64, 48) + bytes(16) + struct.pack(">I", 4) + b"QEMU"


def part(x, y, w, h, coding, data=b""):
    return struct.pack(">BxHHHHHi", 0, 1, x, y, w, h, coding) + data


class Pictures(unittest.TestCase):
    def feed(self, data, step=7):
        """Gives the client data in small pieces and returns why it stopped, or nothing."""
        screen, why = Screen(), []
        screen.sent = b""
        screen._send = lambda d: setattr(screen, "sent", screen.sent + d)
        screen.ended.connect(why.append)
        screen.steps = screen._talk()
        screen.wanted = next(screen.steps)

        class Socket:
            def readAll(self):
                return self

            def data(self):
                return self.piece
            blockSignals = abort = lambda *_: None
        old, screen.socket = screen.socket, Socket()
        for n in range(0, len(data), step):
            screen.socket.piece = data[n:n + step]
            screen._read()
            if why:
                break
        screen.socket = old
        return screen, why

    def test_picture(self):
        screen, why = self.feed(HELLO + part(8, 4, 2, 1, RAW, bytes((1, 2, 3, 0, 9, 9, 9, 0))) + b"\2" + part(0, 0, 32, 24, SIZE) + part(0, 0, 64, 48, KEYS))
        self.assertEqual(why, [])
        self.assertEqual((screen.image.width(), screen.image.height()), (32, 24))
        screen, _ = self.feed(HELLO + part(8, 4, 1, 1, RAW, bytes((1, 2, 3, 0))))
        self.assertEqual(screen.image.pixelColor(8, 4).getRgb()[:3], (3, 2, 1))

    def test_pointer(self):
        self.assertEqual(self.feed(HELLO + part(99, 99, 9, 2, POINTER, bytes(9 * 2 * 4 + 4)))[1], [])
        self.assertEqual(self.feed(HELLO + part(0, 0, 0, 0, POINTER))[1], [])

    def test_clipboard_is_read_past(self):
        screen, why = self.feed(HELLO + b"\3\0\0\0" + struct.pack(">I", 5) + b"steal" + part(0, 0, 1, 1, RAW, bytes(4)))
        self.assertEqual(why, [])
        self.assertNotIn("steal", QApplication.clipboard().text())

    def test_a_black_theme_is_seen_too(self):
        def shows(paint):
            screen, seen = Screen(), []
            screen.ready.connect(lambda: seen.append(True))
            screen._resize(1280, 800)
            painter = QPainter(screen.image)
            paint(painter)
            painter.end()
            screen._first()
            return bool(seen)
        white = QColor(255, 255, 255)
        self.assertFalse(shows(lambda p: None))
        self.assertFalse(shows(lambda p: p.fillRect(0, 4, 900, 16, white)))      # the kernel's line of text
        self.assertTrue(shows(lambda p: p.fillRect(500, 380, 300, 40, white)))   # a name in the middle of a black window
        self.assertTrue(shows(lambda p: p.fillRect(0, 0, 1280, 800, QColor(12, 14, 17))))

    def test_nonsense(self):
        for name, data in {"outside": part(63, 0, 2, 1, RAW, bytes(8)), "huge": part(0, 0, 65535, 65535, SIZE), "none": part(0, 0, 0, 5, SIZE), "pointer": part(0, 0, 5000, 5000, POINTER),
                           "coding": part(0, 0, 1, 1, 7), "kind": b"\x63", "clipboard": b"\3\0\0\0\xff\xff\xff\xff"}.items():
            screen, why = self.feed(HELLO + data)
            self.assertEqual(len(why), 1, name)
        self.assertEqual(len(self.feed(b"RFB 003.008\n\1\2")[1]), 1)

    def test_noise(self):
        for _ in range(300):
            self.feed(HELLO + os.urandom(400), 50)

    def test_keys(self):
        self.assertEqual((scancode(30), scancode(103)), (30, 0xC8))


if __name__ == "__main__":
    unittest.main()
