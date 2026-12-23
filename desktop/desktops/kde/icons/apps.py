"""The icons of applications, on a grid of 64: a dark tile with one drawing in white and amber."""
from glyphs import mark

AMBER, WHITE = "#F7931E", "#F2F4F7"


def line(d, color=WHITE, width=3):
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/>'


def dot(x, y, r, color=WHITE):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>'


def bar(x, y, w, h, color=WHITE, r=1.5):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{color}"/>'


def tile(glyph):
    """A round tile, lit from above."""
    return ('<defs><linearGradient id="t" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3A404B"/><stop offset="1" stop-color="#262B34"/></linearGradient></defs>'
            '<rect x="6.75" y="6.75" width="50.5" height="50.5" rx="10.25" fill="url(#t)" stroke="#FFFFFF" stroke-opacity=".14" stroke-width="1.5"/>'
            + glyph)


def drawing_tile(name, color=WHITE):
    return tile(mark(name, 32, 32, 35, color, 1, 1.8))


PAGE = ('<path d="M20 15 H37 L45 23 V46 a3 3 0 0 1 -3 3 H20 a3 3 0 0 1 -3 -3 V18 a3 3 0 0 1 3 -3 Z" fill="#F2F4F7"/>'
        '<path d="M37 15 V20 a3 3 0 0 0 3 3 H45 Z" fill="#B9C0CC"/>')



