"""Folders and files: one shape each, with a mark from glyphs.py that tells them apart."""
from glyphs import mark

# Breeze's names. KDE replaces the colors in this style by those of the active theme.
SCHEME = ('<style id="current-color-scheme" type="text/css">.ColorScheme-Text { color:#E6EAF0; } .ColorScheme-Background { color:#0C0E11; } '
          '.ColorScheme-Highlight { color:#F7931E; } .ColorScheme-NegativeText { color:#E5534B; } .ColorScheme-NeutralText { color:#F0B429; } '
          '.ColorScheme-PositiveText { color:#4DAE6E; }</style>')
ACCENT, GROUND, TEXT = ('class="ColorScheme-Highlight"', 'class="ColorScheme-Background"', 'class="ColorScheme-Text"')


def fade(name, top, bottom, *stops, paint=None):
    """A gradient from top to bottom, in pixels. A stop is its place, its color and how much of it is seen.

    With paint, "currentColor" is that color. A gradient takes it only from an element around it.
    """
    steps = "".join(f'<stop offset="{at}" stop-color="{color}" stop-opacity="{part}"/>' for at, color, part in stops)
    drawing = f'<linearGradient id="{name}" gradientUnits="userSpaceOnUse" x1="0" y1="{top}" x2="0" y2="{bottom}">{steps}</linearGradient>'
    return f"<g {paint}>{drawing}</g>" if paint else drawing


BACK = "M6 16 Q6 11 11 11 H22.4 Q24.6 11 26.1 12.6 L30.2 17 H53 Q58 17 58 22 V44 H6 Z"
FRONT = "M5 27.5 Q5 23 9.5 23 H54.5 Q59 23 59 27.5 V42.2 Q59 44.2 57.6 45.6 L50.6 52.6 Q49.2 54 47.2 54 H10 Q5 54 5 49 Z"


def folder(glyph=None, color=None):
    """A folder of dark glass with light in it, in the accent color of the theme or in a color of its own.

    One corner is cut, as on the tiles of the applications.
    """
    paint = f'color="{color}"' if color else ACCENT
    return (SCHEME
            + fade("back", 11, 44, (0, "#FFF", .30), (.3, "#FFF", 0), (.36, "#000", 0), (1, "#000", .4))
            + fade("inside", 15, 24, (0, "#FFF", 0), (1, "#FFF", .62))
            + fade("front", 23, 54, (0, "currentColor", .46), (.45, "currentColor", .2), (1, "currentColor", .07), paint=paint)
            + fade("edge", 23, 54, (0, "#FFF", .6), (.12, "#FFF", .12), (1, "#000", .3))
            + f'<path {paint} d="{BACK}" fill="currentColor"/><path d="{BACK}" fill="url(#back)"/>'
            f'<path d="M7 16 H57 V24 H7 Z" fill="url(#inside)"/>'
            f'<path {GROUND} d="{FRONT}" fill="currentColor"/><path d="{FRONT}" fill="url(#front)"/>'
            f'<path {paint} d="{FRONT}" fill="none" stroke="currentColor" stroke-width="1.5"/>'
            f'<path d="{FRONT}" fill="none" stroke="url(#edge)" stroke-width="1.5"/>'
            + (mark(glyph, 32, 38.5, 20, "currentColor", 1, 1.9).replace("<path", f"<path {paint}")
               + mark(glyph, 32, 38.5, 20, "currentColor", .3, 1.9).replace("<path", f"<path {TEXT}") if glyph else ""))


FOLDERS = {
    None: "folder inode-directory stock_folder folder-open",
    "screen": "user-desktop folder-desktop desktop",
    "house": "user-home folder-home",
    "lines": "folder-documents folder-text folder-txt",
    "download": "folder-download folder-downloads",
    "music": "folder-music folder-sound library-music folder-podcast",
    "image": "folder-pictures folder-picture folder-images folder-image",
    "film": "folder-videos folder-video",
    "page": "folder-templates",
    "people": "folder-publicshare folder-public folder-image-people",
    "globe": "folder-remote folder-network folder-html folder_html",
    "share": "network-workgroup network-server",
    "cloud": "folder-cloud folder-dropbox folder-gdrive folder-onedrive folder-owncloud",
    "lock": "folder-locked folder-encrypted certificate-server",
    "key": "folder-decrypted folder-unlocked folder-sign",
    "star": "folder-favorites favorites",
    "bookmark": "folder-bookmark",
    "clock": "folder-recent folder-temp",
    "code": "folder-development folder-java",
    "prompt": "folder-script folder-build",
    "branch": "folder-git",
    "alert": "folder-important folder-crash",
    "shield": "folder-root",
    "mail": "folder-mail",
    "pen": "folder-notes folder-drawing",
    "gamepad": "folder-games",
    "trash": "folder-trash",
    "book": "folder-book folder-library folder-comic",
    "database": "folder-database",
    "printer": "folder-print",
    "package": "folder-deb folder-rpm folder-flatpak folder-snap folder-appimage folder-extension",
    "archive": "folder-tar",
    "table": "folder-table folder-calculate",
    "chart": "folder-chart",
    "slides": "folder-presentation",
    "pulse": "folder-log",
    "activities": "folder-activities",
    "brush": "folder-paint folder-design",
    "stack": "folder-docker",
}


