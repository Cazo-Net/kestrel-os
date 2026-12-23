"""What the startup's pictures have in common: brightness, its colors, and text in Saira."""
import io
import pathlib
import struct
import sys
import zlib

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "themes"))
from drawing import rgb   # noqa: E402

SAIRA = HERE.parent / "downloads/Saira.ttf"
INK, FAINT = "#F2EFEA", "#8A7A66"


def levels(light):
    """Brightness as whole numbers. What nobody can see is black, so that it takes no space."""
    picture = np.clip(light * 255 + .5, 0, 255).astype(np.uint8)
    picture[picture < 3] = 0
    return picture


def ramp(accent):
    """The color of each brightness: from black over the accent color to nearly white."""
    a = np.array(rgb(accent)) / 255
    stops = {0: a * 0, .10: .15 * a ** 1.6, .30: .47 * a ** 1.4, .60: a, .82: a + (1 - a) * .45, 1: a + (1 - a) * .9}
    return np.array([[np.interp(i / 255, list(stops), [c[k] for c in stops.values()]) for k in range(3)] for i in range(256)])


def chunk(name, data):
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def palette(accent):
    """The palette of a PNG file. The pictures aren't transparent: Plymouth needs several times as long for
    such ones, and the starting system needs the processor."""
    return chunk(b"PLTE", (ramp(accent) * 255).round().astype(np.uint8).tobytes())


PALETTE_SIZE = len(palette("#FFFFFF"))


def png(picture):
    """The parts of a PNG file before and after the palette."""
    file = io.BytesIO()
    Image.fromarray(picture).save(file, "PNG", optimize=True)
    file = file.getvalue()
    return file[:8] + chunk(b"IHDR", file[16:25] + b"\3" + file[26:29]), file[33:]  # 3: with a palette


def cropped(light):
    """The part of a picture that isn't black, and its place."""
    picture = levels(light)
    rows, columns = picture.any(1).nonzero()[0], picture.any(0).nonzero()[0]
    return picture[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1], columns[0], rows[0]


def font(size, weight, width=100):
    """Saira, drawn four times as large as needed."""
    f = ImageFont.truetype(SAIRA, 4 * size)
    f.set_variation_by_axes([weight, width])
    return f


def text(content, f, color, height, spacing=0):
    """A line of text, with its base line at three quarters of the height."""
    width = sum(f.getlength(c) + 4 * spacing for c in content) - 4 * spacing
    mask = Image.new("L", (int(width) // 8 * 8 + 32, 4 * height))
    draw, x = ImageDraw.Draw(mask), (mask.width - width) / 2
    for c in content:
        draw.text((x, 3 * height), c, 255, f, anchor="ls")
        x += f.getlength(c) + 4 * spacing
    picture = Image.new("RGBA", (mask.width // 4, height), color)
    picture.putalpha(mask.resize(picture.size, Image.LANCZOS))
    return picture
