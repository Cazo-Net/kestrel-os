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
    ("system-file-manager", "valcon-files", "org.kde.dolphin", "file-manager"):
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
    ("accessories-text-editor", "valcon-editor", "org.kde.kate", "kate", "org.kde.kwrite", "kwrite"):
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

# Line icons for the top bar and toolbars, on a grid of 22. They follow the text colour.
def wire(*paths, faint=()):
    def stroke(d, opacity=1):
        return (f'<path class="ColorScheme-Text" d="{d}" fill="none" stroke="currentColor" stroke-opacity="{opacity}" '
                'stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>')
    return "".join(stroke(d) for d in paths) + "".join(stroke(d, .35) for d in faint)


def ring(x, y, r):
    return f"M{x - r} {y} a{r} {r} 0 1 0 {2 * r} 0 a{r} {r} 0 1 0 {-2 * r} 0"


SPEAKER = "M3.5 8.8 H6.2 L10.3 5.3 V16.7 L6.2 13.2 H3.5 Z"
WAVES = ("M12.9 9 a3 3 0 0 1 0 4", "M15 7 a6 6 0 0 1 0 8", "M17.1 5 a9 9 0 0 1 0 12")
BELL = "M5 15.5 H17 C15.6 14 15.4 12.6 15.4 10 a4.4 4.4 0 0 0 -8.8 0 C6.6 12.6 6.4 14 5 15.5 Z"
CLAPPER = "M9.4 18 a1.8 1.8 0 0 0 3.2 0"
SCREEN = "M4.5 4.5 H17.5 a1.5 1.5 0 0 1 1.5 1.5 V13 a1.5 1.5 0 0 1 -1.5 1.5 H4.5 A1.5 1.5 0 0 1 3 13 V6 A1.5 1.5 0 0 1 4.5 4.5 Z"
LAN = ("M9 3.5 H13 V7.5 H9 Z", "M3.5 14.5 H7.5 V18.5 H3.5 Z", "M14.5 14.5 H18.5 V18.5 H14.5 Z", "M11 7.5 V11 M5.5 14.5 V11 H16.5 V14.5")
RADIO = ("M9.3 14.5 a2.5 2.5 0 0 1 3.4 0", "M6.6 11.6 a6.4 6.4 0 0 1 8.8 0", "M3.8 8.6 a10.4 10.4 0 0 1 14.4 0")
POINT = "M11 17.2 V17.3"
RUNE = "M6.5 7 L15 14.5 L11 18.5 V3.5 L15 7.5 L6.5 15"
SLASH = "M4 4 L18 18"


def radio(bars):
    return wire(POINT, *RADIO[:bars], faint=RADIO[bars:])


