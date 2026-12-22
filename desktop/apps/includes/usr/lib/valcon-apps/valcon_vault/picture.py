"""Show a picture from the vault without letting it near the vault.

A picture taken as evidence can be hostile, and this app holds the key. So another process
decodes it in a sandbox and hands back nothing but plain pixels.
"""
import re
import subprocess
import sys

from valcon_apps import sandbox

LARGEST = 40 << 20
KINDS = {b"\x89PNG\r\n\x1a\n": b"png", b"\xff\xd8\xff": b"jpeg"}
SIDE = 2000


def kind(data):
    return next((k for start, k in KINDS.items() if data.startswith(start)), None)


def decode(data):
    """Return width, height and RGB bytes. Raises ValueError if it is not a picture we can show."""
    if not kind(data):
        raise ValueError("Only PNG and JPEG pictures can be shown here.")
    argv = sandbox.wrap(["/usr/bin/python3", "-I", "-c", WORKER, str(SIDE), kind(data).decode()])
    try:
        p = subprocess.run(argv, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
    except subprocess.TimeoutExpired:
        raise ValueError("This picture took too long to read.") from None
    size = re.match(rb"(\d{1,4}) (\d{1,4})\n", p.stdout)
    if p.returncode or not size:
        raise ValueError("This picture is damaged or too large to show.")
    w, h = int(size[1]), int(size[2])
    pixels = p.stdout[size.end():]
    if not (0 < w <= SIDE and 0 < h <= SIDE and len(pixels) == w * h * 3):
        raise ValueError("This picture is damaged.")
    return w, h, pixels


WORKER = """
import resource, sys
resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
from PySide6.QtCore import QBuffer, QByteArray, QCoreApplication, Qt
from PySide6.QtGui import QImage, QImageReader
side, kind = int(sys.argv[1]), sys.argv[2]
buffer = QBuffer()
buffer.setData(QByteArray(sys.stdin.buffer.read()))
buffer.open(QBuffer.OpenModeFlag.ReadOnly)
reader = QImageReader(buffer, kind.encode())
reader.setAutoTransform(True)
size = reader.size()
if size.width() > side or size.height() > side:
    reader.setScaledSize(size.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio))
image = reader.read()
if image.isNull():
    sys.exit(1)
image = image.convertToFormat(QImage.Format.Format_RGB888)
w, h, step = image.width(), image.height(), image.bytesPerLine()
raw = bytes(image.constBits())
sys.stdout.buffer.write(b"%d %d\\n" % (w, h) + b"".join(raw[y * step:y * step + w * 3] for y in range(h)))
"""