BIN = "M14 24 H50 V44.6 Q50 46.6 48.6 48 L40 56.6 Q38.6 58 36.6 58 H19 Q14 58 14 53 Z"


def trash(full):
    """The bin, with paper sticking out when there is something in it."""
    paper = ('<path d="M20 30 V9.5 Q20 8 21.5 8 H33 L38 13 V30 Z" fill="#CFD5DE"/><path d="M33 8 L38 13 H33 Z" fill="#8A93A2"/>'
             f'<path {ACCENT} d="M34 30 V18.5 Q34 17 35.5 17 H43.5 Q45 17 45 18.5 V30 Z" fill="currentColor"/>' if full else
             f'<path {TEXT} d="M25 14 V11 Q25 8.5 27.5 8.5 H36.5 Q39 8.5 39 11 V14" fill="none" stroke="currentColor" stroke-opacity=".7" stroke-width="2.6"/>'
             f'<path {TEXT} d="M12.5 14 H51.5 Q53 14 53 15.5 V18.5 Q53 20 51.5 20 H12.5 Q11 20 11 18.5 V15.5 Q11 14 12.5 14 Z" fill="currentColor" fill-opacity=".7"/>')
    return (SCHEME + fade("front", 24, 58, (0, "#FFF", .3), (1, "#FFF", .07))
            + paper + f'<path {GROUND} d="{BIN}" fill="currentColor"/><path d="{BIN}" fill="url(#front)"/>'
            f'<path {TEXT} d="{BIN}" fill="none" stroke="currentColor" stroke-opacity=".62" stroke-width="1.5"/>'
            f'<path {TEXT} d="M24 32 V49 M32 32 V49 M40 32 V46" fill="none" stroke="currentColor" stroke-opacity=".62" stroke-width="2.6" stroke-linecap="round"/>')


# The colors a person can give a folder in the file manager.
TINTS = {"black": "#5A6474", "grey": "#8A93A2", "blue": "#4C8DE8", "cyan": "#35B4C4", "green": "#4DAE6E", "yellow": "#EDB92E",
         "orange": "#F0802B", "red": "#DE5252", "magenta": "#C95AA8", "violet": "#8D6AE0", "brown": "#9A6B45"}

PAGE = "M13.75 11.75 Q13.75 6.75 18.75 6.75 H37.5 L50.25 19.5 V52.25 Q50.25 57.25 45.25 57.25 H18.75 Q13.75 57.25 13.75 52.25 Z"
FOLD = "M37.5 6.2 L50.8 19.5 H41.5 Q37.5 19.5 37.5 15.5 Z"


def file(glyph, color):
    """A dark page, lit in the color of what is in it. Its folded corner has that color."""
    return (SCHEME + fade("sheet", 6, 58, (0, "#FFF", .17), (1, "#FFF", .05))
            + fade("edge", 6, 58, (0, "currentColor", .46), (.4, "currentColor", .24), (1, "currentColor", .16), paint=TEXT)
            + fade("fold", 6, 20, (0, "#FFF", .32), (1, "#FFF", 0))
            + f'<radialGradient id="glow" gradientUnits="userSpaceOnUse" cx="32" cy="38" r="23"><stop offset="0" stop-color="{color}" stop-opacity=".30"/>'
            f'<stop offset="1" stop-color="{color}" stop-opacity="0"/></radialGradient>'
            f'<path {GROUND} d="{PAGE}" fill="currentColor"/><path d="{PAGE}" fill="url(#sheet)"/>'
            + (f'<path d="{PAGE}" fill="url(#glow)"/>' if glyph else "")
            + f'<path d="{PAGE}" fill="none" stroke="url(#edge)" stroke-width="1.5"/>'
            f'<path d="{FOLD}" fill="{color}"/><path d="{FOLD}" fill="url(#fold)"/>'
            + (mark(glyph, 32, 38, 26, color, 1, 2) if glyph else ""))


