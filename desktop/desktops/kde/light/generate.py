#!/usr/bin/env python3
"""Pictures of thin lines for the large cards of Valcon's windows: a falcon, close up, and what the apps are for.

usage: generate.py OUTPUT

A file holds only how bright each point is. Each window gives it the accent color of its theme,
see light() in surface.py. A picture is twice as large as it is shown and gets dark to its left,
where the words are.
"""
import pathlib
import sys

import numpy as np
from PIL import Image

import falcon
import things

FINE = 4                        # how many times as many points as the bird needs from afar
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

    def soft(self, scale, radius):
        rows, columns = HEIGHT // scale, WIDTH // scale
        light = self.sum.reshape(HEIGHT, WIDTH)[:rows * scale, :columns * scale]
        small = blurred(light.reshape(rows, scale, columns, scale).mean((1, 3)), radius)
        return np.asarray(Image.fromarray(small.astype(np.float32)).resize((WIDTH, HEIGHT), Image.BICUBIC))

    def rings(self, strength=1.):
        for radius, light in RINGS:
            angle = np.linspace(0, 2 * np.pi, int(16000 * radius))
            self.shine(np.column_stack([radius * np.cos(angle), radius * np.sin(angle), 0 * angle]), np.full(len(angle), light * strength))

    def finish(self, dark, whole):
        """The picture: thin lines without a glow around them. It is black before dark, and complete from whole on."""
        light = 1.5 * self.sum.reshape(HEIGHT, WIDTH) + 1.2 * self.soft(2, 1)      # a line is about two points wide, or it would break up
        fade = np.clip((np.arange(WIDTH) - dark) / (whole - dark), 0, 1)
        return .75 * (1 - np.exp(-1.2 * light)) * fade * fade * (3 - 2 * fade)


def fly(yaw, pitch, roll, beat, strength, size, at):
    picture, at = Picture(), np.array(at)
    bird = falcon.falcon(beat, strength)
    bird[:, :3] = falcon.turned(bird[:, :3], yaw, pitch, roll) * size + at
    picture.shine(bird, bird[:, 3] * .46)
    picture.rings()
    return picture.finish(0, 600)


def stage():
    """Only the rings, for the small desktop in Valcon Customize to stand on."""
    picture = Picture(middle=978, ground=430)
    picture.rings(1.6)
    return picture.finish(0, 600)


def show(name):
    picture = Picture()
    picture.shine(*things.thing(name))
    return picture.finish(130, 790)


def main():
    out = pathlib.Path(sys.argv[1]) / "usr/share/valcon/light"
    out.mkdir(parents=True, exist_ok=True)
    falcon.build(FINE)
    for name in ["stage", *PICTURES, *things.THINGS]:
        light = stage() if name == "stage" else fly(**PICTURES[name]) if name in PICTURES else show(name)
        Image.fromarray((np.clip(light, 0, 1) * 255 + .5).astype(np.uint8)).save(out / f"{name}.webp", quality=88, method=6)


if __name__ == "__main__":
    main()
