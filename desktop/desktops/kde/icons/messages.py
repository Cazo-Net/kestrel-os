"""The large icons of message boxes: a filled shape in the color of the message, with a white or dark sign."""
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
    "dialog-password": '<circle cx="32" cy="32" r="25" fill="#303744"/>' + mark("key", 32, 32, 34, "#F2F4F7", 1, 2),
    "security-high": shield("PositiveText", "M23.5 32 L29.5 38 L40.5 26"),
    "security-medium": shield("NeutralText", "M32 21 V33 M32 42.4 V42.5", DARK),
    "security-low": shield("NegativeText", "M25.5 24.5 L38.5 37.5 M38.5 24.5 L25.5 37.5"),
}
