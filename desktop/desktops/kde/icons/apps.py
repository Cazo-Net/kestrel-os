"""The icons of Valcon's own applications, on a grid of 64: a dark tile with one drawing in white and amber.

Programs by others keep the icon that their makers gave them, so they have no entry here. KDE's come
from Breeze, those of the security tools from the folder brands.
"""
from glyphs import mark

AMBER, WHITE = "#D6A56A", "#EFE8DE"


def line(d, color=WHITE, width=3):
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>'


def dot(x, y, r, color=WHITE):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>'


def bar(x, y, w, h, color=WHITE, r=1.5):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{color}"/>'


def spark(x, y, r, color=WHITE):
    """A star with four points and hollow sides."""
    k = r * .2
    return (f'<path d="M{x} {y - r} Q{x + k} {y - k} {x + r} {y} Q{x + k} {y + k} {x} {y + r} Q{x - k} {y + k} {x - r} {y} Q{x - k} {y - k} {x} {y - r} Z" '
            f'fill="{color}" stroke="{color}" stroke-width="1.5" stroke-linejoin="round"/>')


def tile(glyph):
    """A round tile, lit from above."""
    return ('<defs><linearGradient id="t" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#403B36"/><stop offset="1" stop-color="#292522"/></linearGradient></defs>'
            '<rect x="6.75" y="6.75" width="50.5" height="50.5" rx="10.25" fill="url(#t)" stroke="#FFFFFF" stroke-opacity=".14" stroke-width="1.5"/>'
            + glyph)


def drawing_tile(name, color=WHITE):
    return tile(mark(name, 32, 32, 35, color, 1, 1.8))


PAGE = ('<path d="M20 15 H37 L45 23 V46 a3 3 0 0 1 -3 3 H20 a3 3 0 0 1 -3 -3 V18 a3 3 0 0 1 3 -3 Z" fill="#EFE8DE"/>'
        '<path d="M37 15 V20 a3 3 0 0 0 3 3 H45 Z" fill="#C9BFB1"/>')



