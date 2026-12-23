"""What the startup's pictures have in common: light, its colors, and the name in Saira."""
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


def together(*lights):
    """Lights add up, but never beyond white."""
    left = 1
    for light in lights:
        left = left * (1 - light)
    return 1 - left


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


def palette(accent, solid=False):
    """The palette of a PNG file. A color is as transparent as it is dark, so that light adds up. Solid
    colors are for pictures that hold everything there is to see at their place."""
    color = ramp(accent)
    strength = np.ones(256) if solid else color.max(1)
    color = color / np.maximum(strength, 1e-6)[:, None]
    color, strength = ((v * 255).round().astype(np.uint8) for v in (color, strength))
    return chunk(b"PLTE", color.tobytes()) + chunk(b"tRNS", strength.tobytes())


PALETTE_SIZE = len(palette("#FFFFFF"))


def png(picture):
    """The parts of a PNG file before and after the palette."""
    file = io.BytesIO()
    Image.fromarray(picture).save(file, "PNG", optimize=True)
    file = file.getvalue()
    return file[:8] + chunk(b"IHDR", file[16:25] + b"\3" + file[26:29]), file[33:]  # 3: with a palette


def cropped(light, still=None):
    """The part of a picture that isn't black, and its place. With the still picture behind it, if there is one."""
    picture = levels(light)
    rows, columns = picture.any(1).nonzero()[0], picture.any(0).nonzero()[0]
    if still is not None:
        picture = levels(together(light, still))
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


MAKER = "CAZO NET", font(12, 500), FAINT, 20, 5


def letters():
    """The pictures of the name's letters, and each letter with its place beside the middle."""
    f, content, spacing = font(32, 400), "VALCON OS", 14
    places, x = [], 0
    for c in content:
        width = f.getlength(c) / 4
        places.append((c, x + width / 2))
        x += width + spacing
    return {c: text(c, f, INK, 44) for c in content if c != " "}, [(c, x_ - (x - spacing) / 2) for c, x_ in places if c != " "]


def name():
    """The whole name with the maker below it, the letters' middle 22 pixels from the top."""
    pictures, row = letters()
    out = Image.new("RGBA", (440, 66))
    for c, x in row:
        out.alpha_composite(pictures[c], (int(220 + round(x, 1) - pictures[c].width / 2), 0))
    maker = text(*MAKER)
    out.alpha_composite(maker, ((440 - maker.width) // 2, 42))
    return out
