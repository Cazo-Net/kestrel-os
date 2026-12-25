#!/usr/bin/python3
"""Draw Valcon's extra wallpapers. All of them are computed here, from no outside images.

usage: generate.py OUTPUT_DIR [WIDTH]
Writes OUTPUT_DIR/usr/share/wallpapers/Valcon<Name>/. The seeds are fixed, so every build
draws the same pictures.
"""
import io
import json
import pathlib
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

OUT = pathlib.Path(sys.argv[1]) / "usr/share/wallpapers"
W = int(sys.argv[2]) if len(sys.argv) > 2 else 3840
H = W * 9 // 16
S = W / 3840   # drawings use the coordinates of a 3840x2160 screen
FALCON = (pathlib.Path(__file__).parent.parent / "themes/falcon.txt").read_text().strip()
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


def noise(seed, size, octaves=5, stretch=1.0):
    """Smooth noise from 0 to 1. Size is the width of the largest shapes."""
    rng, total, weight = np.random.default_rng(seed), np.zeros((H, W), np.float32), 0
    for n in range(octaves):
        cell = size / 2 ** n
        shape = (int(2160 / cell * stretch) + 4, int(3840 / cell) + 4)
        grid = Image.fromarray(rng.random(shape, np.float32), "F")
        # Scale up by whole cells, then cut out the screen.
        big = grid.transform((W, H), Image.Transform.AFFINE,
                             (1 / (cell * S), 0, 1.5, 0, stretch / (cell * S), 1.5), Image.Resampling.BICUBIC)
        total += np.asarray(big) * .5 ** n
        weight += .5 ** n
    return total / weight


def layer(draw_it, blur=0, scale=2):
    """A mask from 0 to 1, drawn with Pillow at a higher size for smooth edges."""
    image = Image.new("L", (W * scale, H * scale))
    k = S * scale
    draw_it(ImageDraw.Draw(image), k)
    image = image.resize((W, H), Image.Resampling.BOX)
    return soften(np.asarray(image, np.float32) / 255, blur) if blur else np.asarray(image, np.float32) / 255