def apps(falcon):
    """The first name is the file, the others are links to it."""
    return {
        "utilities-terminal org.kde.konsole konsole terminal": tile(line("M18 23 L27 32 L18 41") + line("M32 42 H46", AMBER)),
        "system-file-manager valcon-files org.kde.dolphin file-manager":
            '<defs><linearGradient id="b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F08A24"/><stop offset="1" stop-color="#D96F12"/></linearGradient>'
            '<linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FBC07A"/><stop offset="1" stop-color="#EFA04C"/></linearGradient></defs>'
            '<path d="M6 16 a5 5 0 0 1 5 -5 H23 a5 5 0 0 1 3.6 1.5 L30 16 H53 a5 5 0 0 1 5 5 V40 H6 Z" fill="url(#b)"/>' + bar(9, 20, 46, 14, "#FFFFFF", 2)
            + '<path d="M6 29 a4 4 0 0 1 4 -4 H54 a4 4 0 0 1 4 4 V48 a5 5 0 0 1 -5 5 H11 a5 5 0 0 1 -5 -5 Z" fill="url(#f)"/>',
        "systemsettings preferences-system org.kde.systemsettings":
            tile(line("M16 25 H48") + line("M16 39 H48") + dot(40, 25, 5) + dot(25, 39, 5)),
        "valcon-ai":
            '<circle cx="32" cy="32" r="27.25" fill="#20242C" stroke="#FFFFFF" stroke-opacity=".16" stroke-width="1.5"/>'
            f'<g transform="translate(13 15.5) scale(.042)">{falcon}</g>',
        "valcon-install": tile(line("M32 16 V37 M23 28.5 L32 37.5 L41 28.5") + line("M17 41 V46 a2 2 0 0 0 2 2 H45 a2 2 0 0 0 2 -2 V41", AMBER)),
        "accessories-text-editor valcon-editor org.kde.kate kate org.kde.kwrite kwrite":
            tile(PAGE + line("M23 28 H36", "#5A6474", 2) + line("M23 34 H32", "#5A6474", 2)
                 + f'<path d="M34 41 L46 29 L50 33 L38 45 L33 46 Z" fill="{AMBER}"/>'),
        "okular org.kde.okular": tile(PAGE + bar(22, 28, 18, 3, AMBER) + bar(22, 34, 18, 2.5, "#8A93A2") + bar(22, 39, 12, 2.5, "#8A93A2")),
        "gwenview org.kde.gwenview":
            tile('<rect x="14" y="17" width="36" height="30" rx="4" fill="#F2F4F7"/>'
                 '<path d="M17 44 L27 30 L34 38 L39 33 L47 44 Z" fill="#2B4A6F"/>' + dot(39, 25, 4, AMBER)),
        "ark org.kde.ark":
            tile(f'<rect x="15" y="17" width="34" height="11" rx="2.5" fill="{AMBER}"/>'
                 '<path d="M17 30 H47 V45 a3 3 0 0 1 -3 3 H20 a3 3 0 0 1 -3 -3 Z" fill="#F2F4F7"/>' + bar(27, 34, 10, 4, "#5A6474", 2)),
        "spectacle org.kde.spectacle":
            tile(line("M16 25 V19 a3 3 0 0 1 3 -3 H25 M39 16 H45 a3 3 0 0 1 3 3 V25 M48 39 V45 a3 3 0 0 1 -3 3 H39 M25 48 H19 a3 3 0 0 1 -3 -3 V39")
                 + f'<circle cx="32" cy="32" r="7" fill="none" stroke="{AMBER}" stroke-width="3"/>'),
        "utilities-system-monitor org.kde.plasma-systemmonitor ksysguardd":
            tile(line("M14 34 H22 L27 20 L34 46 L39 30 L42 34 H50", AMBER)),
        "hwinfo org.kde.kinfocenter kinfocenter":
            tile('<rect x="21" y="21" width="22" height="22" rx="4" fill="none" stroke="#F2F4F7" stroke-width="3"/>'
                 + line("M27 15 V18 M37 15 V18 M27 46 V49 M37 46 V49 M15 27 H18 M15 37 H18 M46 27 H49 M46 37 H49", WHITE, 2.5)
                 + bar(28, 28, 8, 8, AMBER)),
        "accessories-calculator org.kde.kcalc kcalc":
            tile('<rect x="18.5" y="13.5" width="27" height="37" rx="4" fill="#F2F4F7"/>' + bar(22.5, 17.5, 19, 9, AMBER, 2)
                 + "".join(bar(22.5 + 7 * (i % 3), 30.5 + 6 * (i // 3), 5, 4, "#5A6474", 1) for i in range(9))),
        "haruna org.kde.haruna":
            tile('<rect x="13.5" y="18" width="37" height="28" rx="4" fill="#F2F4F7"/>'
                 f'<path d="M28 25.5 L39 32 L28 38.5 Z" fill="{AMBER}" stroke="{AMBER}" stroke-width="2.5" stroke-linejoin="round"/>'),
        "partitionmanager org.kde.partitionmanager":
            tile('<path d="M30.5 17 A16.5 16.5 0 1 0 47 33.5 H30.5 Z" fill="#F2F4F7"/>'
                 f'<path d="M34.5 13 A16.5 16.5 0 0 1 51 29.5 H34.5 Z" fill="{AMBER}"/>'),
        "skanpage org.kde.skanpage": tile(PAGE + line("M12.5 34 H49.5", AMBER, 3.5)),
        "preferences-desktop-emoticons org.kde.plasma.emojier":
            tile(line("M32 32 m-17 0 a17 17 0 1 1 34 0 a17 17 0 1 1 -34 0") + dot(25.5, 27.5, 2.6) + dot(38.5, 27.5, 2.6) + line("M23 36.5 a10.5 10.5 0 0 0 18 0", AMBER)),
        "gvim vim": tile(line("M17 21 H37 M17 32 H26 M17 43 H33", "#B9C0CC") + bar(30, 26, 7, 12, AMBER, 1)),
        # Valcon's own apps.
        "valcon-inspector": tile('<g transform="translate(-2 -1)">'
                                 '<path d="M19 14 H34 L42 22 V31 A11 11 0 0 0 30 47 L30.5 48 H19 a3 3 0 0 1 -3 -3 V17 a3 3 0 0 1 3 -3 Z" fill="#F2F4F7"/>'
                                 '<path d="M34 14 V19 a3 3 0 0 0 3 3 H42 Z" fill="#B9C0CC"/>'
                                 + line("M22 26 H34 M22 32 H29", "#5A6474", 2)
                                 + f'<circle cx="39.5" cy="39.5" r="7" fill="none" stroke="{AMBER}" stroke-width="3"/>' + line("M44.8 44.8 L49.5 49.5", AMBER, 3.5) + "</g>"),
        "valcon-recon": tile(line("M32 32 L19 20 M32 32 L46 22 M32 32 L45 45 M32 32 L19 43", WHITE, 2.5)
                             + dot(19, 20, 4) + dot(46, 22, 4) + dot(45, 45, 4) + dot(19, 43, 4) + dot(32, 32, 7, AMBER)),
        "valcon-bounty": tile(line("M27 24.5 V23 a5 5 0 0 1 10 0 V24.5 M15.5 33 H22 M42 33 H48.5 M18 21 L24 25.5 M46 21 L40 25.5 M18 45.5 L24 41 M46 45.5 L40 41")
                              + '<path d="M24 26 H40 a11 11 0 0 1 2 6 V37 a10 10 0 0 1 -20 0 V32 a11 11 0 0 1 2 -6 Z" fill="#F2F4F7"/>' + line("M32 32 V46", "#C96F08")),
        "valcon-netscan": tile(line("M32 32 m-17 0 a17 17 0 1 1 34 0 a17 17 0 1 1 -34 0", WHITE, 2.5) + line("M32 32 m-9 0 a9 9 0 1 1 18 0 a9 9 0 1 1 -18 0", WHITE, 2)
                               + f'<path d="M32 32 L43 18 A17.8 17.8 0 0 1 49.5 28.5 Z" fill="{AMBER}" fill-opacity=".45"/>' + line("M32 32 L43.5 18.5", AMBER) + dot(24, 38, 2.8, AMBER)),
        "valcon-vault": tile('<path d="M20 14 H42 a4 4 0 0 1 4 4 V46 a4 4 0 0 1 -4 4 H20 a3 3 0 0 1 -3 -3 V17 a3 3 0 0 1 3 -3 Z" fill="#F2F4F7"/>' + bar(17, 14, 5, 36, "#B9C0CC", 2)
                             + line("M29.5 31 V27 a4.5 4.5 0 0 1 9 0 V31", "#C96F08", 2.8) + bar(26, 30, 16, 12, AMBER, 2.5) + dot(34, 35.2, 1.8, "#14100A") + bar(33.1, 35.4, 1.8, 3.6, "#14100A", .9)),
        "valcon-camera": tile('<path d="M18 22 H24 L27 17.5 H37 L40 22 H46 a4 4 0 0 1 4 4 V42 a4 4 0 0 1 -4 4 H18 a4 4 0 0 1 -4 -4 V26 a4 4 0 0 1 4 -4 Z" fill="#F2F4F7"/>'
                              + f'<circle cx="32" cy="33.5" r="7" fill="#2B303A" stroke="{AMBER}" stroke-width="3"/>' + dot(44.5, 27, 1.7, "#5A6474")),
        "valcon-monitor": tile(line("M18.5 43 A17 17 0 1 1 45.5 43", WHITE, 3.5) + line("M32 33 L41 23.5", AMBER, 3.5) + dot(32, 33, 4, AMBER)
                               + line("M26 45 H38", WHITE, 2.5)),
        "valcon-storage": tile(line("M25.5 25 V14.5 H38.5 V25") + '<path d="M19.5 25 H44.5 V46 a4 4 0 0 1 -4 4 H23.5 a4 4 0 0 1 -4 -4 Z" fill="#F2F4F7"/>'
                               + line("M28 36 V33.5 a4 4 0 0 1 8 0 V36", "#C96F08", 2.6) + bar(25, 35.5, 14, 10, AMBER, 2)),
        "valcon-welcome": tile(line("M32 32 m-17 0 a17 17 0 1 1 34 0 a17 17 0 1 1 -34 0")
                               + f'<path d="M41 23 L35.4 35.4 L28.6 28.6 Z" fill="{AMBER}" stroke="{AMBER}" stroke-width="1.5" stroke-linejoin="round"/>'
                               '<path d="M23 41 L28.6 28.6 L35.4 35.4 Z" fill="#F2F4F7" stroke="#F2F4F7" stroke-width="1.5" stroke-linejoin="round"/>'),
        "valcon-rescue": tile(line("M46.5 27 A15.5 15.5 0 0 0 18.5 24 M17.5 37 A15.5 15.5 0 0 0 45.5 40") + line("M18 15.5 V24.5 H27 M46 48.5 V39.5 H37", AMBER)),
        "kmenuedit": tile("".join(bar(17 + 11 * (i % 3), 17 + 11 * (i // 3), 8, 8, AMBER if i == 4 else WHITE, 2) for i in range(9))),
    }
