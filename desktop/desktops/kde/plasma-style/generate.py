#!/usr/bin/env python3
"""Write the Valcon Plasma style: bars, pop-ups and controls with thin lines and the shapes of desktop/STYLE.md.

usage: generate.py OUTPUT_DIR

Only the shapes are here. Colors are marked with ColorScheme classes, which Plasma fills in
from the active color scheme, so all Valcon themes share these drawings. Anything not
written here falls back to Plasma's default style.

Everything is opaque and has no shadow, because both cost time on a computer without a
graphics card.
"""
import json
import pathlib
import sys
import tomllib

OUT = pathlib.Path(sys.argv[1]) / "usr/share/plasma/desktoptheme/valcon"
CLASSES = """<style id="current-color-scheme" type="text/css">
.ColorScheme-Text { color:#DDE2E7; }
.ColorScheme-Background { color:#0C0E11; }
.ColorScheme-Highlight { color:#FF9A1F; }
.ColorScheme-ButtonFocus { color:#FF9A1F; }
.ColorScheme-PositiveText { color:#86D993; }
</style>
"""


def ink(path, color, opacity):
    return f'<path d="{path}" class="ColorScheme-{color}" fill="currentColor" fill-opacity="{opacity}"/>'


class Drawing:
    """An SVG whose parts are laid out one below the other, so that none overlap."""

    def __init__(self):
        self.parts, self.y = [], 0

    def save(self, *names):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 {self.y}" width="400" height="{self.y}">\n'
               f'<defs>{CLASSES}</defs>\n' + "\n".join(self.parts) + "\n</svg>\n")
        for name in names:
            path = OUT / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(svg)

    def part(self, name, width, height, body):
        self.parts.append(f'<g id="{name}" transform="translate(0 {self.y})"><path d="M0 0 H{width} V{height} H0 Z" fill="none"/>{body}</g>')
        self.y += height + 4

    def hint(self, name, width, height):
        # Plasma takes a hint of size 0 for a missing one. A thousandth already puts the bar's entries
        # between two pixels, and without 3D acceleration their last line then stays unpainted.
        least = "0.000000001"
        self.parts.append(f'<rect id="{name}" x="0" y="{self.y}" width="{width or least}" height="{height or least}" fill="#808080"/>')
        self.y += height + 4

    def margins(self, prefix, top, right, bottom, left):
        self.hint(f"{prefix}hint-top-margin", 8, top)
        self.hint(f"{prefix}hint-bottom-margin", 8, bottom)
        self.hint(f"{prefix}hint-left-margin", left, 8)
        self.hint(f"{prefix}hint-right-margin", right, 8)

    def frame(self, prefix, fill, opacity, line=None, strength=0, width=1, sides="tblr", inset=0, round=0, cut=0):
        """A box in the nine parts that Plasma stretches, with a line on the given sides.

        round is the radius of its corners, and cut how much the lower right one loses instead.
        """
        if round:
            return self.round_frame(prefix, fill, opacity, line, strength, width, round, cut)
        e, mid = 4 + inset, 20      # size of the outer parts and of the one in the middle
        columns = {"left": (0, e), "": (e, mid), "right": (e + mid, e)}
        rows = {"top": (0, e), "": (e, mid), "bottom": (e + mid, e)}
        end = 2 * e + mid - inset
        for row, (y, h) in rows.items():
            for column, (x, w) in columns.items():
                left, right = max(x, inset), min(x + w, end)
                top, bottom = max(y, inset), min(y + h, end)
                body = f'<path d="M{x} {y} h{w} v{h} h{-w} Z" fill="none"/>' if inset else ""
                body += ink(f"M{left} {top} H{right} V{bottom} H{left} Z", fill, opacity)
                if line:
                    if row == "top" and "t" in sides:
                        body += ink(f"M{left} {top} H{right} v{width} H{left} Z", line, strength)
                    if row == "bottom" and "b" in sides:
                        body += ink(f"M{left} {bottom} H{right} v{-width} H{left} Z", line, strength)
                    # The lines at the sides end where those above and below begin.
                    a = top + width if row == "top" and "t" in sides else top
                    b = bottom - width if row == "bottom" and "b" in sides else bottom
                    if column == "left" and "l" in sides:
                        body += ink(f"M{left} {a} h{width} V{b} h{-width} Z", line, strength)
                    if column == "right" and "r" in sides:
                        body += ink(f"M{right} {a} h{-width} V{b} h{width} Z", line, strength)
                self.parts.append(f'<g id="{prefix}{(row + column) or "center"}" transform="translate(0 {self.y})">{body}</g>')
        self.y += 2 * e + mid + 4

    def round_frame(self, prefix, fill, opacity, line, strength, w, r, cut):
        e, mid = max(4, r, cut), 20
        t, i = e - r, r - w             # where the curve begins in a corner, and the radius of the line's inner side
        out, back = f"A{r} {r} 0 0", f"A{i} {i} 0 0"
        k = e - cut - w * .4142         # the inner side of the line at the cut
        # What is filled, then the line on it. The line is a filled shape too: half of a stroke would reach
        # over the edge of its part, and Plasma would then shrink the part and leave a gap.
        parts = {
            "topleft": (0, 0, e, e, f"M0 {e} V{r} {out} 1 {r} 0 H{e} V{e} Z", f"M0 {e} V{r} {out} 1 {r} 0 H{e} V{w} H{r} {back} 0 {w} {r} V{e} Z"),
            "top": (e, 0, mid, e, f"M0 0 H{mid} V{e} H0 Z", f"M0 0 H{mid} V{w} H0 Z"),
            "topright": (e + mid, 0, e, e, f"M0 0 H{t} {out} 1 {e} {r} V{e} H0 Z",
                         f"M0 0 H{t} {out} 1 {e} {r} V{e} H{e - w} V{r} {back} 0 {t} {w} H0 Z"),
            "left": (0, e, e, mid, f"M0 0 H{e} V{mid} H0 Z", f"M0 0 H{w} V{mid} H0 Z"),
            "center": (e, e, mid, mid, f"M0 0 H{mid} V{mid} H0 Z", ""),
            "right": (e + mid, e, e, mid, f"M0 0 H{e} V{mid} H0 Z", f"M{e - w} 0 H{e} V{mid} H{e - w} Z"),
            "bottomleft": (0, e + mid, e, e, f"M0 0 V{t} {out} 0 {r} {e} H{e} V0 Z",
                           f"M0 0 V{t} {out} 0 {r} {e} H{e} V{e - w} H{r} {back} 1 {w} {t} V0 Z"),
            "bottom": (e, e + mid, mid, e, f"M0 0 H{mid} V{e} H0 Z", f"M0 {e - w} H{mid} V{e} H0 Z"),
            "bottomright": (e + mid, e + mid, e, e, *(
                (f"M0 0 H{e} V{e - cut} L{e - cut} {e} H0 Z", f"M{e} 0 V{e - cut} L{e - cut} {e} H0 V{e - w} H{k} L{e - w} {k} V0 Z") if cut else
                (f"M0 0 H{e} V{t} {out} 1 {t} {e} H0 Z", f"M{e} 0 V{t} {out} 1 {t} {e} H0 V{e - w} H{t} {back} 0 {e - w} {t} V0 Z"))),
        }
        for name, (x, y, width, height, area, edge) in parts.items():
            body = f'<path d="M0 0 H{width} V{height} H0 Z" fill="none"/>' + ink(area, fill, opacity)
            if line and strength and edge:
                body += ink(edge, line, strength)
            self.parts.append(f'<g id="{prefix}{name}" transform="translate({x} {self.y + y})">{body}</g>')
        self.y += 2 * e + mid + 4


