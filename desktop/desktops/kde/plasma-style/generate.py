#!/usr/bin/env python3
"""Write the Valcon Plasma style: rounder panels, menus and dock entries.

usage: generate.py OUTPUT_DIR

Only the shapes are here. Colours are marked with ColorScheme classes, which Plasma fills in
from the active colour scheme, so all Valcon themes share this one style. Anything not
written here falls back to Plasma's default style.
"""
import json
import pathlib
import sys

OUT = pathlib.Path(sys.argv[1]) / "usr/share/plasma/desktoptheme/valcon"
CLASSES = """<style id="current-color-scheme" type="text/css">
.ColorScheme-Text { color:#E6EAF0; }
.ColorScheme-Background { color:#10151D; }
.ColorScheme-Highlight { color:#F7931E; }
.ColorScheme-ButtonFocus { color:#F7931E; }
.ColorScheme-PositiveText { color:#6EC88C; }
</style>
"""


class Drawing:
    """An SVG whose parts are laid out one below the other, so that none overlap."""

    def __init__(self):
        self.parts, self.defs, self.y = [], "", 0

    def save(self, *names):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 {self.y}" width="400" height="{self.y}">\n'
               f'<defs>{CLASSES}{self.defs}</defs>\n' + "\n".join(self.parts) + "\n</svg>\n")
        for name in names:
            path = OUT / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(svg)

    def hint(self, name, width, height):
        self.parts.append(f'<rect id="{name}" x="0" y="{self.y}" width="{width}" height="{height}" fill="#808080"/>')
        self.y += height + 4

    def margins(self, prefix, top, right, bottom, left):
        self.hint(f"{prefix}hint-top-margin", 8, top)
        self.hint(f"{prefix}hint-bottom-margin", 8, bottom)
        self.hint(f"{prefix}hint-left-margin", left, 8)
        self.hint(f"{prefix}hint-right-margin", right, 8)

    def frame(self, prefix, r, fill, fill_opacity, stroke=None, stroke_opacity=0.0):
        """A rounded box in the nine parts that Plasma stretches."""
        size, mid = 2 * r + 20, 20

        def ink(path, cls, opacity):
            return f'<path d="{path}" class="ColorScheme-{cls}" fill="currentColor" fill-opacity="{opacity}"/>'

        # Corner drawn for the top left, then mirrored into place.
        quarter = f"M0 {r} A{r} {r} 0 0 1 {r} 0 V{r} Z"
        ring = f"M0 {r} A{r} {r} 0 0 1 {r} 0 V1 A{r - 1} {r - 1} 0 0 0 1 {r} Z"
        corner = ink(quarter, fill, fill_opacity) + (ink(ring, stroke, stroke_opacity) if stroke else "")
        edge = ink(f"M0 0 H{mid} V{r} H0 Z", fill, fill_opacity) + (ink(f"M0 0 H{mid} V1 H0 Z", stroke, stroke_opacity) if stroke else "")
        side = ink(f"M0 0 V{mid} H{r} V0 Z", fill, fill_opacity) + (ink(f"M0 0 V{mid} H1 V0 Z", stroke, stroke_opacity) if stroke else "")
        for name, x, y, sx, sy, body in (
                ("topleft", 0, 0, 1, 1, corner), ("topright", size, 0, -1, 1, corner),
                ("bottomleft", 0, size, 1, -1, corner), ("bottomright", size, size, -1, -1, corner),
                ("top", r, 0, 1, 1, edge), ("bottom", r, size, 1, -1, edge),
                ("left", 0, r, 1, 1, side), ("right", size, r, -1, 1, side),
                ("center", r, r, 1, 1, ink(f"M0 0 H{mid} V{mid} H0 Z", fill, fill_opacity))):
            self.parts.append(f'<g id="{prefix}{name}" transform="translate({x} {self.y + y}) scale({sx} {sy})">{body}</g>')
        self.y += size + 4

    def entry(self, prefix, fill, opacity, line=False):
        """A dock entry: a rounded box set in from the edge of its nine parts."""
        c, inset, r, mid = 20, 5, 10, 20
        size = 2 * c + mid

        def ink(path, cls=fill, alpha=opacity):
            return f'<path d="{path}" class="ColorScheme-{cls}" fill="currentColor" fill-opacity="{alpha}"/>'

        def part(w, h):
            return f'<path d="M0 0 H{w} V{h} H0 Z" fill="none"/>'  # keeps the part's full size

        corner = part(c, c) + ink(f"M{inset} {inset + r} A{r} {r} 0 0 1 {inset + r} {inset} H{c} V{c} H{inset} Z")
        edge = part(mid, c) + ink(f"M0 {inset} H{mid} V{c} H0 Z")
        under = edge + (ink(f"M0 1 H{mid} V3.5 H0 Z", "ButtonFocus", 1) if line else "")
        side = part(c, mid) + ink(f"M{inset} 0 H{c} V{mid} H{inset} Z")
        for name, x, y, sx, sy, body in (
                ("topleft", 0, 0, 1, 1, corner), ("topright", size, 0, -1, 1, corner),
                ("bottomleft", 0, size, 1, -1, corner), ("bottomright", size, size, -1, -1, corner),
                ("top", c, 0, 1, 1, edge), ("bottom", c, size, 1, -1, under),
                ("left", 0, c, 1, 1, side), ("right", size, c, -1, 1, side),
                ("center", c, c, 1, 1, ink(f"M0 0 H{mid} V{mid} H0 Z"))):
            self.parts.append(f'<g id="{prefix}{name}" transform="translate({x} {self.y + y}) scale({sx} {sy})">{body}</g>')
        self.y += size + 4

    def shadow(self, reach, r, strength):
        """Soft shadow around a box with corner radius r."""
        s, mid = reach + r, 20
        size = 2 * s + mid
        edge = r / s
        stops = "".join(
            f'<stop offset="{edge + (1 - edge) * t:.3f}" stop-color="#000" stop-opacity="{strength * (1 - t) ** 2.2:.3f}"/>'
            for t in (0, .15, .3, .45, .6, .8, 1))
        self.defs += f'<radialGradient id="sc" cx="{s}" cy="{s}" r="{s}" gradientUnits="userSpaceOnUse">{stops}</radialGradient>'
        self.defs += f'<linearGradient id="ss" x1="0" y1="{s}" x2="0" y2="0" gradientUnits="userSpaceOnUse">{stops}</linearGradient>'
        self.defs += f'<linearGradient id="sl" x1="{s}" y1="0" x2="0" y2="0" gradientUnits="userSpaceOnUse">{stops}</linearGradient>'
        corner = f'<path d="M0 0 H{s} V{s} H0 Z" fill="url(#sc)"/>'
        top = f'<path d="M0 0 H{mid} V{s} H0 Z" fill="url(#ss)"/>'
        side = f'<path d="M0 0 H{s} V{mid} H0 Z" fill="url(#sl)"/>'
        for name, x, y, sx, sy, body in (
                ("topleft", 0, 0, 1, 1, corner), ("topright", size, 0, -1, 1, corner),
                ("bottomleft", 0, size, 1, -1, corner), ("bottomright", size, size, -1, -1, corner),
                ("top", s, 0, 1, 1, top), ("bottom", s, size, 1, -1, top),
                ("left", 0, s, 1, 1, side), ("right", size, s, -1, 1, side),
                ("center", s, s, 1, 1, f'<path d="M0 0 H{mid} V{mid} H0 Z" fill="none"/>')):
            self.parts.append(f'<g id="shadow-{name}" transform="translate({x} {self.y + y}) scale({sx} {sy})">{body}</g>')
        self.y += size + 4
        self.margins("shadow-", reach, reach, reach, reach)


