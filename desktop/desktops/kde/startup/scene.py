"""The startup's picture: the Valcon mark in the middle of a black screen, small and flat. Bright points
draw the falcon's outline once, and light fills it from the feathers to the beak. From then on it stays
lit until the desktop is there. While the computer works, a gleam passes over it in every round.

Scene.mark is the falcon in full light. It stands still wherever the computer waits for the user.
Scene.light(number) is one picture of the animation. Number 0 shows the falcon at rest, as the start
menu does before the boot screen comes. BEGIN is the first picture of a round. It looks like the mark,
and so does LAST, which stays for the rest of the round. All are brightness from 0 to 1.
"""
import pathlib
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

WIDTH, HEIGHT = 400, 360       # of the picture; its middle is the middle of the screen
MARK_Y, MARK_WIDTH = 110, 132  # of the mark's middle
NAME_Y = 325                   # of the middle of the field for a passphrase, and of the login screen's
PER_SECOND = 50
BEGIN, LAST, ROUND = 86, 146, 120  # A round has ROUND pictures. Those after LAST look like it, so they aren't drawn.
FULL, REST = .60, .14          # Brightness: at the first a pixel has the accent color.
DRAWN, FILLED = 1.05, 1.40     # When the outline is complete, and when the light is at the beak, in seconds
GLEAM = .22                    # How much brighter the gleam is than the mark
FINE = 4                       # Everything is drawn so many times as large, and then made smaller.


def outlines(svg):
    """The mark's shapes as lists of points. It has only straight lines and Bézier curves with absolute places."""
    shapes = []
    for path in re.findall(r'<path[^>]* d="([^"]+)"', pathlib.Path(svg).read_text()):
        points = []
        for command, numbers in re.findall(r"([MLHVC])([^A-Z]*)", path):
            values = [float(number) for number in re.findall(r"-?[\d.]+", numbers)]
            if command == "H":
                points += [(x, points[-1][1]) for x in values]
            elif command == "V":
                points += [(points[-1][0], y) for y in values]
            elif command == "C":
                for i in range(0, len(values), 6):
                    a, b, c, d = np.array([*points[-1], *values[i:i + 6]]).reshape(4, 2)
                    points += [tuple((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t * t * c + t ** 3 * d)
                               for t in np.linspace(0, 1, 25)[1:]]
            else:
                points += zip(values[::2], values[1::2])
        shapes.append(np.array(points + points[:1]))
    return shapes


def smooth(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def brightness(picture):
    return np.asarray(picture.resize((WIDTH, HEIGHT), Image.LANCZOS), np.float32) / 255


class Scene:
    def __init__(self, svg):
        shapes = outlines(svg)
        least, most = np.concatenate(shapes).min(0), np.concatenate(shapes).max(0)
        scale = MARK_WIDTH / (most - least)[0]
        height = (most - least)[1] * scale
        corner = np.array([(WIDTH - MARK_WIDTH) / 2, round(MARK_Y - height / 2)])
        self.shapes = [((points - least) * scale + corner) * FINE for points in shapes]
        self.lengths = [np.r_[0, np.cumsum(np.hypot(*np.diff(points, axis=0).T))] for points in self.shapes]

        big = Image.new("L", (WIDTH * FINE, HEIGHT * FINE))
        for points in self.shapes:
            ImageDraw.Draw(big).polygon([tuple(point) for point in points], 255)
        self.mark = brightness(big) * FULL
        # The way of the light: 0 at the lowest feather and 1 at the beak.
        y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
        self.way = (.86 * (x - corner[0]) + .5 * (corner[1] + height - y)) / (.86 * MARK_WIDTH + .5 * height)

    def outline(self, begin, end, width):
        """The part of the outline between two places from 0 to 1. Each shape is drawn from two sides at once."""
        big = Image.new("L", (WIDTH * FINE, HEIGHT * FINE))
        for points, lengths in zip(self.shapes, self.lengths):
            for side in (0, .5):
                places = (side + np.linspace(begin, end, 400) / 2) * lengths[-1]
                line = zip(np.interp(places, lengths, points[:, 0]), np.interp(places, lengths, points[:, 1]))
                ImageDraw.Draw(big).line(list(line), 255, width, joint="curve")
        return big

    def gleam(self, time):
        """The lit mark with the gleam on its way from the feathers to the beak. At the times 0 and 1 it is outside."""
        place = -.45 + 1.9 * smooth(time)
        return self.mark * (1 + GLEAM / FULL * np.exp(-((self.way - place) / .16) ** 2))

    def light(self, number):
        if number >= BEGIN:
            return self.gleam((number - BEGIN) / (LAST - BEGIN))
        seconds = number / PER_SECOND
        drawn = smooth(seconds / DRAWN)
        past = 1.4 * smooth((seconds - DRAWN + .1) / (FILLED - DRAWN + .1)) - .1 - self.way
        lit = np.clip(past / .05, 0, 1)
        glow = .4 * lit * np.exp(-np.maximum(past, 0) / .12)
        picture = self.mark / FULL * (REST + (FULL - REST) * lit + glow)
        if drawn > 0:
            # Half of its width is outside the falcon, so it goes once the light is there.
            stays = 1 - smooth((seconds - FILLED + .1) / .3)
            picture = np.maximum(picture, brightness(self.outline(0, drawn, 6)) * FULL * stays)
        if 0 < drawn < 1:
            points = self.outline(max(drawn - .1, 0), drawn, 9)
            picture = np.maximum(picture, brightness(points) * .95)
            picture += .35 * brightness(points.resize((WIDTH, HEIGHT)).filter(ImageFilter.GaussianBlur(3)))
        return np.clip(picture, 0, 1)