def background(margins, thick=None, gap=None, line=.14, **shape):
    d = Drawing()
    d.frame("", "Background", 1, "Text", line, **shape)
    d.margins("", *margins)
    if thick:
        d.hint("thick-center", 8, 8)
        d.margins("thick-", *thick)
    if gap:  # between a floating panel and the edges of the screen
        d.frame("floating-", "Background", 0)
        d.margins("floating-", *gap)
    d.hint("hint-tile-center", 8, 8)
    return d


for folder in ("", "translucent/", "solid/", "opaque/"):
    # A bar along an edge of the screen has no corners. The floating one shows them.
    background((0, 0, 0, 0), (4, 4, 4, 4), (12, 12, 12, 12), line=.14, round=16).save(f"{folder}widgets/panel-background.svg")
    background((8, 8, 8, 8), line=.2, round=14).save(f"{folder}dialogs/background.svg")
background((6, 9, 6, 9), line=.2, round=9).save("widgets/tooltip.svg")
background((8, 8, 8, 8), round=14).save("widgets/background.svg", "widgets/translucentbackground.svg")

# The strips at the top and the bottom of a pop-up.
heading = Drawing()
heading.frame("header-", "Text", .015, "Text", .11, sides="b")
heading.frame("footer-", "Text", .015, "Text", .11, sides="t")
heading.margins("", 8, 8, 8, 8)
heading.hint("hint-stretch-borders", 4, 4)
heading.save("widgets/plasmoidheading.svg")