def apps(falcon):
    """The first name is the file, the others are links to it."""
    return {
        "valcon-files":
            tile(f'<path d="M15 20 a3 3 0 0 1 3 -3 H26.5 L30.5 21 H46 a3 3 0 0 1 3 3 V32 H15 Z" fill="{AMBER}"/>'
                 f'<path d="M15 28 a2.5 2.5 0 0 1 2.5 -2.5 H46.5 a2.5 2.5 0 0 1 2.5 2.5 V43.5 a3 3 0 0 1 -3 3 H18 a3 3 0 0 1 -3 -3 Z" fill="{WHITE}"/>'),
        "valcon-customize": drawing_tile("palette"),
        "valcon-settings":
            tile(line("M16 25 H48") + line("M16 39 H48") + dot(40, 25, 5) + dot(25, 39, 5)),
        # A large spark and a small one. The falcon is Valcon's own mark and the Start button's, and no application's.
        "valcon-ai": tile(spark(29.5, 34.5, 16.5) + spark(46, 19.5, 7, AMBER)),
        "valcon-store": tile(line("M19.5 26 H44.5 L47 49 H17 Z") + line("M25.5 30.5 V22 a6.5 6.5 0 0 1 13 0 V30.5")
                             + "".join(dot(x, y, 2.7, AMBER) for x in (28, 36) for y in (36, 43.5))),
        "valcon-backup": tile(f'<ellipse cx="32" cy="20.5" rx="14.5" ry="5.5" fill="{AMBER}"/>'
                              + line("M17.5 26.5 V43.5 a14.5 5.5 0 0 0 29 0 V26.5 M17.5 35 a14.5 5.5 0 0 0 29 0")),
        "valcon-signin": tile(line("M14.5 27 a25 25 0 0 1 35 0 M20.5 33.5 a16.5 16.5 0 0 1 23 0 M26.5 40 a8 8 0 0 1 11 0") + dot(32, 46, 3.2, AMBER)),
        "valcon-install": tile(line("M32 16 V37 M23 28.5 L32 37.5 L41 28.5") + line("M17 41 V46 a2 2 0 0 0 2 2 H45 a2 2 0 0 0 2 -2 V41", AMBER)),
        "valcon-editor":
            tile(PAGE + line("M23 28 H36", "#7A7067", 2) + line("M23 34 H32", "#7A7067", 2)
                 + f'<path d="M34 41 L46 29 L50 33 L38 45 L33 46 Z" fill="{AMBER}"/>'),
        "valcon-inspector": tile('<g transform="translate(-2 -1)">'
                                 '<path d="M19 14 H34 L42 22 V31 A11 11 0 0 0 30 47 L30.5 48 H19 a3 3 0 0 1 -3 -3 V17 a3 3 0 0 1 3 -3 Z" fill="#EFE8DE"/>'
                                 '<path d="M34 14 V19 a3 3 0 0 0 3 3 H42 Z" fill="#C9BFB1"/>'
                                 + line("M22 26 H34 M22 32 H29", "#7A7067", 2)
                                 + f'<circle cx="39.5" cy="39.5" r="7" fill="none" stroke="{AMBER}" stroke-width="3"/>' + line("M44.8 44.8 L49.5 49.5", AMBER, 3.5) + "</g>"),
        "valcon-recon": tile(line("M32 32 L19 20 M32 32 L46 22 M32 32 L45 45 M32 32 L19 43", WHITE, 2.5)
                             + dot(19, 20, 4) + dot(46, 22, 4) + dot(45, 45, 4) + dot(19, 43, 4) + dot(32, 32, 7, AMBER)),
        "valcon-bounty": tile(line("M27 24.5 V23 a5 5 0 0 1 10 0 V24.5 M15.5 33 H22 M42 33 H48.5 M18 21 L24 25.5 M46 21 L40 25.5 M18 45.5 L24 41 M46 45.5 L40 41")
                              + '<path d="M24 26 H40 a11 11 0 0 1 2 6 V37 a10 10 0 0 1 -20 0 V32 a11 11 0 0 1 2 -6 Z" fill="#EFE8DE"/>' + line("M32 32 V46", "#A97B45")),
        "valcon-netscan": tile(line("M32 32 m-17 0 a17 17 0 1 1 34 0 a17 17 0 1 1 -34 0", WHITE, 2.5) + line("M32 32 m-9 0 a9 9 0 1 1 18 0 a9 9 0 1 1 -18 0", WHITE, 2)
                               + f'<path d="M32 32 L43 18 A17.8 17.8 0 0 1 49.5 28.5 Z" fill="{AMBER}" fill-opacity=".45"/>' + line("M32 32 L43.5 18.5", AMBER) + dot(24, 38, 2.8, AMBER)),
        "valcon-vault": tile('<path d="M20 14 H42 a4 4 0 0 1 4 4 V46 a4 4 0 0 1 -4 4 H20 a3 3 0 0 1 -3 -3 V17 a3 3 0 0 1 3 -3 Z" fill="#EFE8DE"/>' + bar(17, 14, 5, 36, "#C9BFB1", 2)
                             + line("M29.5 31 V27 a4.5 4.5 0 0 1 9 0 V31", "#A97B45", 2.8) + bar(26, 30, 16, 12, AMBER, 2.5) + dot(34, 35.2, 1.8, "#14100A") + bar(33.1, 35.4, 1.8, 3.6, "#14100A", .9)),
        "valcon-camera": tile('<path d="M18 22 H24 L27 17.5 H37 L40 22 H46 a4 4 0 0 1 4 4 V42 a4 4 0 0 1 -4 4 H18 a4 4 0 0 1 -4 -4 V26 a4 4 0 0 1 4 -4 Z" fill="#EFE8DE"/>'
                              + f'<circle cx="32" cy="33.5" r="7" fill="#292522" stroke="{AMBER}" stroke-width="3"/>' + dot(44.5, 27, 1.7, "#7A7067")),
        "valcon-monitor": tile(line("M18.5 43 A17 17 0 1 1 45.5 43", WHITE, 3.5) + line("M32 33 L41 23.5", AMBER, 3.5) + dot(32, 33, 4, AMBER)
                               + line("M26 45 H38", WHITE, 2.5)),
        "valcon-storage": tile(line("M25.5 25 V14.5 H38.5 V25") + dot(29.5, 20, 1.6, AMBER) + dot(34.5, 20, 1.6, AMBER)
                               + '<path d="M19.5 25 H44.5 V46 a4 4 0 0 1 -4 4 H23.5 a4 4 0 0 1 -4 -4 Z" fill="#EFE8DE"/>' + bar(26, 40, 12, 4, AMBER, 2)),
        "valcon-client": tile(line("M17.5 23.5 H46.5 a3 3 0 0 1 3 3 V44.5 a3 3 0 0 1 -3 3 H17.5 a3 3 0 0 1 -3 -3 V26.5 a3 3 0 0 1 3 -3 Z M25.5 23.5 V19.5 a3 3 0 0 1 3 -3 H35.5 a3 3 0 0 1 3 3 V23.5")
                              + line("M14.5 33.5 H27 M37 33.5 H49.5", WHITE, 2.5) + bar(27.5, 30, 9, 7.5, AMBER, 2)),
        "valcon-privacy": tile(line("M13.5 32 C19 23.5 25 19.5 32 19.5 C39 19.5 45 23.5 50.5 32 C45 40.5 39 44.5 32 44.5 C25 44.5 19 40.5 13.5 32 Z") + dot(32, 32, 5.5)
                               + line("M19 47.5 L45 16.5", AMBER, 3.5)),
        "valcon-private-browser": tile(line("M17 17 H47 a3 3 0 0 1 3 3 V44 a3 3 0 0 1 -3 3 H17 a3 3 0 0 1 -3 -3 V20 a3 3 0 0 1 3 -3 Z M14 25.5 H50", WHITE, 2.8)
                                       + dot(19.5, 21.3, 1.4) + dot(24.3, 21.3, 1.4)
                                       + line("M22 36.5 C25.5 31.5 28.5 30 32 30 C35.5 30 38.5 31.5 42 36.5 C38.5 41.5 35.5 43 32 43 C28.5 43 25.5 41.5 22 36.5 Z", AMBER, 2.5) + dot(32, 36.5, 2.6, AMBER)),
        "valcon-welcome": tile(line("M32 32 m-17 0 a17 17 0 1 1 34 0 a17 17 0 1 1 -34 0")
                               + f'<path d="M41 23 L35.4 35.4 L28.6 28.6 Z" fill="{AMBER}" stroke="{AMBER}" stroke-width="1.5" stroke-linejoin="round"/>'
                               '<path d="M23 41 L28.6 28.6 L35.4 35.4 Z" fill="#EFE8DE" stroke="#EFE8DE" stroke-width="1.5" stroke-linejoin="round"/>'),
        "valcon-rescue": tile(line("M46.5 27 A15.5 15.5 0 0 0 18.5 24 M17.5 37 A15.5 15.5 0 0 0 45.5 40") + line("M18 15.5 V24.5 H27 M46 48.5 V39.5 H37", AMBER)),
    }
