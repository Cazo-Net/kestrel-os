#!/usr/bin/env python3
"""Turn each palette in this folder into a complete Plasma theme.

usage: generate.py OUTPUT_DIR

For every NAME.toml this writes a color scheme, a Konsole profile, a wallpaper (SVG) and
a global theme that ties them together. To add a theme, add a .toml file.
"""
import json
import math
import pathlib
import random
import sys
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1]) / "usr/share"
WIDTH, HEIGHT = 3840, 2160
FALCON = (HERE / "falcon.txt").read_text().strip()   # 2480 x 1736, y axis pointing up


def rgb(color):
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def kde(color):
    return ",".join(map(str, rgb(color)))


def mix(a, b, amount):
    """Color a with the given share of color b."""
    return "#" + "".join(f"{round(x + (y - x) * amount):02X}" for x, y in zip(rgb(a), rgb(b)))


def write(path, text):
    path = OUT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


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
    """The wallpaper drawing, without the surrounding svg element."""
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
    return f'''<defs>
<linearGradient id="s" x1="0" y1="0" x2="0" y2="960" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{sky[0]}"/><stop offset=".5" stop-color="{sky[1]}"/><stop offset="1" stop-color="{sky[2]}"/></linearGradient>
<linearGradient id="d" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{sun[0]}"/><stop offset=".62" stop-color="{sun[1]}"/></linearGradient>
<radialGradient id="g" cx="1864" cy="820" r="1300" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{sky[2]}" stop-opacity=".75"/><stop offset="1" stop-color="{sky[2]}" stop-opacity="0"/></radialGradient>
</defs>
<rect width="{WIDTH}" height="{HEIGHT}" fill="url(#s)"/>
<rect width="{WIDTH}" height="{HEIGHT}" fill="url(#g)"/>
<g fill="{sun[0]}">{streaks}</g>
<circle cx="1864" cy="928" r="290" fill="url(#d)"/>
{hills}<g transform="translate(1573 140) scale(.287) translate(0 1736) scale(1 -1)"><path fill="{w["falcon"]}" d="{FALCON}"/></g>
'''


def svg(body, width=WIDTH, height=HEIGHT):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
            f'width="{width}" height="{height}">\n{body}</svg>\n')


def preview(t):
    """The wallpaper with a simple drawing of the bar, dock and a window."""
    u = t["ui"]
    lines = "".join(f'<rect x="820" y="{800 + i * 110}" width="{w}" height="44" rx="22" fill="{c}"/>'
                    for i, (w, c) in enumerate(((760, u["accent"]), (1240, u["muted"]), (1000, u["muted"]))))
    icons = "".join(f'<rect x="{1500 + i * 180}" y="1900" width="120" height="120" rx="28" fill="{c}"/>'
                    for i, c in enumerate((u["accent"], *list(t["ansi"].values())[1:5])))
    return svg(scene(t["wallpaper"]) + f'''<rect width="{WIDTH}" height="110" fill="{u["window"]}"/>
<rect x="720" y="520" width="1700" height="900" rx="36" fill="{u["view"]}" stroke="{u["button"]}" stroke-width="8"/>
<path d="M720 660 V556 a36 36 0 0 1 36 -36 H2384 a36 36 0 0 1 36 36 V660 Z" fill="{u["window"]}"/>
{lines}<rect x="1440" y="1850" width="960" height="220" rx="48" fill="{u["window"]}"/>{icons}
''', 960, 540)


def color_scheme(t, scheme):
    u, ansi = t["ui"], t["ansi"]
    alternate = mix(u["window"], u["text"], .06)
    header = mix(u["window"], "#000000", .2 if t["dark"] else .05)

    def group(name, background, alt, text=u["text"], muted=u["muted"], accent=u["accent"], link=ansi["blue"]):
        values = {"BackgroundNormal": background, "BackgroundAlternate": alt,
                  "DecorationFocus": u["accent"], "DecorationHover": u["accent"],
                  "ForegroundNormal": text, "ForegroundInactive": muted, "ForegroundActive": accent,
                  "ForegroundLink": link, "ForegroundVisited": muted, "ForegroundNegative": ansi["red"],
                  "ForegroundNeutral": ansi["yellow"], "ForegroundPositive": ansi["green"]}
        return f"[Colors:{name}]\n" + "".join(f"{k}={kde(v)}\n" for k, v in values.items()) + "\n"

    on = u["on_accent"]
    return (
        "[ColorEffects:Disabled]\nColor=56,56,56\nColorAmount=0\nColorEffect=0\nContrastAmount=0.65\n"
        "ContrastEffect=1\nIntensityAmount=0.1\nIntensityEffect=2\n\n"
        "[ColorEffects:Inactive]\nEnable=false\n\n"
        + group("Button", u["button"], alternate) + group("Complementary", u["window"], alternate)
        + group("Header", header, u["window"]) + group("Header][Inactive", u["window"], header)
        + group("Selection", u["accent"], u["accent"], on, mix(on, u["accent"], .3), on, on)
        + group("Tooltip", u["window"], alternate) + group("View", u["view"], mix(u["view"], u["text"], .03))
        + group("Window", u["window"], alternate)
        + f"[General]\nColorScheme={scheme}\nName=Valcon {t['name']}\n\n[KDE]\ncontrast=4\n\n"
        f"[WM]\nactiveBackground={kde(header)}\nactiveBlend={kde(u['text'])}\nactiveForeground={kde(u['text'])}\n"
        f"inactiveBackground={kde(u['window'])}\ninactiveBlend={kde(u['muted'])}\ninactiveForeground={kde(u['muted'])}\n")


