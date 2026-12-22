#!/usr/bin/env python3
"""Write the Valcon icon themes: application icons in one style, on top of Breeze.

usage: generate.py OUTPUT_DIR LOGO_SVG

ValconDark and ValconLight share the same application icons and take everything else,
including folders tinted with the theme's accent colour, from Breeze. Applications with a
trademark of their own, such as Firefox, keep their own icon.
"""
import pathlib
import re
import sys

OUT = pathlib.Path(sys.argv[1]) / "usr/share/icons"
FALCON = "".join(re.findall(r"<path[^>]*/>", pathlib.Path(sys.argv[2]).read_text()))
AMBER, WHITE = "#F7931E", "#F2F4F7"


def line(d, color=WHITE, width=3):
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>'


def dot(x, y, r, color=WHITE):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>'


def bar(x, y, w, h, color=WHITE, r=1.5):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{color}"/>'


def tile(glyph, top="#3A404B", bottom="#262B34"):
    return (f'<defs><linearGradient id="t" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/>'
            f'<stop offset="1" stop-color="{bottom}"/></linearGradient></defs>'
            '<rect x="6" y="6" width="52" height="52" rx="11" fill="url(#t)"/>'
            '<rect x="6.75" y="6.75" width="50.5" height="50.5" rx="10.25" fill="none" stroke="#FFFFFF" stroke-opacity=".14" stroke-width="1.5"/>'
            + glyph)


PAGE = '<path d="M20 15 H37 L45 23 V46 a3 3 0 0 1 -3 3 H20 a3 3 0 0 1 -3 -3 V18 a3 3 0 0 1 3 -3 Z" fill="#F2F4F7"/><path d="M37 15 V20 a3 3 0 0 0 3 3 H45 Z" fill="#B9C0CC"/>'