def background(radius, opacity, margins, thick=None, gap=None):
    d = Drawing()
    d.frame("", radius, "Background", opacity, "Text", .16)
    d.margins("", *margins)
    d.frame("mask-", radius, "Background", 1)  # where the blur behind the panel goes
    if thick:
        d.hint("thick-center", 8, 8)
        d.margins("thick-", *thick)
    if gap:  # between a floating panel and the edges of the screen
        d.frame("floating-", radius, "Background", 0)
        d.margins("floating-", *gap)
    d.shadow(18, radius, .30)
    d.hint("hint-tile-center", 8, 8)
    return d


background(16, .94, (2, 4, 2, 4), (8, 12, 8, 12), (8, 8, 18, 8)).save("widgets/panel-background.svg", "translucent/widgets/panel-background.svg")
background(16, 1, (2, 4, 2, 4), (8, 12, 8, 12), (8, 8, 18, 8)).save("solid/widgets/panel-background.svg", "opaque/widgets/panel-background.svg")
background(14, .97, (8, 8, 8, 8)).save("dialogs/background.svg", "translucent/dialogs/background.svg")
background(14, 1, (8, 8, 8, 8)).save("solid/dialogs/background.svg", "opaque/dialogs/background.svg")
background(8, 1, (6, 8, 6, 8)).save("widgets/tooltip.svg")

# Dock entries: quiet for open windows, with a short amber line under the one in front.
tasks = Drawing()
for side in ("", "north-", "west-", "east-"):
    for state, look in (("normal", ("Text", .05)), ("minimized", ("Text", .03)), ("hover", ("Text", .12)),
                        ("focus", ("Text", .09)), ("attention", ("ButtonFocus", .35)),
                        ("progress", ("PositiveText", .35))):
        tasks.entry(f"{side}{state}-", *look, line=state == "focus")
        tasks.margins(f"{side}{state}-", 4, 4, 4, 4)
for side, arrow in (("bottom", "M2 5 L5 2 L8 5"), ("top", "M2 2 L5 5 L8 2"), ("left", "M2 2 L5 5 L2 8"), ("right", "M5 2 L2 5 L5 8")):
    tasks.parts.append(f'<g id="group-expander-{side}" transform="translate(0 {tasks.y})"><path d="{arrow}" fill="none" '
                       'class="ColorScheme-Text" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></g>')
    tasks.y += 14
tasks.save("widgets/tasks.svg")

(OUT / "metadata.json").write_text(json.dumps({"KPlugin": {
    "Authors": [{"Name": "CAZO NET"}], "License": "GPL-3.0-only", "Category": "", "Description": "Rounded panels, menus and dock",
    "Id": "valcon", "Name": "Valcon", "Version": "0.1.0"}, "X-Plasma-API": "5.0"}, indent=4) + "\n")
(OUT / "plasmarc").write_text("[ContrastEffect]\nenabled=true\ncontrast=0.2\nsaturation=1.7\n\n[AdaptiveTransparency]\nenabled=true\n")