def soften(mask, radius):
    """A wide blur. It is done on a small copy, which looks the same."""
    small = max(1, int(radius * S / 6))
    image = Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8)).resize((W // small, H // small), Image.Resampling.BOX)
    image = image.filter(ImageFilter.GaussianBlur(radius * S / small))
    return np.asarray(image.resize((W, H), Image.Resampling.BICUBIC), np.float32) / 255


def falcon(x, y, width):
    """The logo's falcon as a mask."""
    k = width / 2480
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 3840 2160" width="{W}" height="{H}">'
           f'<g transform="translate({x} {y}) scale({k}) translate(0 1736) scale(1 -1)"><path fill="#fff" d="{FALCON}"/></g></svg>')
    png = subprocess.run(["rsvg-convert"], input=svg.encode(), stdout=subprocess.PIPE, check=True).stdout
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA").getchannel("A"), np.float32) / 255


def stars(picture, seed, count, bottom, tint="#FFFFFF"):
    rng = np.random.default_rng(seed)
    spots = [(rng.uniform(0, 3840), bottom * rng.random() ** 1.3, 1 + 2.6 * rng.random() ** 6, rng.uniform(70, 255)) for _ in range(count)]

    def draw(d, k):
        for x, y, r, light in spots:
            d.ellipse(((x - r) * k, (y - r) * k, (x + r) * k, (y + r) * k), fill=int(light))
    mask = layer(draw)
    add(picture, tint, mask + .7 * soften(mask, 7))


def ridge(seed, base, height, rough=.55, points=1025):
    """A mountain line: heights for every column, by halving the distance again and again."""
    rng, line, step = np.random.default_rng(seed), np.zeros(points), points - 1
    line[::step] = rng.uniform(-.5, .5, 2)
    size = 1.0
    while step > 1:
        half = step // 2
        line[half::step] = (line[:-1:step] + line[step::step]) / 2 + rng.uniform(-size, size, (points - 1) // step) / 2
        size *= rough
        step = half
    return base - height * np.interp(X[0], np.linspace(0, 3840, points), line).astype(np.float32)


def below(line):
    return np.clip((Y - line[None, :]) * S + .5, 0, 1)


def mountain(p, seed, base, height, rock, snow, cap):
    """A range with a lit and a shaded side to every peak. Colors are (shade, light)."""
    line = ridge(seed, base, height, .5)
    near = np.convolve(np.pad(line, W // 96, "edge"), np.ones(W // 96 * 2 + 1) / (W // 96 * 2 + 1), "valid")
    slope = np.gradient(near) * S
    depth, rough = Y - line[None, :], noise(seed + 1, 210, 5) - .5
    # The edge between light and shade runs down from each peak at an angle.
    facing = np.interp((X - depth * .5 + rough * 330).ravel(), X[0], slope).reshape(H, W).astype(np.float32)
    light = (1 / (1 + np.exp(np.clip(facing * 16, -30, 30))))[..., None]
    mask = below(line)
    over(p, color(rock[0]) + (color(rock[1]) - color(rock[0])) * light, mask)
    lying = np.clip((cap * (.55 + .45 * np.sin(X / 210 + seed)) + rough * height * 1.5 - depth) / 14, 0, 1)
    over(p, color(snow[0]) + (color(snow[1]) - color(snow[0])) * light, mask * lying)
    # Mist in the valleys.
    over(p, "#2A7078", mask * np.clip(depth / height - .35, 0, 1) * .4)


def radar():
    """A radar screen with the beam passing over a few contacts."""
    cx, cy = 2650, 1180
    dx, dy = X - cx, Y - cy
    r, angle = np.hypot(dx, dy), np.arctan2(dy, dx)
    p = gradient(np.clip(r / 2700, 0, 1), (0, "#1B1710"), (.45, "#10131A"), (1, "#07090D"))
    grid = np.minimum(np.abs((X + 60) % 120 - 60), np.abs((Y - cy + 60) % 120 - 60))
    add(p, "#8E9BAD", np.clip(1.6 - grid, 0, 1) * .055)
    behind = ((-.62 - angle) % (2 * np.pi)) / (2 * np.pi)   # how long ago the beam was here
    inside = np.clip((1500 - r) * S, 0, 1)
    add(p, "#F7931E", inside * np.exp(-behind * 7) * .62)
    add(p, "#FFD08A", inside * np.exp(-(behind * r / 2.2) ** 2 * 2) * .9)
    for n in range(1, 6):
        ring = np.abs(r - n * 300)
        add(p, "#F7931E", np.clip(2.6 - ring, 0, 1) * (.75 if n == 5 else .34) + np.exp(-(ring / 16) ** 2) * .09)
    marks = np.abs((angle * 180 / np.pi + 2.5) % 5 - 2.5) * np.pi / 180 * r
    add(p, "#F7931E", np.clip(2.4 - marks, 0, 1) * (np.abs(r - 1476) < 24) * .8)
    axes = np.minimum(np.abs(dx), np.abs(dy))
    add(p, "#F7931E", np.clip(1.8 - axes, 0, 1) * inside * .3)
    for a, d, light in ((-.75, 760, 1), (-1.15, 1190, .8), (-1.62, 480, .6), (-2.3, 1010, .42), (-.68, 1330, .95), (2.4, 830, .22), (.9, 1090, .16)):
        spot = np.hypot(dx - d * np.cos(a), dy - d * np.sin(a))
        add(p, "#FFC46B", light * (np.clip(13 - spot, 0, 1) + .55 * np.exp(-(spot / 46) ** 2)))
        add(p, "#FFC46B", light * .5 * np.clip(2.5 - np.abs(spot - 34), 0, 1))
    return p


def aurora():
    """Northern lights above snowy mountains and their reflection in a lake."""
    shore = 1560
    p = gradient(np.clip(Y / shore, 0, 1), (0, "#050B1C"), (.55, "#0B2338"), (1, "#1C5160"))
    stars(p, 5, 900, 1300)
    folds, rays = noise(21, 1500, 3), noise(22, 46, 3, .02)
    for base, reach, tint, seed, light in ((1010, 760, "#3CF0A6", 0, 1.05), (800, 620, "#2FC9D8", 2.1, .7), (610, 560, "#8E6BFF", 4.4, .62)):
        line = base + 210 * np.sin(X / 640 + seed) + 95 * np.sin(X / 233 + seed * 2.6) + (folds - .5) * 620
        up = (line - Y) / reach
        curtain = np.where(up > 0, np.exp(-up * 3.1), np.exp(up * 30)) * (.28 + 1.25 * np.clip(rays * 1.7 - .42, 0, 1))
        add(p, tint, curtain * light * (.5 + .5 * np.sin(X / 900 + seed * 1.7) ** 2))
    mountain(p, 33, 1230, 900, ("#0E2A3C", "#1F4D62"), ("#2F6479", "#A9DDE2"), 300)
    mountain(p, 58, 1440, 560, ("#071722", "#12313F"), ("#1B4456", "#6FB3BF"), 110)
    over(p, "#050E16", below(ridge(45, 1545, 90, .62)))
    first = int(shore * S)
    rows = np.arange(H - first)
    source = np.clip(first - 1 - (rows * 1.35).astype(int), 0, H - 1)
    shift = (np.sin(rows / S / 9 + 6 * np.sin(rows / S / 61)) * (1 + rows / S / 34) * S).astype(int)
    for row, src, move in zip(rows, source, shift):
        p[first + row] = np.roll(p[src], move, 0)
    depth = np.clip((Y - shore) / 600, 0, 1)
    over(p, "#04101A", (Y >= shore) * (.25 + .45 * depth))
    add(p, "#BFF5E4", np.exp(-((Y - shore) / 5) ** 2) * .22)
    return p


def dunes():
    """Sand dunes in the early morning. The light one."""
    p = gradient(np.clip(Y / 1300, 0, 1), (0, "#8FB7CF"), (.5, "#E9D9C6"), (1, "#FFDFAE"))
    sun = np.hypot(X - 2820, Y - 760)
    add(p, "#FFFFFF", np.exp(-(sun / 620) ** 2) * .75)
    over(p, "#FFF9E8", np.clip((150 - sun) * S, 0, 1))
    grain = noise(3, 26, 3, 3)
    layers = (("#F3CFA2", "#D9A97F", 1050, 90, 900, .3), ("#EFBF87", "#C78B62", 1190, 130, 760, 1.9), ("#E8AC6C", "#A9694A", 1370, 190, 1010, 3.6),
              ("#DD9654", "#824A38", 1620, 260, 1290, 5.4), ("#C97F43", "#5B3230", 1960, 230, 1500, 1.1))
    for n, (light, shade, base, height, length, seed) in enumerate(layers):
        x = X[0]
        line = base - height * (np.sin(x / length * 2 + seed) * .6 + np.sin(x / length * 4.3 + seed * 2.2) * .28)
        # The crest winds down the slope: light on the sun's side, shade on the other.
        depth = (Y - line[None, :]) / (height * 2.6)
        crest = np.sin(X / length * 2 + seed + .8 + depth * 1.5 + .35 * np.sin(depth * 5 + seed))
        lit = 1 / (1 + np.exp(-crest * (26 - n * 2)))
        ripples = np.sin((Y - line[None, :]) / (6 + n * 2.6) + 2.2 * np.sin(X / (170 + 40 * n) + depth * 3) + grain * 7)
        sand = color(shade) + (color(light) - color(shade)) * lit[..., None]
        sand += (ripples * (2.2 + n * 1.5) * (.35 + .65 * lit) + (grain - .5) * 9)[..., None]
        sand *= (1.03 - .22 * np.clip(depth, 0, 1))[..., None]
        over(p, sand, below(line))
        over(p, "#FFE6BC", np.exp(-np.maximum(depth, 0) * 9) * below(line) * (.42 - .07 * n))
    return p


def city():
    """A city at night in the rain colors of neon signs, mirrored in the water."""
    shore = 1610
    p = gradient(np.clip(Y / shore, 0, 1), (0, "#0A0820"), (.5, "#2A1650"), (.82, "#81306F"), (1, "#F0647E"))
    stars(p, 9, 420, 900)
    moon = np.hypot(X - 1130, Y - 880)
    add(p, "#FF9BB0", np.exp(-(moon / 640) ** 2) * .5)
    disc = np.clip((330 - moon) * S, 0, 1)
    bands = np.clip(((Y - 900) % 62 - np.clip((Y - 900) / 9, 0, 40)) * S, 0, 1) if S else 0
    over(p, gradient(np.clip((Y - 550) / 660, 0, 1), (0, "#FFE3A8"), (1, "#FF5F8F")), disc * np.where(Y > 900, bands, 1))
    rng = np.random.default_rng(12)
    lamps = Image.new("RGB", (W, H))
    ink = ImageDraw.Draw(lamps)
    for dark, tall, wide, share in (("#4A2468", 520, 110, 0), ("#2A1747", 760, 150, .3), ("#110B26", 900, 210, .42)):
        boxes, x = [], -60.0
        while x < 3840:
            w = rng.uniform(.6, 1.35) * wide
            middle = 1 - .55 * np.exp(-((x - 1130) / 520) ** 2)   # leave the moon in sight
            boxes.append((x, shore - tall * rng.uniform(.35, 1) * middle, w, rng.random()))
            x += w * rng.uniform(.86, 1.12)

        def draw(d, k, boxes=boxes):
            for x, top, w, kind in boxes:
                d.rectangle((x * k, top * k, (x + w) * k, shore * k), fill=255)
                if kind > .72:
                    d.rectangle(((x + w * .47) * k, (top - 130 * kind) * k, (x + w * .5) * k, top * k), fill=255)
                elif kind > .45:
                    d.rectangle(((x + w * .2) * k, (top - 46) * k, (x + w * .8) * k, top * k), fill=255)
                elif kind < .15:
                    d.polygon([(x * k, top * k), ((x + w) * k, top * k), ((x + w) * k, (top - w * .45) * k)], fill=255)
        mask = layer(draw)
        over(p, dark, mask)
        ink.bitmap((0, 0), Image.fromarray((mask * 255).astype(np.uint8)), (0, 0, 0))   # nearer houses hide lights
        for x, top, w, kind in boxes if share else ():
            tint = [(255, 208, 128), (255, 150, 190), (120, 220, 255)][int(kind * 31) % 3]
            for wy in np.arange(top + 26, shore - 24, 30):
                for wx in np.arange(x + 14, x + w - 20, 24):
                    if rng.random() < share * .62:
                        light = rng.uniform(.3, 1)
                        ink.rectangle((wx * S, wy * S, (wx + 11) * S, (wy + 14) * S), fill=tuple(int(c * light) for c in tint))
    glow = np.asarray(lamps, np.float32)
    p += glow * .95
    for i in range(3):
        p[..., i] += soften(glow[..., i] / 255, 26) * 150
    first = int(shore * S)
    rows = np.arange(H - first)
    streaks = np.asarray(Image.fromarray(np.clip(p, 0, 255).astype(np.uint8)).resize((W, max(2, H // 60)), Image.Resampling.BOX)
                         .resize((W, H), Image.Resampling.BICUBIC), np.float32)
    source = np.clip(first - 1 - (rows * 1.5).astype(int), 0, H - 1)
    shift = (np.sin(rows / S / 7 + 4 * np.sin(rows / S / 43)) * (2 + rows / S / 26) * S).astype(int)
    for row, src, move in zip(rows, source, shift):
        p[first + row] = np.roll(p[src] * .45 + streaks[src] * .4, move, 0)
    over(p, "#0A0820", (Y >= shore) * np.clip((Y - shore) / 900, 0, 1) * .8)
    add(p, "#FF8FB0", np.exp(-((Y - shore) / 4) ** 2) * .5)
    return p


def contours():
    """The lines of a hiking map, with one route marked."""
    height = noise(64, 1150, 4)
    low, high = np.percentile(height, (1, 99))
    height = (height - low) / (high - low)
    p = gradient(height, (0, "#0A1712"), (.5, "#10271D"), (1, "#1C4230"))
    gy, gx = np.gradient(height)
    p += ((gx - gy) * 2600 * S * 3)[..., None].clip(-14, 14)
    steepness = np.hypot(gx, gy) + 1e-6
    for step, width, tint, light in ((1 / 34, 1.5, "#7CCB8A", .42), (5 / 34, 2.8, "#A9E8B4", .8)):
        away = np.abs((height / step + .5) % 1 - .5) * step / steepness
        add(p, tint, np.clip(width * S - away + .5, 0, 1) * light)
    t = np.linspace(0, 1, 900)
    rx = 520 + 2850 * t + 130 * np.sin(t * 13)
    ry = 1640 - 1080 * t + 230 * np.sin(t * 7.2) + 60 * np.sin(t * 23)

    def route(d, k):
        for i in range(0, 900, 18):
            d.line([(rx[j] * k, ry[j] * k) for j in range(i, min(i + 11, 900))], fill=255, width=int(9 * k), joint="curve")

    def ends(d, k):
        for x, y in ((rx[0], ry[0]), (rx[-1], ry[-1])):
            d.ellipse(((x - 40) * k, (y - 40) * k, (x + 40) * k, (y + 40) * k), outline=255, width=int(8 * k))
            d.ellipse(((x - 15) * k, (y - 15) * k, (x + 15) * k, (y + 15) * k), fill=255)
    way = np.maximum(layer(route), layer(ends))
    over(p, "#0A1712", soften(way, 14) * .9)
    over(p, "#FFC14D", way)
    add(p, "#FFC14D", soften(way, 34) * .8)
    return p * (1 - .35 * np.clip(np.hypot((X - 1920) / 2300, (Y - 1080) / 1500) - .35, 0, 1))[..., None]


def eclipse():
    """The sun's corona around the moon, over a red planet."""
    cx, cy = 1920, 900
    dx, dy = X - cx, Y - cy
    r, angle = np.hypot(dx, dy), np.arctan2(dy, dx)
    p = gradient(np.clip(r / 2300, 0, 1), (0, "#4A1012"), (.4, "#1C080C"), (1, "#070407"))
    stars(p, 14, 700, 2100, "#FFD9C9")
    rng = np.random.default_rng(8)
    rays = sum(rng.uniform(.4, 1) / n ** .7 * np.sin(n * angle + rng.uniform(0, 7) + .5 * np.sin(r / 260 + n)) for n in (3, 5, 8, 13, 21, 34, 55, 89))
    rays = np.clip(.55 + rays * .2, .08, 1.6)
    out = np.maximum(r - 430, 0)
    add(p, "#FF5A3C", np.exp(-out / (330 * rays)) * .95)
    add(p, "#FFB27A", np.exp(-out / (120 * rays)) * .9)
    add(p, "#FFF3E0", np.exp(-out / 26) * 1.1)
    over(p, "#060305", np.clip((430 - r) * S, 0, 1))
    spark = np.hypot(dx - 430 * np.cos(-.75), dy - 430 * np.sin(-.75))
    add(p, "#FFFFFF", np.exp(-(spark / 34) ** 2) * 2 + np.exp(-spark / 95) * .9)
    planet = np.hypot(X - 1920, (Y - 6150))
    inside = np.clip((4300 - planet) * S, 0, 1)
    over(p, "#0C0507", inside)
    rim = np.maximum(4300 - planet, 0)
    middle = np.exp(-((X - 1920) / 1250) ** 2)
    add(p, "#FF6A4A", inside * np.exp(-rim / 60) * middle * .95 + inside * np.exp(-rim / 9) * middle)
    add(p, "#FF5A3C", (1 - inside) * np.exp(-np.maximum(planet - 4300, 0) / 48) * middle * .6)
    add(p, "#E2483A", inside * np.exp(-rim / 330) * middle * np.clip(noise(5, 700, 6, 3.4) * 1.6 - .5, 0, 1) * .55)
    return p


def network():
    """The earth as a net of points, with connections between cities."""
    cx, cy, radius = 2560, 1240, 1130
    r = np.hypot(X - cx, Y - cy)
    p = gradient(np.clip(np.hypot(X - cx, Y - cy) / 3000, 0, 1), (0, "#0F2D52"), (.5, "#081830"), (1, "#040A16"))
    add(p, "#4C9BFF", np.where(r > radius, np.exp(-(r - radius) / 120) * .55, np.exp(-(radius - r) / 90) * .42))
    over(p, "#071428", np.clip((radius - r) * S, 0, 1) * .55)
    rng = np.random.default_rng(8)
    count = 6500
    i = np.arange(count) + .5
    tilt, turn = np.arccos(1 - 2 * i / count), np.pi * (1 + 5 ** .5) * i
    ball = np.stack([np.sin(tilt) * np.cos(turn), np.cos(tilt), np.sin(tilt) * np.sin(turn)], 1)
    land = sum(rng.uniform(.5, 1) * np.cos(ball @ v + a) for v, a in zip(rng.normal(size=(30, 3)) * 3.4, rng.uniform(0, 6, 30)))
    land = land / land.std() - .05
    lean = np.radians(20)
    spin = np.array([[np.cos(lean), -np.sin(lean), 0], [np.sin(lean), np.cos(lean), 0], [0, 0, 1]])
    ball = ball @ spin.T

    def place(v):
        return cx + v[..., 0] * radius, cy - v[..., 1] * radius

    def dots(d, k):
        for v, ground in zip(ball, land):
            if v[2] > 0:
                x, y = place(v)
                size = (6.2 if ground > .5 else 2.4) * (.45 + .55 * v[2])
                d.ellipse(((x - size) * k, (y - size) * k, (x + size) * k, (y + size) * k), fill=int((255 if ground > .5 else 100) * (.25 + .75 * v[2])))
    points = layer(dots)
    add(p, "#7CC4FF", points)
    cities = ball[(ball[:, 2] > .2) & (land > .5) & (cy - ball[:, 1] * radius < 2080)]
    cities = cities[rng.choice(len(cities), 34, False)]
    apart = np.linalg.norm(cities[:, None] - cities[None], axis=2)
    pairs = {(min(i, j), max(i, j)) for i in range(len(cities)) for j in np.argsort(np.abs(apart[i] - rng.uniform(.35, 1.1)))[:1] if i != j}

    def arcs(d, k):
        for a, b in (cities[list(pair)] for pair in sorted(pairs)):
            t = np.linspace(0, 1, 70)[:, None]
            way = a * (1 - t) + b * t
            way /= np.linalg.norm(way, axis=1)[:, None]
            way *= 1 + .3 * np.linalg.norm(a - b) * np.sin(np.pi * t)
            xs, ys = place(way)
            d.line([(x * k, y * k) for x, y in zip(xs, ys)], fill=210, width=int(4 * k), joint="curve")

    def lights(d, k):
        for v in cities:
            x, y = place(v)
            d.ellipse(((x - 12) * k, (y - 12) * k, (x + 12) * k, (y + 12) * k), fill=255)
    lines, spots = layer(arcs), layer(lights)
    add(p, "#4BE0FF", lines * .8 + soften(lines, 16) * .8)
    add(p, "#FFFFFF", spots)
    add(p, "#4BE0FF", soften(spots, 30) * 2.6)
    stars(p, 4, 380, 2160, "#9CC8FF")
    return p


def paper():
    """The falcon over layers of cut paper."""
    p = gradient(np.clip((X * .25 + Y) / 2900, 0, 1), (0, "#F6EEE2"), (1, "#F1DCC0"))
    sheets = (("#F3D3A6", 700, 150, 0), ("#EDB574", 930, 170, 1.4), ("#E08F4B", 1150, 160, 2.9), ("#B9603A", 1380, 150, 4.1), ("#5C3A40", 1610, 140, 5.6), ("#232A3B", 1830, 120, 7.2))
    fiber = noise(2, 9, 2) - .5
    sun = np.hypot(X - 2700, Y - 640)
    over(p, "#7A4A28", soften((np.hypot(X - 2714, Y - 666) < 330).astype(np.float32), 26) * .35)
    over(p, "#F7931E", np.clip((330 - sun) * S, 0, 1))
    for n, (tint, base, height, seed) in enumerate(sheets):
        x = X[0]
        line = base + height * (np.sin(x / 610 + seed) * .7 + np.sin(x / 287 + seed * 1.9) * .3) + 170 * ((x - 1700) / 1920) ** 2 * (-1) ** n
        mask = below(line)
        over(p, "#3A1E14", soften(below(line - 16), 30) * .42)
        over(p, tint, mask)
        add(p, "#FFFFFF", mask * np.exp(-np.maximum(Y - line[None, :], 0) / 3.2) * .28)
    bird = falcon(640, 170, 1180)
    over(p, "#3A1E14", soften(np.roll(bird, (int(34 * S), int(20 * S)), (0, 1)), 26) * .45)
    over(p, "#232A3B", bird)
    return p + (fiber * 9)[..., None]


def silk():
    """Ribbons of light, folding over each other."""
    p = gradient(np.clip((X + Y * .6) / 5100, 0, 1), (0, "#0B0718"), (.5, "#1A0D33"), (1, "#0A0A1E"))
    ribbons = (("#5B3BFF", "#B14BFF", 720, 330, 0, 62), ("#C13BD9", "#FF5F9E", 1080, 390, 1.7, 74), ("#FF6B7A", "#FFB25C", 1450, 310, 3.3, 58))
    for left, right, base, sweep, seed, count in ribbons:
        tint = gradient(np.clip(X / 3840, 0, 1), (0, left), (1, right))
        total = np.zeros((H, W), np.float32)
        x = X[0]
        for i in range(count):
            t = i / (count - 1)
            twist = np.sin(x / 760 + seed)
            line = (base + sweep * np.sin(x / 830 + seed * 1.3 + t * .9) * .8 + 120 * np.sin(x / 390 + seed * 2 + t * 2.2)
                    + (t - .5) * 520 * twist)
            slope = np.sqrt(1 + (np.gradient(line) / S * S) ** 2)
            width = 1.7 * slope
            light = (.25 + .75 * (1 - np.abs(twist)) ** 1.5) * (.35 + .65 * np.sin(np.pi * t) ** .6)
            for col0 in range(0, W, 480):   # only the rows near the line, in blocks
                part = slice(col0, min(col0 + 480, W))
                top, end = max(0, int((line[part].min() - 60) * S)), min(H, int((line[part].max() + 60) * S) + 1)
                if top < end:
                    away = np.abs(Y[top:end, part] - line[None, part])
                    total[top:end, part] += (np.clip(width[part] - away + .5, 0, 1) * .75 + np.exp(-(away / 17) ** 2) * .13) * light[part]
        p += tint * (1 - np.exp(-total * .95))[..., None] * (1 - np.clip(p, 0, 255) / 320)
        p += tint * (soften(1 - np.exp(-total * .5), 90) * .3)[..., None]
    return p


def feathers():
    """A falcon's wing from close up, in warm black. The light comes from the left."""
    rng = np.random.default_rng(4)
    x0, y0 = 3840 * 1.02, 2160 * -.28     # where all feathers come from, outside the picture
    light = np.full((H, W), .05, np.float32)
    for row, (length, width) in enumerate(((3950, 260), (3300, 225), (2650, 195), (2000, 165), (1400, 135))):
        for i in range(13):     # the long ones lie below
            angle = np.radians(96 + i * 7.6 + row % 2 * 3.8)
            long = length * (1 + .03 * rng.normal())
            dx, dy = np.cos(angle), np.sin(angle)
            along = ((X - x0) * dx + (Y - y0) * dy) / long     # 0 at its root, 1 at its tip
            aside = (Y - y0) * dx - (X - x0) * dy + 60 * np.sin(along * 2.2)
            tip = np.sqrt(np.clip(1 - np.clip((along - .72) / .28, 0, 1) ** 2.2, 0, 1))
            half = width * np.clip(np.minimum(1, along * 3.2 + .2) * tip, 0, 1) + 1e-3
            across = aside / half                               # -1 at the lit edge, 1 at the other
            inside = np.clip((1 - np.abs(across)) * half * S / 2.2, 0, 1) * ((along > 0) & (along < 1))
            light *= 1 - .72 * moved(soften(inside, 64), -18, 26) * (1 - inside)     # its shadow
            barbs = np.sin(along * long * .30 + np.abs(aside) * .34) * .5 + .5
            shine = (.14 + .27 * np.clip(.55 - across * .62, 0, 1) ** 1.5 + .03 * barbs * np.clip(1 - np.abs(across), 0, 1)
                     + .20 * np.exp(-((across - .03) * half / 4) ** 2) * np.clip(1.1 - along, 0, 1)
                     + .20 * np.exp(-((1 + across) * half / 5) ** 2))
            shine *= (.62 + .10 * row) * (1 - .25 * np.clip(along - .6, 0, 1))
            light += (shine - light) * inside
    light *= 1.15 * (1 - .45 * ((X / 3840 - .55) ** 2 * 1.6 + (Y / 2160 - .45) ** 2 * 1.2))
    return gradient(np.clip(light, 0, 1), (0, "#0B0A09"), (.2, "#1E1C1A"), (.5, "#57504A"), (1, "#CDBFAE"))


def moved(mask, dx, dy):
    """The mask at another place. Its edges are stretched into what gets free."""
    row = np.clip(np.arange(H) - round(dy * S), 0, H - 1)
    column = np.clip(np.arange(W) - round(dx * S), 0, W - 1)
    return mask[row][:, column]


PICTURES = {"Feathers": feathers, "Radar": radar, "Aurora": aurora, "Dunes": dunes, "Neon": city, "Trail": contours,
            "Eclipse": eclipse, "Network": network, "Paper": paper, "Silk": silk}


def main():
    only = sys.argv[3:] or PICTURES
    for name in only:
        picture = PICTURES[name]()
        # A little noise hides the steps that smooth gradients would show.
        picture += np.random.default_rng(1).normal(0, 1.1, (H, W, 1)).astype(np.float32)
        folder = OUT / f"Valcon{name}"
        (folder / "contents/images").mkdir(parents=True, exist_ok=True)
        image = Image.fromarray(np.clip(picture + .5, 0, 255).astype(np.uint8))
        image.save(folder / f"contents/images/{W}x{H}.jpg", quality=90, subsampling=0)
        image.resize((640, 360), Image.Resampling.LANCZOS).save(folder / "contents/screenshot.jpg", quality=88)
        (folder / "metadata.json").write_text(json.dumps({"KPlugin": {
            "Authors": [{"Name": "CAZO NET"}], "License": "GPL-3.0-only", "Id": f"Valcon{name}", "Name": f"Valcon {name}"}}, indent=4) + "\n")


main()