# First name is the file, the others are links to it.
ICONS = {
    ("utilities-terminal", "org.kde.konsole", "konsole", "terminal"):
        tile(line("M18 23 L27 32 L18 41") + line("M32 42 H46", AMBER)),
    ("system-file-manager", "org.kde.dolphin", "file-manager"):
        '<defs><linearGradient id="b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F08A24"/><stop offset="1" stop-color="#D96F12"/></linearGradient>'
        '<linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FBC07A"/><stop offset="1" stop-color="#EFA04C"/></linearGradient></defs>'
        '<path d="M6 16 a5 5 0 0 1 5 -5 H23 a5 5 0 0 1 3.6 1.5 L30 16 H53 a5 5 0 0 1 5 5 V40 H6 Z" fill="url(#b)"/>'
        + bar(9, 20, 46, 14, "#FFFFFF", 2) +
        '<path d="M6 29 a4 4 0 0 1 4 -4 H54 a4 4 0 0 1 4 4 V48 a5 5 0 0 1 -5 5 H11 a5 5 0 0 1 -5 -5 Z" fill="url(#f)"/>',
    ("systemsettings", "preferences-system", "org.kde.systemsettings"):
        tile(line("M16 25 H48") + line("M16 39 H48") + dot(40, 25, 5) + dot(25, 39, 5)),
    ("valcon-ai",):
        '<circle cx="32" cy="32" r="28" fill="#20242C"/><circle cx="32" cy="32" r="27.25" fill="none" stroke="#FFFFFF" stroke-opacity=".16" stroke-width="1.5"/>'
        f'<g transform="translate(13 15.5) scale(.042)">{FALCON}</g>',
    ("kate", "org.kde.kate", "accessories-text-editor", "kwrite", "org.kde.kwrite"):
        tile(PAGE + line("M23 28 H36", "#5A6474", 2) + line("M23 34 H32", "#5A6474", 2)
             + f'<path d="M34 41 L46 29 L50 33 L38 45 L33 46 Z" fill="{AMBER}"/>'),
    ("okular", "org.kde.okular"):
        tile(PAGE + bar(22, 28, 18, 3, AMBER) + bar(22, 34, 18, 2.5, "#8A93A2") + bar(22, 39, 12, 2.5, "#8A93A2")),
    ("gwenview", "org.kde.gwenview"):
        tile('<rect x="14" y="17" width="36" height="30" rx="4" fill="#F2F4F7"/>'
             f'<path d="M17 44 L27 30 L34 38 L39 33 L47 44 Z" fill="#2B4A6F"/>' + dot(39, 25, 4, AMBER)),
    ("ark", "org.kde.ark"):
        tile('<rect x="15" y="17" width="34" height="11" rx="2.5" fill="#F7931E"/><path d="M17 30 H47 V45 a3 3 0 0 1 -3 3 H20 a3 3 0 0 1 -3 -3 Z" fill="#F2F4F7"/>'
             + bar(27, 34, 10, 4, "#5A6474", 2)),
    ("spectacle", "org.kde.spectacle"):
        tile(line("M16 25 V19 a3 3 0 0 1 3 -3 H25 M39 16 H45 a3 3 0 0 1 3 3 V25 M48 39 V45 a3 3 0 0 1 -3 3 H39 M25 48 H19 a3 3 0 0 1 -3 -3 V39")
             + f'<circle cx="32" cy="32" r="7" fill="none" stroke="{AMBER}" stroke-width="3"/>'),
    ("utilities-system-monitor", "org.kde.plasma-systemmonitor", "ksysguardd"):
        tile(line("M14 34 H22 L27 20 L34 46 L39 30 L42 34 H50", AMBER)),
    ("hwinfo", "org.kde.kinfocenter", "kinfocenter"):
        tile('<rect x="21" y="21" width="22" height="22" rx="4" fill="none" stroke="#F2F4F7" stroke-width="3"/>'
             + "".join(line(d, WHITE, 2.5) for d in ("M27 15 V18", "M37 15 V18", "M27 46 V49", "M37 46 V49",
                                                     "M15 27 H18", "M15 37 H18", "M46 27 H49", "M46 37 H49"))
             + bar(28, 28, 8, 8, AMBER)),
    ("kmenuedit",):
        tile("".join(bar(17 + 11 * (i % 3), 17 + 11 * (i // 3), 8, 8, AMBER if i == 4 else WHITE, 2) for i in range(9))),
}

INDEX = """[Icon Theme]
Name=Valcon {name}
Comment=Valcon application icons on top of Breeze
Inherits={base},hicolor
Example=utilities-terminal
FollowsColorScheme=true
Directories=apps/scalable,places/small,places/scalable

[apps/scalable]
Size=64
MinSize=22
MaxSize=512
Context=Applications
Type=Scalable

[places/small]
Size=22
MinSize=16
MaxSize=31
Context=Places
Type=Scalable

[places/scalable]
Size=64
MinSize=32
MaxSize=512
Context=Places
Type=Scalable
"""

for name, base in (("Dark", "breeze-dark"), ("Light", "breeze")):
    theme = OUT / f"Valcon{name}"
    apps = theme / "apps/scalable"
    apps.mkdir(parents=True, exist_ok=True)
    (theme / "index.theme").write_text(INDEX.format(name=name, base=base))
    for (first, *others), body in ICONS.items():
        (apps / f"{first}.svg").write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">{body}</svg>\n')
        if first == "system-file-manager":  # Breeze's large Desktop icon does not fit the rest
            (theme / "places/scalable").mkdir(parents=True, exist_ok=True)
            desktop = theme / "places/scalable/user-desktop.svg"
            desktop.unlink(missing_ok=True)
            desktop.symlink_to("../../apps/scalable/system-file-manager.svg")
            (theme / "places/small").mkdir(parents=True, exist_ok=True)
            (theme / "places/small/user-desktop.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 22 22" width="22" height="22">'
                '<style id="current-color-scheme" type="text/css">.ColorScheme-Text { color:#E6EAF0; }</style>'
                '<path class="ColorScheme-Text" fill="currentColor" fill-rule="evenodd" '
                'd="M3 4 H19 V18 H3 Z M4 5 V14 H18 V5 Z M4 15 V17 H18 V15 Z"/></svg>\n')
        for other in others:
            link = apps / f"{other}.svg"
            link.unlink(missing_ok=True)
            link.symlink_to(f"{first}.svg")
