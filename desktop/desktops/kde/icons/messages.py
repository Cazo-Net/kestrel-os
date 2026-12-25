"""Signs in color: the large icons of message boxes, and the emblems that lie on the corner of another icon."""
from glyphs import SHIELD, mark


def sign(d, color="#FFFFFF"):
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'


def disc(role, d, color="#FFFFFF"):
    return f'<circle class="ColorScheme-{role}" cx="32" cy="32" r="25" fill="currentColor"/>' + sign(d, color)


def shield(role, d, color="#FFFFFF"):
    return (f'<g transform="translate(-1 -1) scale(3)"><path class="ColorScheme-{role}" d="{SHIELD}" fill="currentColor" stroke="currentColor" '
            f'stroke-width="1.5" stroke-linejoin="round"/></g>' + sign(d, color))


DARK = "#1B1206"
MESSAGES = {
    "dialog-error": disc("NegativeText", "M23.5 23.5 L40.5 40.5 M40.5 23.5 L23.5 40.5"),
    "dialog-warning": '<path class="ColorScheme-NeutralText" d="M32 11 L56 53 H8 Z" fill="currentColor" stroke="currentColor" stroke-width="6" '
                      'stroke-linejoin="round"/>' + sign("M32 25 V37 M32 46.9 V47", DARK),
    "dialog-information": disc("Highlight", "M32 30 V44 M32 20.4 V20.5", DARK),
    "dialog-question": disc("Highlight", "M25.5 26 a6.6 6.6 0 1 1 9.9 5.6 C33 33 32 34.5 32 37 M32 45.4 V45.5", DARK),
    "dialog-positive": disc("PositiveText", "M21.5 33 L29 40.5 L43 25"),
    "dialog-password": '<circle cx="32" cy="32" r="25" fill="#3A342F"/>' + mark("key", 32, 32, 34, "#EFE8DE", 1, 2),
    "security-high": shield("PositiveText", "M23.5 32 L29.5 38 L40.5 26"),
    "security-medium": shield("NeutralText", "M32 21 V33 M32 42.4 V42.5", DARK),
    "security-low": shield("NegativeText", "M25.5 24.5 L38.5 37.5 M38.5 24.5 L25.5 37.5"),
}


def emblem(role, d, color="#FFFFFF", solid=""):
    """A disc of 16 units. The dark edge keeps it apart from the icon below."""
    fill = f'class="ColorScheme-{role}" fill="currentColor"' if role else 'fill="#4F4740"'
    return (f'<circle cx="8" cy="8" r="8" fill="#14110E"/><circle cx="8" cy="8" r="7" {fill}/><path d="{solid}" fill="{color}"/>'
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/>')


LOCK = "M4.6 7.4 H11.4 V11 a.8 .8 0 0 1 -.8 .8 H5.4 a.8 .8 0 0 1 -.8 -.8 Z"
CHECK, CROSS, EXCLAIM = "M4.9 8.3 L7.1 10.5 L11.1 5.9", "M5.7 5.7 L10.3 10.3 M10.3 5.7 L5.7 10.3", "M8 4.5 V8.4 M8 11.3 V11.4"
EMBLEMS = {
    "emblem-symbolic-link": emblem(None, "M5.4 10.6 L10.4 5.6 M6.4 5.3 H10.7 V9.6"),
    "emblem-locked emblem-readonly emblem-encrypted-locked": emblem(None, "M6 7.4 V6.1 a2 2 0 0 1 4 0 V7.4", solid=LOCK),
    "emblem-unlocked emblem-encrypted-unlocked": emblem(None, "M6 7.4 V5.6 a2 2 0 0 1 3.9 -.6", solid=LOCK),
    "emblem-favorite": emblem(None, "", "#F7B24D", "M8 3.4 L9.4 6.4 L12.6 6.8 L10.2 9 L10.8 12.2 L8 10.6 L5.2 12.2 L5.8 9 L3.4 6.8 L6.6 6.4 Z"),
    "emblem-shared": emblem(None, "M5.8 8 L10 5.6 M5.8 8 L10 10.4", solid="M4 8 a1.8 1.8 0 1 0 3.6 0 a1.8 1.8 0 1 0 -3.6 0 "
                            "M8.4 5.4 a1.8 1.8 0 1 0 3.6 0 a1.8 1.8 0 1 0 -3.6 0 M8.4 10.6 a1.8 1.8 0 1 0 3.6 0 a1.8 1.8 0 1 0 -3.6 0"),
    "emblem-unmounted": emblem(None, "M5.4 8 H10.6"),
    "emblem-success emblem-checked emblem-mounted checkmark vcs-normal": emblem("PositiveText", CHECK),
    "emblem-added vcs-added": emblem("PositiveText", "M8 4.9 V11.1 M4.9 8 H11.1"),
    "emblem-remove vcs-removed": emblem("NegativeText", "M4.9 8 H11.1"),
    "emblem-error emblem-unavailable": emblem("NegativeText", CROSS),
    "vcs-conflicting": emblem("NegativeText", EXCLAIM),
    "emblem-warning emblem-important": emblem("NeutralText", EXCLAIM, DARK),
    "emblem-pause": emblem("NeutralText", "M6.2 5.4 V10.6 M9.8 5.4 V10.6", DARK),
    "vcs-locally-modified": emblem("NeutralText", "M5 11 L5.3 9.2 L9.7 4.8 L11.2 6.3 L6.8 10.7 Z", DARK),
    "vcs-locally-modified-unstaged": emblem("NeutralText", "M8 5.4 a2.6 2.6 0 1 0 .01 0 Z", DARK),
    "emblem-information": emblem("Highlight", "M8 7.7 V11.4 M8 4.7 V4.8", DARK),
    "emblem-question": emblem("Highlight", "M6.2 6.3 a1.8 1.8 0 1 1 2.7 1.6 C8.3 8.3 8 8.5 8 9.1 M8 11.5 V11.6", DARK),
    "vcs-update-required": emblem("Highlight", "M8 4.8 V10.9 M5.3 8.4 L8 11.1 L10.7 8.4", DARK),
}