# What a file is: its mark, the color of the mark, and a pattern for the names of its icons.
# The first pattern that fits decides. link-file-icons uses them on the names Breeze has.
INK, AMBER, BLUE, GREEN, RED, VIOLET, TEAL = "#9AA3AE", "#F0912B", "#5C9BF0", "#4FB87A", "#EA6868", "#A086EE", "#3BB2C3"
# Small icons have no page behind them, so these colors must work on light and on dark.
BRIGHT = {INK: None, AMBER: "#E8891C", BLUE: "#4C8DE8", GREEN: "#45A870", RED: "#E05A5A", VIOLET: "#9475E6", TEAL: "#2FA3B3"}
FILES = {
    "empty": (None, INK, r"zerosize"),
    "certificate": ("shield", GREEN, r"certificate|pkcs|pkix|x509|pem-key"),
    "key": ("key", AMBER, r"pgp|encrypted|keygroup|keystore|kwallet|vpn"),
    "capture": ("pulse", TEAL, r"pcap"),
    "database": ("database", TEAL, r"sql|database|access|kexi"),
    "machine": ("stack", BLUE, r"virtualbox-(vbox|ov)|\bovf|\bova"),
    "package": ("package", AMBER, r"package|appimage|flatpak|snap\b|x-deb|rpm|xpinstall|extension|x-jar|java-archive"),
    "disc": ("disc", INK, r"\biso|cd-image|disk|squashfs|ms-wim|-cue|cda$|k3b|\befi|virtualbox|blockdevice|x-content|media-floppy"),
    "book": ("book", RED, r"pdf|postscript|djvu|dvi|epub|mobi|comic|fictionbook|fb2|chm|winhlp|viewps"),
    "archive": ("archive", AMBER, r"zip|compress|\b(us)?tar|zstd|lz4|lzma|\brar|7z|-ace|-arc|-arj|-ar$|archive|cpio|lha$|lzop|tzo|zoo|\bxz|macbinary|binhex"),
    "font": ("font", INK, r"font"),
    "message": ("mail", BLUE, r"^message|^multipart|msoutlook|ms-tnef|mail|mbox"),
    "calendar": ("calendar", RED, r"calendar"),
    "contact": ("person", BLUE, r"vcard|contact|address-book|ldif"),
    "table": ("table", GREEN, r"spreadsheet|excel|csv|tab-separated|calc|gnumeric|quattro|\.xl[st]|siag"),
    "slides": ("slides", AMBER, r"presentation|powerpoint|impress|office\.(pp|po)"),
    "drawing": ("shapes", VIOLET, r"draw|graphics|visio|xfig|dwg|dgn|x-dia-|svg|wmf|emf|illustrator|kontour|tgif|sif$"),
    "formula": ("formula", INK, r"formula|math|labplot"),
    "chart": ("chart", GREEN, r"chart"),
    "document": ("lines", BLUE, r"document|word|writer|rtf|abiword|odf|oasis|libreoffice|lyx|publisher|onenote|scribus|mswrite|office\.do"),
    "model": ("package", VIOLET, r"^model|blender"),
    "image": ("image", VIOLET, r"^image|krita|qpicture"),
    "audio": ("music", RED, r"^audio|podcast|audacity|midi|mpegurl|-ram$"),
    "video": ("film", RED, r"^video|ms-asf|flash|realmedia|quicktime|kdenlive|mplayer|^uri-|subrip|srt|sami|vtt|microdvd|mpsub|ssa$|subviewer|n-ogg"),
    "web": ("globe", BLUE, r"html|rss|atom|css|mswinurl"),
    "link": ("link", INK, r"shortcut|desktop$|directory$|symlink|symbolic-link|fifo|socket"),
    "transfer": ("download", INK, r"torrent|nzb|partial|getlist"),
    "data": ("braces", TEAL, r"json|cbor|xml|xsl|xsd|yaml|toml|relaxng|rdf|opml|dtd|sgml|schema|wml|glade|designer|resource"),
    "script": ("prompt", GREEN, r"shellscript|powershell|fishscript|nuscript|x-bat|x-csh|executable|awk|perl|msdownload|dosexec|wasm|troff-man|"
                                r"x-core|sharedlib|x-object|bytecode|class-file"),
    "difference": ("difference", GREEN, r"patch|diff"),
    "log": ("pulse", INK, r"-log$|changelog|crash|apport"),
    "code": ("code", AMBER, r"^text-x-(?!generic|plain|readme|authors|copying|credits|install|nfo|hex)|script|python|php|ruby|rust|java|"
                            r"csharp|dockerfile|x-m4|kcsrc|qml|gettext|linguist|translation|xliff"),
    "binary": ("binary", INK, r"octet-stream|hex|firmware|rom$|pak$|-it87|rdata"),
    "game": ("gamepad", VIOLET, r"game|godot"),
    "discarded": ("trash", INK, r"trash|temporary"),
    "text": ("lines", INK, r"^text|readme|copying|authors"),
    "unknown": ("question", INK, r"."),
}
