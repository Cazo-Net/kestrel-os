"""Colors and the wallpaper drawing, shared by the theme and startup generators."""
import math
import pathlib
import random

WIDTH, HEIGHT = 3840, 2160
FALCON = (pathlib.Path(__file__).resolve().parent / "falcon.txt").read_text().strip()   # 2480 x 1736, y axis pointing up
FALCON_PLACE = "translate(1573 140) scale(.287) translate(0 1736) scale(1 -1)"


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, amount):
    """Color a with the given share of color b."""
    return "#" + "".join(f"{round(x + (y - x) * amount):02X}" for x, y in zip(rgb(a), rgb(b)))


def falcon_color(theme):
    """The falcon has the accent color, except where a theme names one for it."""
    return theme["ui"].get("mark", theme["ui"]["accent"])


def smooth(points):
    """SVG curve commands that pass through all the points."""
    d = f"M{points[1][0]:.0f} {points[1][1]:.0f}"
    for a, b, c, e in zip(points, points[1:], points[2:], points[3:]):
        d += (f" C{b[0] + (c[0] - a[0]) / 6:.0f} {b[1] + (c[1] - a[1]) / 6:.0f}"
              f" {c[0] - (e[0] - b[0]) / 6:.0f} {c[1] - (e[1] - b[1]) / 6:.0f}"
              f" {c[0]:.0f} {c[1]:.0f}")
    return d


# One entry per hill, far to near: lowest point, rise at the edges, roughness, wave length
HILLS = ((965, 170, 34, 1.9), (1000, 330, 62, 1.25), (1090, 330, 74, .8), (1290, 210, 96, .55))


def ridge(hill, offset=0.0):
    """Points along a hill top. Hills are low in the middle, so that the sun shows."""
    base, rise, rough, scale = HILLS[hill]
    points = []
    for i in range(-1, 50):
        x = i * WIDTH / 48
        edge = abs(x / WIDTH - .48) * 2
        t = i / 48 * 12 * scale + hill * 2.3 + offset * .9
        wave = math.sin(t) + .5 * math.sin(t * 2.2 + hill + offset * .5) + .22 * math.sin(t * 4.7 + hill * 3)
        points.append((x, base - rise * edge ** 1.5 - rough * (1 - offset * .35) * wave * (.45 + .55 * edge)))
    return points


def scene(w):
    """The wallpaper drawing in the given colors, without the surrounding svg element."""
    sky, sun = w["sky"], w["sun"]
    clouds = random.Random(7)
    streaks = ""
    for _ in range(26):
        side = clouds.choice((-1, 1))
        x, y = WIDTH / 2 + side * clouds.uniform(520, 1850), clouds.uniform(590, 800)
        length = clouds.uniform(180, 620) * (.5 + (y - 560) / 400)
        thick = clouds.uniform(5, 15)
        streaks += (f'<path d="M{x - length:.0f} {y:.0f} q{length * .5:.0f} {-thick * 1.6:.0f} {length:.0f} {-thick:.0f}'
                    f' t{length:.0f} {thick:.0f} q{-length * .6:.0f} {thick * 1.5:.0f} {-length:.0f} {thick * .7:.0f}'
                    f' t{-length:.0f} {-thick * .7:.0f} Z" opacity="{clouds.uniform(.12, .42):.2f}"/>')
    hills = ""
    for n, color in enumerate(w["hills"]):
        top = ridge(n)
        hills += (f'<clipPath id="h{n}"><path d="{smooth(top)} V{HEIGHT} H0 Z"/></clipPath>\n'
                  f'<g clip-path="url(#h{n})"><rect width="{WIDTH}" height="{HEIGHT}" fill="{color}"/>\n')
        if n:  # contour lines, bunched at the ridge and fading further down
            count = (0, 12, 22, 34)[n]
            for i in range(1, count):
                depth = i / count
                line = [(x, y + 16 + (depth ** 1.25) * (0, 300, 480, 900)[n] * (.55 + .45 * math.sin(x / 900 + n * 2 + depth)))
                        for x, y in ridge(n, depth * 2.2)]
                hills += (f'<path d="{smooth(line)}" fill="none" stroke="{w["lines"]}" '
                          f'stroke-width="{2.6 - n * .3:.1f}" opacity="{(.62, .5, .44, .34)[n] * (1 - depth) ** 1.3 + .03:.2f}"/>\n')
        hills += "</g>\n"
    day = f'<g fill="{sun[0]}">{streaks}</g>\n<circle cx="1864" cy="928" r="290" fill="url(#d)"/>\n'
    bird = f'<g transform="{FALCON_PLACE}"><path fill="{w["falcon"]}" d="{FALCON}"/></g>\n'
    return f'''<defs>
<linearGradient id="s" x1="0" y1="0" x2="0" y2="960" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{sky[0]}"/><stop offset=".5" stop-color="{sky[1]}"/><stop offset="1" stop-color="{sky[2]}"/></linearGradient>
<linearGradient id="d" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{sun[0]}"/><stop offset=".62" stop-color="{sun[1]}"/></linearGradient>
<radialGradient id="g" cx="1864" cy="820" r="1300" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{sky[2]}" stop-opacity=".75"/><stop offset="1" stop-color="{sky[2]}" stop-opacity="0"/></radialGradient>
</defs>
<rect width="{WIDTH}" height="{HEIGHT}" fill="url(#s)"/>
<rect width="{WIDTH}" height="{HEIGHT}" fill="url(#g)"/>
{day}{hills}{bird}'''


def svg(body, width=WIDTH, height=HEIGHT):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
            f'width="{width}" height="{height}">\n{body}</svg>\n')