def konsole(t, scheme):
    u, ansi = t["ui"], t["ansi"]
    black, white = (u["button"], mix(u["text"], u["muted"], .4)) if t["dark"] else (u["text"], u["muted"])
    colors = {"Background": u["view"], "Foreground": u["text"], "Color0": black,
              **{f"Color{i}": c for i, c in enumerate(ansi.values(), 1)}, "Color7": white}
    toward = "#FFFFFF" if t["dark"] else "#000000"
    text = ""
    for name, c in colors.items():
        # Yellow stays the same because the prompt uses it in bold.
        bright = c if name in ("Background", "Color3") else mix(c, u["muted"], .6) if name == "Color0" else mix(c, toward, .3)
        text += f"[{name}]\nColor={kde(c)}\n\n[{name}Intense]\nColor={kde(bright)}\n\n"
    write(f"konsole/{scheme}.colorscheme",
          text + f"[General]\nDescription=Valcon {t['name']}\nOpacity=0.94\nBlur=true\n")
    write(f"konsole/{scheme}.profile",
          f"[Appearance]\nColorScheme={scheme}\nFont=JetBrains Mono,11,-1,5,400,0,0,0,0,0,0,0,0,0,0,1\n\n"
          f"[General]\nName={scheme}\nParent=FALLBACK/\nTerminalColumns=110\nTerminalRows=20\n\n"
          "[Interaction Options]\nAutoCopySelectedText=true\n")


def frame(r, prefix="", fill="Background", opacity=1.0, outline=.16, x=0, y=0):
    """Nine-part SVG frame with corner radius r, as Plasma's styles need it.

    The outline is made of filled paths: strokes reach over the edge of a part and would
    show as seams.
    """
    far, q = r + 32, r - 1
    size = far + r
    end = size - 1
    parts = {
        "topleft": (f"M0 {r} A{r} {r} 0 0 1 {r} 0 V{r} Z", f"M0 {r} A{r} {r} 0 0 1 {r} 0 V1 A{q} {q} 0 0 0 1 {r} Z"),
        "topright": (f"M{far} 0 A{r} {r} 0 0 1 {size} {r} H{far} Z",
                     f"M{far} 0 A{r} {r} 0 0 1 {size} {r} H{end} A{q} {q} 0 0 0 {far} 1 Z"),
        "bottomright": (f"M{size} {far} A{r} {r} 0 0 1 {far} {size} V{far} Z",
                        f"M{size} {far} A{r} {r} 0 0 1 {far} {size} V{end} A{q} {q} 0 0 0 {end} {far} Z"),
        "bottomleft": (f"M{r} {size} A{r} {r} 0 0 1 0 {far} H{r} Z",
                       f"M{r} {size} A{r} {r} 0 0 1 0 {far} H1 A{q} {q} 0 0 0 {r} {end} Z"),
        "top": (f"M{r} 0 H{far} V{r} H{r} Z", f"M{r} 0 H{far} V1 H{r} Z"),
        "bottom": (f"M{r} {far} H{far} V{size} H{r} Z", f"M{r} {end} H{far} V{size} H{r} Z"),
        "left": (f"M0 {r} H{r} V{far} H0 Z", f"M0 {r} H1 V{far} H0 Z"),
        "right": (f"M{far} {r} H{size} V{far} H{far} Z", f"M{end} {r} H{size} V{far} H{end} Z"),
        "center": (f"M{r} {r} H{far} V{far} H{r} Z", ""),
    }
    text = ""
    for name, (area, line) in parts.items():
        text += (f'<g id="{prefix}{name}" transform="translate({x} {y})">'
                 f'<path class="ColorScheme-{fill}" d="{area}" fill="currentColor" fill-opacity="{opacity}"/>')
        if line and outline:
            text += f'<path class="ColorScheme-Text" d="{line}" fill="currentColor" fill-opacity="{outline}"/>'
        text += "</g>\n"
    return text


