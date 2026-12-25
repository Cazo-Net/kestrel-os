#!/usr/bin/python3
"""Draw Valcon's wallpapers. All of them are computed here, from no outside images.

usage: generate.py OUTPUT_DIR [WIDTH [NAME...]]
Writes OUTPUT_DIR/usr/share/wallpapers/Valcon<Name>/. The seeds are fixed, so every build
draws the same pictures. A theme names the one it starts with in themes/*.toml.
"""
import io
import json
import multiprocessing
import pathlib
import re
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

OUT = pathlib.Path(sys.argv[1]) / "usr/share/wallpapers"
W = int(sys.argv[2]) if len(sys.argv) > 2 else 3840
H = W * 9 // 16
S = W / 3840   # drawings use the coordinates of a 3840x2160 screen
LOGO = next(folder / "art/logo.svg" for folder in pathlib.Path(__file__).resolve().parents if (folder / "art/logo.svg").is_file())   # the image build copies this folder next to art
X, Y = np.meshgrid((np.arange(W, dtype=np.float32) + .5) / S, (np.arange(H, dtype=np.float32) + .5) / S)


def color(text):
    return np.array([int(text[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


def gradient(amount, *stops):
    """Colors for amounts from 0 to 1. A stop is (position, color)."""
    at = [p for p, _ in stops]
    colors = np.array([color(c) for _, c in stops])
    return np.stack([np.interp(amount, at, colors[:, i]).astype(np.float32) for i in range(3)], -1)


def over(picture, tint, mask):
    """Paint a color (or another picture) on the picture where the mask is above 0."""
    tint = color(tint) if isinstance(tint, str) else tint
    picture += (tint - picture) * np.clip(mask, 0, 1)[..., None]


def add(picture, tint, light):
    """Add light, softened where the picture is bright already."""
    glow = color(tint) * np.maximum(light, 0)[..., None]
    picture += glow * (1 - np.clip(picture, 0, 255) / 255)


def step(low, high, value):
    """0 below low, 1 above high, and a smooth way between."""
    t = np.clip((value - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


GRID = np.random.default_rng(77).random((256, 256)).astype(np.float32)


def noise(x, y, slopes=False):
    """Smooth noise from 0 to 1, with one random value for every whole x and y. With its slopes in x and y if asked."""
    x, y = np.broadcast_arrays(x, y)
    result = np.empty((3 if slopes else 1, *x.shape), np.float32)
    flat, x, y = result.reshape(len(result), -1), x.reshape(-1), y.reshape(-1)
    for start in range(0, flat.shape[1], 32768):      # small pieces stay in the processor's cache: three times as fast
        part = slice(start, start + 32768)
        i, j = np.floor(x[part]), np.floor(y[part])
        f, g = (x[part] - i).astype(np.float32), (y[part] - j).astype(np.float32)
        if slopes:
            df, dg = 30 * (f * (f - 1)) ** 2, 30 * (g * (g - 1)) ** 2
        f, g = f * f * f * (f * (f * 6 - 15) + 10), g * g * g * (g * (g * 6 - 15) + 10)
        i, j = i.astype(np.int32) & 255, j.astype(np.int32) & 255
        here, right = j * 256 + i, j * 256 + ((i + 1) & 255)
        under = ((j + 1) & 255) * 256
        top, end = GRID.take(here), GRID.take(under + i)
        top_way, end_way = GRID.take(right) - top, GRID.take(under + ((i + 1) & 255)) - end
        top += top_way * f
        end += end_way * f
        flat[0, part] = top + (end - top) * g
        if slopes:
            flat[1, part], flat[2, part] = (top_way + (end_way - top_way) * g) * df, (end - top) * dg
    return result if slopes else result[0]


def layer(draw_it, blur=0, scale=2):
    """A mask from 0 to 1, drawn with Pillow at a higher size for smooth edges."""
    image = Image.new("L", (W * scale, H * scale))
    draw_it(ImageDraw.Draw(image), S * scale)
    mask = np.asarray(image.resize((W, H), Image.Resampling.BOX), np.float32) / 255
    return soften(mask, blur) if blur else mask


def soften(mask, radius):
    """A wide blur. It is done on a small copy, which looks the same."""
    small, (high, across) = max(1, int(radius * S / 6)), mask.shape
    image = Image.fromarray(np.clip(mask, 0, 1).astype(np.float32)).resize((max(1, across // small), max(1, high // small)), Image.Resampling.BOX)
    pad = int(radius * S / small * 3) + 1      # Pillow can't blur fractions, so this does it with sums
    line = np.exp(-(np.arange(-pad, pad + 1) / (radius * S / small)) ** 2 / 2).astype(np.float32)
    line /= line.sum()
    wide = np.pad(np.asarray(image), pad, "edge")
    wide = sum(wide[n:wide.shape[0] - 2 * pad + n] * v for n, v in enumerate(line))
    wide = sum(wide[:, n:wide.shape[1] - 2 * pad + n] * v for n, v in enumerate(line))
    return np.asarray(Image.fromarray(wide).resize((across, high), Image.Resampling.BICUBIC))


def logo(x, y, width):
    """The falcon of Valcon's logo as a mask."""
    paths = "".join(f'<path d="{d}"/>' for d in re.findall(r' d="([^"]+)"', LOGO.read_text()))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 3840 2160" width="{W}" height="{H}">'
           f'<g transform="translate({x} {y}) scale({width / 797}) translate(-55 -60)">{paths}</g></svg>')
    png = subprocess.run(["rsvg-convert"], input=svg.encode(), stdout=subprocess.PIPE, check=True).stdout
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA").getchannel("A"), np.float32) / 255


def moved(mask, dx, dy):
    """The mask at another place. Its edges are stretched into what gets free."""
    high, across = mask.shape
    row = np.clip(np.arange(high) - round(dy * S), 0, high - 1)
    column = np.clip(np.arange(across) - round(dx * S), 0, across - 1)
    return mask[row][:, column]


def wing(x0, y0, first):
    """The light on a falcon's wing from close up. All feathers come from one place outside the picture."""
    rng = np.random.default_rng(4)
    light = np.full((H, W), .05, np.float32)
    for row, (length, width) in enumerate(((3950, 260), (3300, 225), (2650, 195), (2000, 165), (1400, 135))):
        for i in range(13):     # the long ones lie below
            angle = np.radians(first + i * 7.6 + row % 2 * 3.8)
            long = length * (1 + .03 * rng.normal())
            dx, dy = np.cos(angle), np.sin(angle)
            # Only the part of the picture that this feather and its shadow reach.
            reach, ends = width + 290, ((x0, x0 + dx * long), (y0, y0 + dy * long))
            (left, right), (top, low) = [(int(np.clip((min(v) - reach) * S, 0, most)), int(np.clip((max(v) + reach) * S, 0, most)))
                                         for v, most in zip(ends, (W, H))]
            if right - left < 9 or low - top < 9:
                continue
            part = slice(top, low), slice(left, right)
            x, y, here = X[part], Y[part], light[part]
            along = ((x - x0) * dx + (y - y0) * dy) / long     # 0 at its root, 1 at its tip
            aside = (y - y0) * dx - (x - x0) * dy + 60 * np.sin(along * 2.2)
            tip = np.sqrt(np.clip(1 - np.clip((along - .72) / .28, 0, 1) ** 2.2, 0, 1))
            half = width * np.clip(np.minimum(1, along * 3.2 + .2) * tip, 0, 1) + 1e-3
            across = aside / half                               # -1 at the lit edge, 1 at the other
            inside = np.clip((1 - np.abs(across)) * half * S / 2.2, 0, 1) * ((along > 0) & (along < 1))
            here *= 1 - .72 * moved(soften(inside, 64), -18, 26) * (1 - inside)     # its shadow
            barbs = np.sin(along * long * .30 + np.abs(aside) * .34) * .5 + .5
            shine = (.14 + .27 * np.clip(.55 - across * .62, 0, 1) ** 1.5 + .03 * barbs * np.clip(1 - np.abs(across), 0, 1)
                     + .20 * np.exp(-((across - .03) * half / 4) ** 2) * np.clip(1.1 - along, 0, 1)
                     + .20 * np.exp(-((1 + across) * half / 5) ** 2))
            shine *= (.62 + .10 * row) * (1 - .25 * np.clip(along - .6, 0, 1))
            here += (shine - here) * inside
    light *= 1.15 * (1 - .45 * ((X / 3840 - .55) ** 2 * 1.6 + (Y / 2160 - .45) ** 2 * 1.2))
    return np.clip(light, 0, 1)


def feathers():
    """Warm black feathers, the picture of the theme Plume."""
    return gradient(wing(3840 * 1.02, 2160 * -.28, 96), (0, "#0B0A09"), (.2, "#1E1C1A"), (.5, "#57504A"), (1, "#CDBFAE"))


def down():
    """The same wing in white, for light themes."""
    return gradient(wing(3840 * 1.02, 2160 * -.28, 96), (0, "#BDB6AC"), (.08, "#CFC9C0"), (.25, "#E6E2DB"), (.5, "#F6F4F0"), (1, "#FFFFFF"))


def terrain(height, eye, horizon, focal, sun, near=8, far=900, count=4200, rows=2):
    """Look over a land. height(x, z) gives its height, z runs away from the eye.

    Returns, for every point of the screen, the light on the ground, its x, z and height, how steep it
    is, and how much of the point is ground. Every point is the middle of two, for smooth edges."""
    away = np.geomspace(near, far, count).astype(np.float32)[:, None]
    side = ((X[0] - 1920) / focal)[None]
    land = height(side * away, np.broadcast_to(away, (count, W)))
    screen = horizon + (eye - land) / away * focal
    crest = np.minimum.accumulate(screen, 0)
    y = (np.arange(H * rows, dtype=np.float32) + .5) / S / rows
    hit = np.stack([np.searchsorted(-crest[:, c], -y) for c in range(W)], 1)      # the first ground at or above a point
    ground = hit < count
    k = np.clip(hit, 1, count - 1)
    before, after = np.take_along_axis(screen, k - 1, 0), np.take_along_axis(screen, k, 0)
    part = np.clip((before - y[:, None]) / np.maximum(before - after, 1e-4), 0, 1)
    z = away[k - 1, 0] + (away[k, 0] - away[k - 1, 0]) * part
    x, sun = side * z, np.array(sun, np.float32) / np.linalg.norm(sun)
    gx, gz = x[ground], z[ground]       # the sky needs no work
    e = .03 + gz * .0011
    here = height(gx, gz)
    dx, dz = (height(gx + e, gz) - here) / e, (height(gx, gz + e) - here) / e
    size = 1 / np.sqrt(dx * dx + dz * dz + 1)

    def spread(values, sky):
        full = np.full(ground.shape, sky, np.float32)
        full[ground] = values
        return full
    light, steep = spread(np.clip((-dx * sun[0] + sun[1] - dz * sun[2]) * size, 0, 1), 0), spread(1 - size, 0)
    here = spread(here, 0)
    # Hills between the ground and the sun. A soft shadow does not need every point.
    thin = slice(None, None, rows), slice(None, None, 2)
    land = ground[thin]
    sx, sz, sh, shade = x[thin][land], z[thin][land], here[thin][land], np.ones(land.shape, np.float32)
    dark = np.ones_like(sx)
    for far_off in np.geomspace(.6, 80, 34):
        over_it = height(sx + sun[0] * far_off, sz + sun[2] * far_off) - (sh + sun[1] * far_off)
        dark = np.minimum(dark, 1 - np.clip(over_it / (.12 + far_off * .06) + .5, 0, 1))
    shade[land] = dark
    light *= np.asarray(Image.fromarray(shade).resize((W, H * rows), Image.Resampling.BICUBIC))

    def middle(values):
        return np.asarray(values, np.float32).reshape(H, rows, W).mean(1)
    return [middle(v) for v in (light, x, z, here, steep, ground)]


def dune(x, z):
    """Large dunes. Their crests wind away from the eye, with a long side to the left and a steep one to the right."""
    across = x * .030 + z * .0105 + 1.9 * noise(x * .010 + 3, z * .021 + 7) + .55 * noise(x * .030 + 9, z * .045 + 40)
    t = across - np.floor(across)
    up, down = t / .60, (t - .60) / .40
    rise = np.where(t < .60, up * up * (1.7 - .7 * up), 1 - down * down * (3 - 2 * down))
    return 10.5 * rise * (.25 + .95 * noise(x * .012 + 90, z * .017))


def desert():
    """Dunes in the last light, under a clear evening sky."""
    horizon = 960
    light, x, z, _, _, ground = terrain(lambda x, z: dune(x + 40, z + 12), 15, horizon, 3300, (.90, .36, .12), far=1500)
    glow = np.exp(-((X - 2560) / 1500) ** 2)
    p = gradient(np.clip(Y / horizon, 0, 1), (0, "#0B0D13"), (.45, "#191A22"), (.76, "#43302C"), (.93, "#9C5930"), (1, "#D98C4A"))
    p *= (.40 + .60 * glow)[..., None]
    ripples = np.sin((x * .5 + z * 1.5 + 5 * noise(x * .12, z * .12)) * 3.1) * np.clip(1 - z / 70, 0, 1)
    sand = gradient(np.clip(light * 1.12 * (1 + .035 * ripples) + .03, 0, 1), (0, "#0C0D12"), (.14, "#1A181C"), (.45, "#573A2B"), (1, "#D9934F"))
    sand += (p[int((horizon - 10) * S)][None] * .78 - sand) * (1 - np.exp(-(z / 330) ** 1.3))[..., None]
    over(p, sand, ground)
    return p


def snow():
    """Snow, shaped by the wind, on a clear winter morning. A light one."""
    horizon = 800
    light, x, z, _, _, ground = terrain(lambda x, z: dune(x + 330, z + 61) * .85, 15, horizon, 3300, (-.80, .52, .16), far=1500)
    p = gradient(np.clip(Y / horizon, 0, 1), (0, "#B4C2CF"), (.6, "#D6DDE2"), (1, "#EDEEEC"))
    white = gradient(np.clip(light * 1.08, 0, 1), (0, "#93A4B4"), (.16, "#AEBCC8"), (.55, "#DDE2E5"), (1, "#FCFBF8"))
    white += (p[int((horizon - 10) * S)][None] - white) * (1 - np.exp(-(z / 300) ** 1.3))[..., None]
    over(p, white, ground)
    return p


def summit():
    """A mountain by moonlight."""
    def rough(x, z, octaves):
        """Noise with less detail on slopes, as if water had run down them."""
        total, size, sx, sz = 0, .5, 0, 0
        for n in range(octaves):
            here, slope_x, slope_z = noise(x, z, slopes=True)
            sx, sz = sx + slope_x, sz + slope_z
            total = total + size * here / (1 + sx * sx + sz * sz)
            x, z, size = x * 1.6 + z * 1.2, z * 1.6 - x * 1.2, size * .46
        return total * 1.5

    def rock(x, z):
        far = np.hypot((x - 30) * .62, z - 185)
        peak = 52 * np.exp(-far / 52)
        chain = 20 * np.exp(-((z - 215) / 45) ** 2) * (.3 + 1.2 * noise(x * .013 + 4, z * .01))
        return peak + chain + (rough(x * .0125 + 8, z * .0125 + 5, 8) - .35) * (14 + .62 * peak + .8 * chain) - 9
    horizon = 1500
    light, x, z, height, steep, ground = terrain(rock, 14, horizon, 3500, (-.86, .40, -.24), near=70, far=420, count=1400)
    p = gradient(np.clip(Y / 1900, 0, 1), (0, "#070D15"), (.5, "#10202E"), (1, "#2B4C5F"))
    rng = np.random.default_rng(6)
    spots = [(rng.uniform(0, 3840), 1300 * rng.random(), 1.1 + 1.5 * rng.random() ** 5, int(rng.uniform(40, 190))) for _ in range(330)]
    add(p, "#D5E6F0", layer(lambda d, k: [d.ellipse(((a - r) * k, (b - r) * k, (a + r) * k, (b + r) * k), fill=v) for a, b, r, v in spots]))
    lying = step(.66, .40, steep)
    stone = gradient(np.clip(light * 1.3, 0, 1), (0, "#070D14"), (.4, "#1A2A37"), (1, "#5E7886"))
    white = gradient(np.clip(light * 1.25, 0, 1), (0, "#10202D"), (.3, "#33526A"), (.7, "#8FB0C2"), (1, "#E4F0F4"))
    stone += (white - stone) * lying[..., None]
    mist = np.clip((1 - np.exp(-(z - 60) / 900)) + step(30, 2, height) * .96, 0, 1)
    stone += (color("#1D3646") - stone) * mist[..., None]
    over(p, stone, ground)
    over(p, "#0D1B27", step(1500, 2160, Y) * .8)
    return p


def ridge(seed, base, height, points=1025, rough=.5):
    """A line of hills: heights for every column, by halving the distance again and again."""
    rng, line, gap, size = np.random.default_rng(seed), np.zeros(points), points - 1, 1.0
    line[::gap] = rng.uniform(-.5, .5, 2)
    while gap > 1:
        half = gap // 2
        line[half::gap] = (line[:-1:gap] + line[gap::gap]) / 2 + rng.uniform(-size, size, (points - 1) // gap) / 2
        size *= rough
        gap = half
    return base - height * line


def pine():
    """Hills of fir trees in the morning mist."""
    p = gradient(np.clip(Y / 1300, 0, 1), (0, "#2C4038"), (.5, "#6B8272"), (1, "#B6C1A8"))
    add(p, "#FBEFC4", np.exp(-(np.hypot((X - 2650) / 1.6, Y - 700) / 560) ** 2) * .6)
    hills = ((800, 420, 17, "#8FA391"), (960, 430, 32, "#6A8573"), (1150, 420, 58, "#456353"),
             (1400, 380, 105, "#27443A"), (1700, 330, 190, "#142B25"), (2080, 260, 350, "#081411"))
    for n, (base, height, tall, tint) in enumerate(hills):
        rng, line = np.random.default_rng(60 + n), ridge(41 + n * 3, base, height, rough=.44)
        at = np.linspace(0, 3840, len(line))

        def trees(d, k):
            d.polygon([(0, 2160 * k), *((a * k, b * k) for a, b in zip(at, line)), (3840 * k, 2160 * k)], fill=255)
            for a in np.arange(-tall, 3840 + tall, tall * .13):
                a += rng.uniform(-.5, .5) * tall * .2
                group = noise(np.array(a / tall / 2.6 + 11 * n), np.array(n * 3.7))      # taller and lower stands
                size = tall * (.42 + .75 * group) * rng.uniform(.72, 1.12)
                foot = np.interp(a, at, line) + tall * .10
                lean, wide = rng.uniform(-.012, .012) * size, size * rng.uniform(.15, .20)
                boughs = int(np.clip(size / 7, 7, 34))
                left, right = [], []
                for i in range(boughs):
                    t = (i + .5) / boughs
                    level = foot - size * (1 - t)
                    for part, sign in ((left, -1), (right, 1)):
                        reach = wide * t ** .8 * rng.uniform(.62, 1.15)
                        part += [(a + lean + sign * reach, level + size * .022), (a + lean + sign * reach * .5, level + size * .010)]
                d.polygon([(u * k, v * k) for u, v in [(a + lean, foot - size), *right, *left[::-1]]], fill=255)
        mask = layer(trees)
        depth = Y - np.interp(X[0], at, line)[None].astype(np.float32)
        over(p, tint, mask)
        if n < 5:       # mist lies between this hill and the next one
            over(p, "#B9C5AF", mask * step(-tall * .5, 330 + 30 * n, depth) * (.80 - .11 * n) * (.62 + .6 * noise(X / 800 + n * 9, Y / 210 + n)))
    return p


def velvet():
    """Heavy dark red cloth in long folds."""
    x, y = X / 2160, Y / 2160
    bend = .22 * np.sin(x * 1.9 + y * 1.4) + .10 * np.sin(x * 1.1 - y * 3.2 + 1) + .16 * noise(x * 1.4 + 3, y * 1.1)
    across = (x * .95 + y * .62 + bend) * 3.5
    number = np.floor(across)
    t = across - number
    full = np.sin(number * 2.3) * .5 + .5
    face = np.where(t < .988, (t / .988) ** (1.7 + .7 * full), .5 + .5 * np.cos((t - .988) / .012 * np.pi))
    inner = np.sin(np.pi * t) * (.10 * np.sin(across * 6.2 + 2.4 * y) * full)                    # small waves inside a fold
    light = .035 + (face + inner) * (.40 + .30 * full) * (1.02 - .42 * y) + .10 * np.exp(-((t - .982) / .010) ** 2) * (1 - .5 * y)
    light *= 1 - .30 * ((x / 1.78 - .6) ** 2 * 2)
    return gradient(np.clip(light, 0, 1), (0, "#0C0607"), (.2, "#2A0D10"), (.45, "#5A171B"), (.75, "#9C2E2B"), (1, "#E0836A"))


def orbit():
    """A planet's edge, just before the sun comes over it."""
    p = gradient(np.clip(np.hypot(X - 3000, Y - 700) / 3400, 0, 1), (0, "#171226"), (.5, "#0D0B17"), (1, "#07060C"))
    rng = np.random.default_rng(3)
    spots = [(rng.uniform(0, 3840), rng.uniform(0, 2160), 1.0 + 1.8 * rng.random() ** 6, int(rng.uniform(30, 200))) for _ in range(420)]
    add(p, "#DDD6F5", layer(lambda d, k: [d.ellipse(((a - r) * k, (b - r) * k, (a + r) * k, (b + r) * k), fill=v) for a, b, r, v in spots]))
    cx, cy, radius = 1050, 5150, 3900
    dx, dy = X - cx, Y - cy
    out = np.hypot(dx, dy) - radius
    turn = np.arctan2(dx, -dy)                    # 0 at the top of the planet
    day = np.exp(-((turn - .43) / .30) ** 2)      # the sun is behind this place
    over(p, "#08070D", np.clip(.5 - out * S, 0, 1))
    air = np.where(out > 0, np.exp(-out / 58), 0)
    add(p, "#8D6BE8", air * (.10 + .95 * day))
    add(p, "#B99BFF", np.where(out > 0, np.exp(-out / 210), 0) * day * .34)
    add(p, "#F6E9FF", np.exp(-np.abs(out - 2) / 5.5) * (.10 + 1.15 * day ** 1.4))
    inside = np.maximum(-out, 0)
    clouds = 0
    for n in range(6):
        clouds = clouds + noise(turn * 26 * 1.9 ** n + 9 * n, inside / 95 * 1.9 ** n * (1 + inside / 2600) + 5 * n) * .55 ** n
    clouds = step(.95, 1.7, clouds)
    add(p, "#7C5AD0", (out < 0) * np.exp(-inside / 260) * day * (.20 + .30 * clouds))
    add(p, "#C9A8FF", (out < 0) * np.exp(-inside / 34) * day * .55)
    spot = np.hypot(X - (cx + radius * np.sin(.43)), Y - (cy - radius * np.cos(.43)))
    add(p, "#FFF4EA", np.exp(-(spot / 34) ** 2) + np.exp(-spot / 170) * .42)
    return p


def distance(mask, most):
    """How far each point inside the mask is from its edge, in points of the screen, up to a limit."""
    inside, most = mask > .5, int(most * S)
    down, up = np.zeros((H, W), np.float32), np.zeros((H, W), np.float32)
    for r in range(H):
        down[r] = np.where(inside[r], (down[r - 1] if r else most) + 1, 0)
        up[H - 1 - r] = np.where(inside[H - 1 - r], (up[H - r] if r else most) + 1, 0)
    column = np.minimum(np.minimum(down, up), most) ** 2
    wide, best = np.pad(column, ((0, 0), (most, most)), constant_values=most ** 2), np.full((H, W), most ** 2, np.float32)
    for n in range(-most, most + 1):
        best = np.minimum(best, wide[:, most + n:most + n + W] + n * n)
    return np.sqrt(best) / S


def carved():
    """The falcon of the logo, cut from the same dark stone it lies on, with a polished edge."""
    bird = logo(1240, 400, 1460)
    edge = distance(bird, 40)
    shape = soften(np.minimum(edge, 26) / 40, 2) * 40
    gy, gx = np.gradient(shape)
    size = 1 / np.sqrt(gx * gx + gy * gy + 1)
    light = np.clip((gx * .50 + gy * .66 + .56) * size, 0, 1)      # it falls from the top left
    slope = step(29, 24, edge) * bird
    grain = noise(X / 3.1, Y / 3.1) - .5 + .8 * (noise(X / 9, Y / 9) - .5)
    sheen = np.exp(-(((X / 3840 - .47) + (Y / 2160 - .42) * .5) / .30) ** 2)
    ground = gradient(np.clip(.12 + .14 * sheen + .018 * grain, 0, 1), (0, "#090908"), (.3, "#292725"), (1, "#6A645D"))
    top = gradient(np.clip(.17 + .17 * sheen + .010 * grain, 0, 1), (0, "#0B0A09"), (.3, "#34302C"), (1, "#8A8076"))
    p = ground * (1 - .70 * moved(soften(bird, 44), 44, 52) - .22 * moved(soften(bird, 9), 9, 12))[..., None]
    over(p, top, bird)
    over(p, gradient(light * (.72 + .28 * sheen), (0, "#0D0906"), (.35, "#3E2815"), (.6, "#9A622C"), (.85, "#E3A760"), (1, "#FBE3BA")), slope)
    return p


def blades():
    """Thin curved plates of dark steel. One of them has a warm edge."""
    p = np.zeros((H, W, 3), np.float32) + color("#0B0C0D")
    count = 11
    for n in range(count):
        # Large circles, whose middles walk away to the lower left. The next one lies on the last.
        cx, cy = -500 - 330 * n, 3000 + 250 * n
        radius = 4850 - 40 * n + 6 * n * n
        away = radius - np.hypot(X - cx, Y - cy)       # inside is above 0
        inside = np.clip(away * S + .5, 0, 1)
        p *= (1 - .78 * np.exp(-np.maximum(-away, 0) / 85) * (away < 0))[..., None]
        turn = np.arctan2(cy - Y, X - cx)
        shine = np.exp(-((turn - .62 - .035 * n) / .20) ** 2)
        light = .07 + .36 * np.exp(-np.maximum(away, 0) / 300) * (.22 + .78 * shine)
        over(p, gradient(np.clip(light, 0, 1), (0, "#0A0B0C"), (.25, "#2B2D30"), (.6, "#73767A"), (1, "#D5D7D9")), inside)
        line = np.clip(3.4 - np.abs(away - 3.4), 0, 1) * inside
        add(p, "#FF9A1F" if n == 5 else "#C9CCD0", line * ((.25 + .75 * shine) if n == 5 else (.10 + .55 * shine)))
        if n == 5:
            add(p, "#FF9A1F", inside * np.exp(-np.maximum(away, 0) / 60) * shine * .16)
    return p


def basalt():
    """Six-sided columns of black stone, seen from above."""
    wide, lean = 230, np.radians(11)
    x, y = X * np.cos(lean) - Y * np.sin(lean), X * np.sin(lean) + Y * np.cos(lean)

    def column(x, y):
        """The column at a place: its height, and the way from its middle."""
        q, r = (x * 2 / 3) / (wide / 2 / .866), (y / 3 ** .5 - x / 3) / (wide / 2 / .866)
        a, b, c = np.round(q), np.round(r), np.round(-q - r)
        da, db, dc = np.abs(a - q), np.abs(b - r), np.abs(c + q + r)
        a = np.where((da > db) & (da > dc), -b - c, a)
        b = np.where((db >= da) & (db > dc), -a - c, b)
        unit = wide / 2 / .866
        mx, my = unit * 1.5 * a, unit * 3 ** .5 * (b + a / 2)
        tall = 250 * noise(mx / 900 + 3, my / 900 + 8) + 95 * GRID[b.astype(int) & 255, a.astype(int) & 255]
        return tall, x - mx, y - my
    tall, dx, dy = column(x, y)
    turns = np.radians(np.arange(6) * 60 + 30)
    sides = np.stack([dx * np.cos(a) + dy * np.sin(a) for a in turns])
    edge, which = wide / 2 - sides.max(0), sides.argmax(0)
    sun = np.radians(212) + lean                      # light from the top left
    facing = np.cos(turns - sun)[which]
    shade = np.ones((H, W), np.float32)
    for far in np.linspace(12, 330, 28):
        other = column(x + np.cos(sun) * far, y + np.sin(sun) * far)[0]
        shade = np.minimum(shade, 1 - np.clip((other - tall - far * .62) / 26, 0, 1))
    shade = soften(shade, 3)
    grain = noise(X / 5, Y / 5) * .6 + noise(X / 23, Y / 23) - .8
    light = .10 + .30 * (tall / 345) + .016 * grain + .03 * (dx * np.cos(sun) + dy * np.sin(sun)) / wide
    light = light * (.30 + .70 * shade)
    bevel = step(15, 11, edge)
    light += bevel * (.26 * np.maximum(facing, 0) * (.35 + .65 * shade) - .10 * np.maximum(-facing, 0))
    light *= step(0, 4, edge) * .9 + .1
    light *= 1.12 - .75 * ((X / 3840 - .62) ** 2 + (Y / 2160 - .40) ** 2)
    return gradient(np.clip(light, 0, 1), (0, "#070707"), (.2, "#1D1C1B"), (.5, "#59544F"), (1, "#D8CBBB"))


PICTURES = {"Feathers": feathers, "Desert": desert, "Down": down, "Summit": summit, "Velvet": velvet, "Pine": pine,
            "Orbit": orbit, "Falcon": carved, "Blades": blades, "Basalt": basalt, "Snow": snow}


def draw(name):
    picture = PICTURES[name]()
    # A little noise hides the steps that smooth gradients would show.
    picture += np.random.default_rng(1).normal(0, 1.1, (H, W, 1)).astype(np.float32)
    folder = OUT / f"Valcon{name}"
    (folder / "contents/images").mkdir(parents=True, exist_ok=True)
    image = Image.fromarray(np.clip(picture + .5, 0, 255).astype(np.uint8))
    image.save(folder / f"contents/images/{W}x{H}.jpg", quality=90, subsampling=0)
    if W > 1920:    # most screens need only a quarter of the points, and open this one four times as fast
        image.resize((1920, 1080), Image.Resampling.LANCZOS).save(folder / "contents/images/1920x1080.jpg", quality=92, subsampling=0)
    image.resize((640, 360), Image.Resampling.LANCZOS).save(folder / "contents/screenshot.jpg", quality=88)
    (folder / "metadata.json").write_text(json.dumps({"KPlugin": {
        "Authors": [{"Name": "CAZO NET"}], "License": "GPL-3.0-only", "Id": f"Valcon{name}", "Name": f"Valcon {name}"}}, indent=4) + "\n")


if __name__ == "__main__":
    # Each picture needs about 2 GB while it is drawn.
    with multiprocessing.Pool(min(4, multiprocessing.cpu_count()), maxtasksperchild=1) as pool:
        pool.map(draw, sys.argv[3:] or PICTURES, chunksize=1)
