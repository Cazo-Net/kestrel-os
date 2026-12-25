"""Drawings of a terminal. They show what a setting does before it is chosen.

v is always what valcon-terminal calls the settings: {"prompt": "valcon", "font": "JetBrains Mono", ...}.
"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QLinearGradient, QPainterPath, QPen, QPixmap

from miniature import icon
from surface import faint, mix

HEAD = 38       # the height of a window's title bar


class Ink:
    """Writes in the terminal's font: from left to right, and line by line."""

    def __init__(self, paint, v, x, y, pixels=None):
        """Without pixels, the text has the size and the line spacing of the settings."""
        font = QFont(v["font"])
        font.setPixelSize(pixels) if pixels else font.setPointSizeF(float(v["font-size"]))
        font.setStyleHint(QFont.StyleHint.Monospace)
        bold = QFont(font)
        bold.setBold(True)
        self.paint, self.fonts, self.measure = paint, (font, bold), QFontMetricsF(font)
        self.high = self.measure.height()
        self.line = self.high * 1.35 if pixels else self.high + int(v["line-spacing"])
        self.left = self.x = x
        self.y = y      # the upper edge of the line

    def wide(self, text, bold=False):
        return QFontMetricsF(self.fonts[bold]).horizontalAdvance(text)

    def write(self, text, color, bold=False):
        self.paint.setFont(self.fonts[bold])
        self.paint.setPen(QColor(color))
        self.paint.drawText(round(self.x), round(self.y + self.measure.ascent()), text)
        self.x += self.wide(text, bold)

    def label(self, text, back, color):
        """Words on a filled box."""
        self.paint.fillRect(QRectF(self.x, self.y, self.wide(text, True), self.high), QColor(back))
        self.write(text, color, True)

    def next(self, lines=1):
        self.x = self.left
        self.y += self.line * lines

    def cursor(self, shape, color):
        wide, thick = self.measure.averageCharWidth(), max(2, self.high / 11)
        self.paint.fillRect({"block": QRectF(self.x, self.y, wide, self.high), "bar": QRectF(self.x, self.y, thick, self.high),
                             "underline": QRectF(self.x, self.y + self.measure.ascent() + 2, wide, thick)}[shape], QColor(color))

    def prompt(self, v, folder="~/Reports"):
        """The prompt in its style. What the user types comes after it."""
        style, text, accent = v["prompt"], v["text"], v["accent"]
        if style in ("valcon", "short"):
            self.label(f" {folder if style == 'valcon' else folder.split('/')[-1]} ", accent, v["background"])
            self.write("▸ ", accent)
        elif style == "minimal":
            self.write("❯ ", accent)
        else:
            self.write("valcon@valcon", accent, True)
            if style == "classic":
                self.write(":", text)
                self.write(folder, text, True)
                self.write("$ ", text)
            else:
                self.write(f" {folder}", text, True)
                self.next()
                self.write("❯ ", accent)


def _sheet(size, scale, color):
    """An empty picture and its painter."""
    picture = QPixmap(size * scale)
    picture.setDevicePixelRatio(scale)
    picture.fill(QColor(color))
    paint = QPainter(picture)
    paint.setRenderHint(QPainter.RenderHint.Antialiasing)
    return picture, paint


def prompt(size, scale, v):
    picture, paint = _sheet(size, scale, v["background"])
    ink = Ink(paint, v, 14, 0, max(9, min(13, round(size.width() / 16.5))))      # the longest prompt has 26 letters
    ink.y = (size.height() - 3 * ink.line) / 2 + (ink.line - ink.high) / 2
    ink.prompt(v)
    ink.write("ls", v["text"], v["prompt"] in ("valcon", "short"))
    ink.next()
    ink.write("scan.txt  notes.md", v["text"])
    if v["prompt"] != "two-line":
        ink.next()
        ink.prompt(v)
        ink.cursor(v["cursor"], v["text"])
    paint.end()
    return picture


def cursor(size, scale, v):
    picture, paint = _sheet(size, scale, v["background"])
    ink = Ink(paint, v, 0, 0, 24)
    ink.x = (size.width() - ink.wide("nmap") - ink.measure.averageCharWidth() * 1.4) / 2
    ink.y = (size.height() - ink.high) / 2
    ink.write("nmap", v["text"])
    ink.x += 3
    ink.cursor(v["cursor"], v["accent"])
    paint.end()
    return picture


def colors(size, scale, v, shades):
    """shades are the colors that programs write with."""
    picture, paint = _sheet(size, scale, v["background"])
    ink = Ink(paint, v, 14, 12, 12)
    ink.prompt(v, "~")
    ink.write("nmap", v["text"], True)
    for said in ((("22", 1), ("open", 2), ("ssh", 0)), (("80", 1), ("open", 2), ("http", 0)), (("443", 1), ("open", 2), ("https", 0))):
        ink.next()
        if ink.y + ink.high > size.height() - 18:
            break
        for i, (word, shade) in enumerate(said):
            ink.write(word.ljust(5) if i < 2 else word, shades[shade - 1] if shade else v["text"])
    step = (size.width() - 24) / len(shades)
    for i, shade in enumerate(shades):
        paint.fillRect(QRectF(14 + i * step, size.height() - 14, step - 4, 4), QColor(shade))
    paint.end()
    return picture


def font(size, scale, v):
    picture, paint = _sheet(size, scale, v["background"])
    ink = Ink(paint, v, 0, 0, 21)
    ink.x, ink.y = (size.width() - ink.wide("Aa 0O {}")) / 2, (size.height() - ink.high) / 2
    ink.write("Aa ", v["text"])
    ink.write("0O ", v["accent"])
    ink.write("{}", v["text"])
    paint.end()
    return picture