# Entries of KDE's own task bar, for people who add it.
tasks = Drawing()
for side, edge in (("", "l"), ("north-", "t"), ("south-", "b"), ("west-", "l"), ("east-", "r")):
    for state, look in (("normal", ("Text", .05)), ("minimized", ("Text", .02)), ("hover", ("Text", .10)),
                        ("focus", ("Text", .09)), ("attention", ("ButtonFocus", .35)),
                        ("progress", ("PositiveText", .35))):
        tasks.frame(f"{side}{state}-", *look, *(("ButtonFocus", 1, 3, edge) if state == "focus" else ()))
        tasks.margins(f"{side}{state}-", 4, 4, 4, 4)
for side, arrow in (("bottom", "M2 5 L5 2 L8 5"), ("top", "M2 2 L5 5 L8 2"), ("left", "M2 2 L5 5 L2 8"), ("right", "M5 2 L2 5 L5 8")):
    tasks.part(f"group-expander-{side}", 10, 10, f'<path d="{arrow}" fill="none" class="ColorScheme-Text" stroke="currentColor" stroke-width="1.4"/>')
tasks.save("widgets/tasks.svg")

# Controls in menus and pop-ups, with the shapes that applications get from style/style.cpp.
buttons = Drawing()
for state, fill, line, margin in (("normal", .06, .2, 6), ("pressed", .18, .3, 6), ("hover", .06, .16, 0),
                                  ("toolbutton-hover", .09, 0, 4), ("toolbutton-pressed", .17, 0, 4)):
    buttons.frame(f"{state}-", "Text", fill, "Text", line, round=8)
    buttons.margins(f"{state}-", *[margin] * 4)
for state in ("focus", "toolbutton-focus"):
    buttons.frame(f"{state}-", "Highlight", 0, "Highlight", 1, round=8)
    buttons.margins(f"{state}-", 0, 0, 0, 0)
buttons.frame("shadow-", "Background", 0)
buttons.margins("shadow-", 0, 0, 0, 0)
buttons.frame("mask-normal-", "Background", 1, round=8)
buttons.save("widgets/button.svg")

field = Drawing()
field.frame("base-", "Text", .03, "Text", .2, round=8)
field.margins("base-", 6, 6, 6, 6)
for state, *line in (("hover", "Text", .16), ("focus", "Highlight", 1)):
    field.frame(f"{state}-", "Text", 0, *line, round=8)
    field.margins(f"{state}-", 0, 0, 0, 0)
field.frame("focusframe-", "Text", 0)
field.margins("focusframe-", 0, 0, 0, 0)
field.hint("hint-focus-over-base", 4, 4)
field.hint("hint-tile-center", 4, 4)
field.save("widgets/lineedit.svg")