SMALL = {
    ("audio-volume-muted",): wire(SPEAKER, "M13.5 9 L17.5 13 M17.5 9 L13.5 13"),
    ("audio-volume-low",): wire(SPEAKER, WAVES[0], faint=WAVES[1:]),
    ("audio-volume-medium",): wire(SPEAKER, *WAVES[:2], faint=WAVES[2:]),
    ("audio-volume-high",): wire(SPEAKER, *WAVES),
    ("notification-inactive", "preferences-desktop-notification-bell"): wire(BELL, CLAPPER),
    ("notification-active",): wire(BELL, CLAPPER, "M3.2 8 a8 8 0 0 1 2 -4.2", "M18.8 8 a8 8 0 0 0 -2 -4.2"),
    ("notifications-disabled",): wire(BELL, CLAPPER, SLASH),
    ("video-display-brightness", "brightness-high"):
        wire(ring(11, 11, 3.4), "M11 3 V4.6 M11 17.4 V19 M3 11 H4.6 M17.4 11 H19 "
             "M5.35 5.35 L6.5 6.5 M15.5 15.5 L16.65 16.65 M16.65 5.35 L15.5 6.5 M6.5 15.5 L5.35 16.65"),
    ("video-display", "preferences-desktop-display-randr"): wire(SCREEN, "M11 14.5 V18 M7.5 18 H14.5"),
    ("network-wired-activated", "network-wired"): wire(*LAN),
    ("network-wired-available", "network-wired-disconnected"): wire(faint=LAN),
    ("network-wired-unavailable", "network-unavailable"): wire(SLASH, faint=LAN),
    ("network-wireless-0", "network-wireless-connected-00", "network-wireless-signal-none",
     "network-wireless-available", "network-wireless-disconnected"): radio(0),
    ("network-wireless-20", "network-wireless-40", "network-wireless-connected-20", "network-wireless-connected-25",
     "network-wireless-connected-40", "network-wireless-signal-weak"): radio(1),
    ("network-wireless-60", "network-wireless-connected-50", "network-wireless-connected-60",
     "network-wireless-signal-ok"): radio(2),
    ("network-wireless-80", "network-wireless-100", "network-wireless-connected-75", "network-wireless-connected-80",
     "network-wireless-connected-100", "network-wireless-signal-good", "network-wireless-signal-excellent",
     "network-wireless-on"): radio(3),
    ("network-wireless-off",): wire(SLASH, faint=(POINT, *RADIO)),
    ("network-bluetooth", "network-bluetooth-activated", "preferences-system-bluetooth"): wire(RUNE),
    ("network-bluetooth-inactive", "preferences-system-bluetooth-inactive"): wire(faint=(RUNE,)),
    ("system-shutdown",): wire("M7 5.6 a7 7 0 1 0 8 0", "M11 3 V10.5"),
    ("system-reboot",): wire("M17.5 11 a6.5 6.5 0 1 1 -2 -4.7", "M17.8 3.5 V7.2 H14.1"),
    ("system-log-out",): wire("M12 4 H6 a1.5 1.5 0 0 0 -1.5 1.5 V16.5 A1.5 1.5 0 0 0 6 18 H12", "M9.5 11 H18.5 M15.3 7.8 L18.5 11 L15.3 14.2"),
    ("system-lock-screen",): wire("M6.5 10 H15.5 a1.5 1.5 0 0 1 1.5 1.5 V17 a1.5 1.5 0 0 1 -1.5 1.5 H6.5 A1.5 1.5 0 0 1 5 17 V11.5 A1.5 1.5 0 0 1 6.5 10 Z",
                                  "M7.5 10 V7 a3.5 3.5 0 0 1 7 0 V10"),
    ("tab-new",): wire("M5 3.5 H17 a1.5 1.5 0 0 1 1.5 1.5 V17 a1.5 1.5 0 0 1 -1.5 1.5 H5 A1.5 1.5 0 0 1 3.5 17 V5 A1.5 1.5 0 0 1 5 3.5 Z", "M11 7.5 V14.5 M7.5 11 H14.5"),
    ("view-split-left-right",): wire("M4.5 4 H9 V18 H4.5 A1 1 0 0 1 3.5 17 V5 A1 1 0 0 1 4.5 4 Z", "M13 4 H17.5 a1 1 0 0 1 1 1 V17 a1 1 0 0 1 -1 1 H13 Z"),
    ("edit-copy",): wire("M8 6.5 H14 L17.5 10 V17.5 a1 1 0 0 1 -1 1 H8 a1 1 0 0 1 -1 -1 V7.5 a1 1 0 0 1 1 -1 Z", "M14 6.5 V10 H17.5", "M4.5 14.5 V4.5 a1 1 0 0 1 1 -1 H12"),
    ("edit-paste",): wire("M8 5 H5.5 a1 1 0 0 0 -1 1 V17.5 a1 1 0 0 0 1 1 H16.5 a1 1 0 0 0 1 -1 V6 a1 1 0 0 0 -1 -1 H14", "M8 3.5 H14 V6.8 H8 Z", "M8 10.5 H14 M8 14 H12"),
    ("edit-find", "search"): wire(ring(9.5, 9.5, 5.5), "M13.6 13.6 L18.5 18.5"),
}

INDEX = """[Icon Theme]
Name=Valcon {name}
Comment=Valcon application icons on top of Breeze
Inherits={base},hicolor
Example=utilities-terminal
FollowsColorScheme=true
Directories=apps/scalable,symbolic,places/small,places/scalable

[apps/scalable]
Size=64
MinSize=22
MaxSize=512
Context=Applications
Type=Scalable

[symbolic]
Size=22
MinSize=16
MaxSize=31
Context=Actions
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
    small = theme / "symbolic"
    small.mkdir(exist_ok=True)
    for names, body in SMALL.items():
        for name in names:
            for file in (name, f"{name}-symbolic"):
                (small / f"{file}.svg").write_text(
                    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 22 22" width="22" height="22">'
                    '<style id="current-color-scheme" type="text/css">.ColorScheme-Text { color:#E6EAF0; }</style>'
                    f'{body}</svg>\n')
