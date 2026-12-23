"""The startup's picture: the Valcon mark, flat and still, in the middle of a black screen, and a thin
line below it that shows that the computer is working.

mark() is the part that stays from the first moment until the desktop is there. line(number) is the
only thing that moves: a short light runs along the line, and everything repeats after ROUND pictures.
Both are brightness from 0 to 1.
"""
import io
import subprocess

import numpy as np
from PIL import Image

WIDTH, HEIGHT = 400, 360       # of the picture; its middle is the middle of the screen
CENTRE_X = WIDTH // 2
MARK_Y, MARK_WIDTH = 110, 132  # of the mark's middle
LINE_Y, LINE_WIDTH, LINE_HEIGHT = 280, 160, 2
LIGHT_WIDTH = 48               # of the short light on the line
NAME_Y = 325                   # of the middle of the field for a passphrase, and of the login screen's
PER_SECOND, ROUND = 50, 80
FULL, TRACK = .60, .12         # Brightness: at the first a pixel has the accent color.


def mark(svg):
    png = subprocess.run(["rsvg-convert", "-w", str(MARK_WIDTH * 5), svg], check=True, capture_output=True).stdout
    shape = Image.open(io.BytesIO(png)).getchannel("A")
    shape = shape.crop(shape.getbbox())
    height = round(MARK_WIDTH * shape.height / shape.width)
    picture = Image.new("L", (WIDTH, HEIGHT))
    picture.paste(shape.resize((MARK_WIDTH, height), Image.LANCZOS), (CENTRE_X - MARK_WIDTH // 2, MARK_Y - height // 2))
    return np.asarray(picture, np.float32) / 255 * FULL


def line(number):
    done = number / ROUND
    start = (LINE_WIDTH + LIGHT_WIDTH) * done * done * (3 - 2 * done) - LIGHT_WIDTH  # It starts and ends out of sight.
    left = np.arange(LINE_WIDTH)
    covered = np.clip(np.minimum(left + 1, start + LIGHT_WIDTH) - np.maximum(left, start), 0, 1)
    picture = np.zeros((HEIGHT, WIDTH), np.float32)
    x = CENTRE_X - LINE_WIDTH // 2
    picture[LINE_Y:LINE_Y + LINE_HEIGHT, x:x + LINE_WIDTH] = TRACK + (FULL - TRACK) * covered
    return picture