rows = Drawing()
rows.frame("normal-", "Text", 0)
rows.frame("hover-", "Text", .08, round=8)
rows.frame("open-", "Text", .12, round=10)     # an entry of the bar while its pop-up is open
for state, strength in (("selected", .16), ("selected+hover", .22)):
    rows.frame(f"{state}-", "Highlight", strength, "Highlight", .6, round=8)
rows.hint("hint-tile-center", 4, 4)
rows.save("widgets/viewitem.svg")

tabs = Drawing()
for side in ("north", "south", "west", "east"):
    tabs.frame(f"{side}-active-tab-", "Highlight", .16, "Highlight", .6, round=8)
    tabs.margins(f"{side}-active-tab-", 8, 6, 8, 6)
tabs.hint("hint-tile-center", 4, 4)
tabs.save("widgets/tabbar.svg")

for way in ("horizontal", "vertical"):
    meter = Drawing()
    meter.frame("bar-inactive-", "Text", .12)
    meter.frame("bar-active-", "Highlight", 1)
    meter.hint("hint-bar-size", 4, 4)
    meter.hint("hint-tile-center", 4, 4)
    meter.save(f"widgets/bar_meter_{way}.svg")


def square(size, color, opacity=1, inset=0, round=5):
    side = size - 2 * inset
    return (f'<rect x="{inset}" y="{inset}" width="{side}" height="{side}" rx="{round}" class="ColorScheme-{color}" fill="currentColor"'
            f' fill-opacity="{opacity}"/>')


def ring(size, color, width, round=8):
    return (f'<rect x="{width / 2}" y="{width / 2}" width="{size - width}" height="{size - width}" rx="{round}" class="ColorScheme-{color}"'
            f' fill="none" stroke="currentColor" stroke-width="{width}"/>')


slider = Drawing()
slider.frame("groove-", "Text", .16)
slider.frame("groove-highlight-", "Highlight", 1)
for way in ("horizontal", "vertical"):
    slider.part(f"{way}-slider-handle", 14, 14, square(14, "Highlight"))
    slider.part(f"{way}-slider-hover", 20, 20, square(20, "Highlight", .3))
    slider.part(f"{way}-slider-focus", 20, 20, ring(20, "Text", 1.5))
    slider.part(f"{way}-slider-shadow", 14, 14, "")
slider.hint("hint-handle-size", 14, 14)
slider.hint("hint-tile-center", 4, 4)
slider.save("widgets/slider.svg")

switch = Drawing()
switch.frame("inactive-", "Text", .2, round=8)
switch.frame("active-", "Highlight", 1, round=8)
for state in ("handle", "handle-hover", "handle-pressed"):
    switch.part(state, 20, 20, square(20, "Background", inset=3))
switch.part("handle-focus", 24, 24, ring(24, "Text", 1.5))
switch.part("handle-shadow", 20, 20, "")
switch.hint("hint-bar-size", 40, 20)
switch.save("widgets/switch.svg")

(OUT / "plasmarc").write_text("".join(f"[{effect}]\nenabled=false\n\n" for effect in ("ContrastEffect", "BlurBehindEffect", "AdaptiveTransparency")))

# Plasma keeps finished drawings by their size and not by their color. Without 3D graphics a bar then
# kept the color of the theme before, so every theme has a style with a name of its own.
parts = [path.name for path in OUT.iterdir()]
for path in sorted((pathlib.Path(__file__).resolve().parents[1] / "themes").glob("*.toml")):
    style = OUT.with_name(f"valcon-{path.stem}")
    style.mkdir(exist_ok=True)
    (style / "metadata.json").write_text(json.dumps({"KPlugin": {
        "Authors": [{"Name": "CAZO NET"}], "License": "GPL-3.0-only", "Category": "", "Description": "Bars, pop-ups and controls",
        "Id": style.name, "Name": f"Valcon {tomllib.loads(path.read_text())['name']}", "Version": "0.1.0"}, "X-Plasma-API": "5.0"}, indent=4) + "\n")
    for part in parts:
        (style / part).unlink(missing_ok=True)
        (style / part).symlink_to(f"../{OUT.name}/{part}")
