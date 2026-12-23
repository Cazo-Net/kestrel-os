#!/usr/bin/env python3
"""Pictures of light for the large cards of Valcon's windows: the falcon of the startup, close up, and what the apps are for.

usage: generate.py OUTPUT

A file holds only how bright each point is. Each window gives it the accent color of its theme,
see light() in surface.py. A picture is twice as large as it is shown and gets dark to its left,
where the words are.
"""
import pathlib
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "startup"))
import falcon  # noqa: E402
import things  # noqa: E402

FINE = 4                        # how many times as many points as in the startup
WIDTH, HEIGHT = 1440, 540
UNIT = 450                      # pixels of one length in space
CAMERA_ANGLE, CAMERA_DISTANCE = .30, 3.6
RINGS = ((2.0, .10), (1.46, .15), (1.0, .28), (.66, .13), (.34, .12))   # radius and brightness

# The way the bird flies, how it leans, its wing beat and the height of that, its size and its place.
PICTURES = {
    "strike": dict(yaw=2.2, pitch=.18, roll=.2, beat=.22, strength=.6, size=.86, at=(.16, -.1, .44)),
    "glide": dict(yaw=3.45, pitch=.10, roll=-.55, beat=.12, strength=.5, size=.80, at=(.16, 0, .55)),
}


def blurred(a, radius):
    """Three box blurs, which come close to a Gaussian one."""
    size = 2 * radius + 1
    for axis in (0, 1) * 3:
        total = np.pad(a, [(radius + 1, radius) if k == axis else (0, 0) for k in (0, 1)]).cumsum(axis)
        count = a.shape[axis]
        a = (np.take(total, range(size, size + count), axis) - np.take(total, range(count), axis)) / size
    return a


class Picture:
    def __init__(self, middle=930, ground=470):
        self.middle, self.ground = middle, ground
        self.sum = np.zeros(WIDTH * HEIGHT)

    def project(self, points):
        x, y, z = points[:, :3].T
        sin, cos = np.sin(CAMERA_ANGLE), np.cos(CAMERA_ANGLE)
        near = CAMERA_DISTANCE / np.maximum(CAMERA_DISTANCE + y * cos - z * sin, .2)
        return self.middle + x * near * UNIT, self.ground - (z * cos + y * sin) * near * UNIT, near

    def shine(self, points, light):
        """Add points of light, each spread over the four pixels around it."""
        x, y, near = self.project(points)
        light = light * near
        x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
        fx, fy = x - x0, y - y0
        for dx, dy, share in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
            column, row = x0 + dx, y0 + dy
            seen = (column >= 0) & (column < WIDTH) & (row >= 0) & (row < HEIGHT)
            self.sum += np.bincount((row * WIDTH + column)[seen], (light * share)[seen], WIDTH * HEIGHT)

    def glow(self, scale, radius):
        rows, columns = HEIGHT // scale, WIDTH // scale
        light = self.sum.reshape(HEIGHT, WIDTH)[:rows * scale, :columns * scale]
        small = blurred(light.reshape(rows, scale, columns, scale).mean((1, 3)), radius)
        return np.asarray(Image.fromarray(small.astype(np.float32)).resize((WIDTH, HEIGHT), Image.BICUBIC))

    def rings(self, strength=1.):
        for radius, light in RINGS:
            angle = np.linspace(0, 2 * np.pi, int(16000 * radius))
            self.shine(np.column_stack([radius * np.cos(angle), radius * np.sin(angle), 0 * angle]), np.full(len(angle), light * strength))

    def finish(self, x, y, dark, whole, air=.13):
        """The picture, with lit air around the point x, y. It is black before dark, and complete from whole on."""
        light = .75 * self.sum.reshape(HEIGHT, WIDTH)
        for scale, radius, strength in ((2, 1, .8), (4, 3, 1.1), (8, 6, 1.1), (16, 9, 1.2), (32, 11, 1.1)):
            light = light + self.glow(scale, radius) * strength
        row, column = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
        warm = np.exp(-((column - x) / 470) ** 2 - ((row - y) / 290) ** 2)
        fade = np.clip((column - dark) / (whole - dark), 0, 1)
        return (1 - np.exp(-1.2 * light) * (1 - air * warm)) * fade * fade * (3 - 2 * fade)


def fly(yaw, pitch, roll, beat, strength, size, at):
    random = np.random.default_rng(5)
    picture, at = Picture(), np.array(at)
    bird = falcon.falcon(beat, strength)
    bird[:, :3] = falcon.turned(bird[:, :3], yaw, pitch, roll) * size + at
    picture.shine(bird, bird[:, 3] * .46)
    picture.rings()
    back = -np.array([np.cos(yaw) * np.cos(pitch), np.sin(yaw) * np.cos(pitch), np.sin(pitch)])
    aside = np.array([-np.sin(yaw), np.cos(yaw), 0])
    way = np.linspace(0, 1, 7000)[:, None]
    for start, bend, light in ((falcon.TIPS[0], .2, .2), (falcon.TIPS[1], -.2, .2), (-30, .05, .1)):    # threads from its wings and tail
        thread = bird[start, :3] + back * 2.8 * way + np.array([0, 0, 1]) * bend * np.sin(way * 3.6) * way
        picture.shine(thread + aside * bend * .7 * (np.sin(way * 3 + .6) - np.sin(.6)), light * (1 - way[:, 0]) ** 1.7)
    sparks = at + back * random.random((420, 1)) ** .6 * 2.6 + random.normal(0, 1, (420, 3)) * (.26, .26, .2)
    picture.shine(sparks, random.random(420) ** 3 * 9)
    x, y, _near = picture.project(at[None])
    return picture.finish(x, y, 0, 600)


def stage():
    """Only the rings, for the small desktop in Valcon Customize to stand on."""
    picture = Picture(middle=978, ground=430)
    picture.rings(1.6)
    x, y, _near = picture.project(np.array([(0, 0, .4)]))
    return picture.finish(x, y, 0, 600, .34)


def show(name):
    picture = Picture()
    picture.shine(*things.thing(name))
    return picture.finish(1030, 250, 130, 790)


def main():
    out = pathlib.Path(sys.argv[1]) / "usr/share/valcon/light"
    out.mkdir(parents=True, exist_ok=True)
    falcon.build(FINE)
    for name in ["stage", *PICTURES, *things.THINGS]:
        light = stage() if name == "stage" else fly(**PICTURES[name]) if name in PICTURES else show(name)
        Image.fromarray((np.clip(light, 0, 1) * 255 + .5).astype(np.uint8)).save(out / f"{name}.webp", quality=88, method=6)


if __name__ == "__main__":
    main()