def hints(names, size, y):
    """Marker rectangles: Plasma reads margins and options from their ids and sizes."""
    return "".join(f'<rect id="{name}" x="{i * 12}" y="{y}" width="{size}" height="{size}" fill="#f0f"/>\n'
                   for i, name in enumerate(names))


def style_svg(path, body):
    write(f"plasma/desktoptheme/valcon/{path}.svg",
          '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400" width="400" height="400">\n'
          '<defs><style type="text/css" id="current-color-scheme">\n.ColorScheme-Text { color:#e8e8e8; }\n'
          '.ColorScheme-Background { color:#151b26; }\n.ColorScheme-Highlight { color:#f7931e; }\n'
          f'</style></defs>\n{body}</svg>\n')


def plasma_style():
    """Rounded panels with a thin outline and softer dock highlights; the rest is Breeze."""
    write("plasma/desktoptheme/valcon/metadata.json", json.dumps({
        "KPlugin": {"Authors": [{"Name": "CAZO NET"}], "Id": "valcon", "Name": "Valcon", "Version": "0.1.0"},
        "X-Plasma-API-Minimum-Version": "6.0"}, indent=4) + "\n")
    edges = ("top", "bottom", "left", "right")
    for folder, opacity in (("widgets", .88), ("solid/widgets", 1)):
        style_svg(f"{folder}/panel-background",
                  frame(16, opacity=opacity) + frame(16, "mask-", outline=0, x=80)
                  + hints([f"hint-{e}-margin" for e in edges], 4, 300)
                  + hints([f"thick-hint-{e}-margin" for e in edges], 8, 320)
                  + hints(("hint-stretch-borders", "thick-center"), 10, 340))
    states = (("normal-", "Text", .05), ("hover-", "Text", .12), ("focus-", "Text", .14),
              ("minimized-", "Text", .03), ("attention-", "Highlight", .45), ("progress-", "Highlight", .3))
    style_svg("widgets/tasks", "".join(
        frame(12, prefix, fill, opacity, 0, x=i * 60) + hints([f"{prefix}hint-{e}-margin" for e in edges], 4, 300 + i * 6)
        for i, (prefix, fill, opacity) in enumerate(states)) + hints(("hint-stretch-borders",), 10, 340))


def main():
    plasma_style()
    layout = (HERE / "layout.js").read_text()
    splash = (HERE / "Splash.qml").read_text()
    for path in sorted(HERE.glob("*.toml")):
        slug, t = path.stem, tomllib.loads(path.read_text())
        scheme, ident = "Valcon" + t["name"], f"com.cazonet.valcon.{slug}"
        write(f"color-schemes/{scheme}.colors", color_scheme(t, scheme))
        konsole(t, scheme)
        write(f"wallpapers/{scheme}/contents/images/3840x2160.svg", svg(scene(t["wallpaper"])))
        write(f"wallpapers/{scheme}/metadata.json", json.dumps({"KPlugin": {
            "Authors": [{"Name": "CAZO NET"}], "Id": scheme, "Name": f"Valcon {t['name']}"}}, indent=4) + "\n")
        package = f"plasma/look-and-feel/{ident}"
        write(f"{package}/metadata.json", json.dumps({
            "KPackageStructure": "Plasma/LookAndFeel",
            "KPlugin": {"Authors": [{"Name": "CAZO NET"}], "Category": "", "Id": ident, "Version": "0.1.0",
                        "Name": f"Valcon {t['name']}", "Description": t["description"]},
            "X-Plasma-APIVersion": "2"}, indent=4) + "\n")
        icons = "breeze-dark" if t["dark"] else "breeze"
        write(f"{package}/contents/defaults", f"""[kdeglobals][KDE]
widgetStyle=Breeze

[kdeglobals][General]
ColorScheme={scheme}

[kdeglobals][Icons]
Theme={icons}

[plasmarc][Theme]
name=valcon

[Wallpaper]
Image={scheme}

[kcminputrc][Mouse]
cursorTheme=breeze_cursors

[kwinrc][org.kde.kdecoration2]
library=org.kde.breeze
theme=Breeze

[KSplash]
Theme={ident}
""")
        write(f"{package}/contents/layouts/org.kde.plasma.desktop-layout.js", layout.replace("@WALLPAPER@", scheme))
        write(f"{package}/contents/splash/Splash.qml",
              splash.replace("@BACKGROUND@", t["wallpaper"]["sky"][0]).replace("@TEXT@", t["ui"]["text"])
              .replace("@ACCENT@", t["ui"]["accent"]))
        write(f"{package}/contents/previews/preview.svg", preview(t))


main()