def window(size, scale, v, shades, desktop, small=.74):
    """A whole terminal window, a little smaller than a real one. Its background can be clear.

    The title bar and the frame have the colors of the desktop, which are miniature.Colors.
    """
    picture, paint = _sheet(size, scale, Qt.GlobalColor.transparent)
    paint.scale(small, small)
    box = QRectF(0, 0, size.width() / small, size.height() / small)
    edge = QPainterPath()
    edge.addRoundedRect(box.adjusted(.7, .7, -.7, -.7), 12, 12)
    paint.setClipPath(edge)
    paint.fillRect(box.adjusted(0, HEAD, 0, 0), faint(QColor(v["background"]), int(v["opacity"]) / 100))
    paint.fillRect(QRectF(0, 0, box.width(), HEAD), mix(desktop.window, desktop.text, .05))
    in_head = v["tab-bar"] == "always" and v["tab-position"] == "top"   # the tabs are in the title bar
    _tab(paint, "~/Reports" if in_head else "~/Reports — Konsole", desktop)
    for i, name in enumerate(("x", "chevron-up", "chevron-down")):
        icon(paint, name, QRectF(box.width() - 28 - i * 36, HEAD / 2 - 8, 16, 16), faint(desktop.text, .8))
    inside = box.adjusted(0, HEAD, 0, 0)
    if in_head:
        icon(paint, "plus", QRectF(158, HEAD / 2 - 9, 18, 18), faint(desktop.text, .7))
    elif v["tab-bar"] == "always":
        inside.setBottom(box.bottom() - 34)
        paint.fillRect(QRectF(0, inside.bottom(), box.width(), 34), mix(desktop.window, desktop.text, .03))
        paint.fillRect(QRectF(4, inside.bottom() + 5, 118, 25), faint(desktop.accent, .25))
        paint.setPen(desktop.text)
        paint.setFont(QFont())
        paint.drawText(QRectF(4, inside.bottom() + 5, 118, 25), Qt.AlignmentFlag.AlignCenter, "~/Reports")
    if v["scroll-bar"] != "hidden":
        paint.fillRect(QRectF(5 if v["scroll-bar"] == "left" else box.width() - 11, inside.bottom() - inside.height() * .45, 6, inside.height() * .4), faint(QColor(v["text"]), .35))
    _text(paint, inside, v, shades)
    paint.setClipping(False)
    paint.strokePath(edge, QPen(mix(desktop.window, desktop.text, .24), 1.4))
    light = QLinearGradient(box.width() * .3, 0, box.width() * .7, 0)
    for place, strength in ((0, 0), (.5, 1), (1, 0)):
        light.setColorAt(place, faint(desktop.accent, strength))
    paint.fillRect(QRectF(box.width() * .3, 0, box.width() * .4, 2.5), light)
    paint.end()
    return picture


def _tab(paint, title, desktop):
    face = QFont()
    wide = QFontMetricsF(face).horizontalAdvance(title) + 56
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(5, 5, wide, HEAD - 10), 8, 8)
    paint.fillPath(shape, mix(desktop.window, desktop.accent, .2))
    paint.strokePath(shape, QPen(mix(desktop.window, desktop.accent, .5), 1))
    icon(paint, "terminal-2", QRectF(16, HEAD / 2 - 9, 18, 18), desktop.accent)
    paint.setFont(face)
    paint.setPen(desktop.text)
    paint.drawText(QRectF(44, 0, wide, HEAD), Qt.AlignmentFlag.AlignVCenter, title)


def _text(paint, room, v, shades):
    """As much as there is room for: the greeting, a command with what it wrote, and the prompt."""
    text, accent, margin = QColor(v["text"]), QColor(v["accent"]), int(v["margin"])
    ink = Ink(paint, v, room.x() + margin, room.y() + margin)
    lines = (room.height() - 2 * margin + ink.line - ink.high) / ink.line
    prompt_lines, times, bold = 1 + (v["prompt"] == "two-line"), v["run-times"] == "on", v["prompt"] in ("valcon", "short")
    greets = v["greeting"] == "on" and lines >= 5 + prompt_lines
    lines -= 5 * greets + prompt_lines
    if greets:
        high = 4 * ink.line - (ink.line - ink.high)
        icon(paint, "valcon", QRectF(ink.x + 2, ink.y, high, high), accent)
        ink.left += high + 34
        paint.fillRect(QRectF(ink.left - 20, ink.y, 1.6, high), faint(text, .35))
        ink.x = ink.left
        ink.write("Valcon", text, True)
        for said in (" OS", "Developed by CAZO NET", "Debian 13   x86_64", "Kernel 6.12"):
            ink.write(said, text)
            ink.next()
        ink.left = ink.x = room.x() + margin
        ink.next()
    ports = ("22/tcp", "ssh"), ("80/tcp", "http"), ("443/tcp", "https")
    said = min(len(ports), int(lines - prompt_lines - times))
    if said > 0:
        ink.prompt(v)
        ink.write("nmap 192.0.2.10", text, bold)
        for port, name in ports[:said]:
            ink.next()
            ink.write(port.ljust(9), text)
            ink.write("open  ", shades[1])
            ink.write(name, text)
        ink.next()
        if times:
            ink.x = room.right() - margin - ink.wide("2.4 s")
            ink.write("2.4 s", faint(text, .55))
            ink.next()
    ink.prompt(v)
    if said <= 0 and not greets:
        ink.write("nmap 192.0.2.10", text, bold)
    ink.cursor(v["cursor"], text)
