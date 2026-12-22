"""Folders and files: one shape each, with a mark from glyphs.py that tells them apart."""
from glyphs import mark

# Breeze's names. KDE replaces the colors in this style by those of the active theme.
SCHEME = ('<style id="current-color-scheme" type="text/css">.ColorScheme-Text { color:#E6EAF0; } .ColorScheme-Highlight { color:#F7931E; } '
          '.ColorScheme-NegativeText { color:#E5534B; } .ColorScheme-NeutralText { color:#F0B429; } '
          '.ColorScheme-PositiveText { color:#4DAE6E; }</style>')


SHEET = "#14181D"
TAB = "M6 11 H24.5 L30.5 17 H58 V22 H6 Z"
BODY = "M7 21 H57 V42.5 L47.5 52 H7 Z"


def folder(glyph=None, color=None):
    """A dark folder with its edge in the accent color of the theme, or in a color of its own.

    One corner is cut, as on the tiles of the applications.
    """
    paint = f'color="{color}"' if color else 'class="ColorScheme-Highlight"'
    return (SCHEME + f'<path d="{BODY}" fill="{SHEET}"/><path {paint} d="{BODY}" fill="none" stroke="currentColor" stroke-width="2"/>'
            f'<path {paint} d="{TAB}" fill="currentColor"/>'
            + (mark(glyph, 31, 36.5, 20, "currentColor", 1, 1.9).replace("<path", f"<path {paint}") if glyph else ""))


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


def trash(full):
    """The bin, with paper sticking out when there is something in it."""
    paper = ('<path d="M20 30 V9 H33 L38 14 V30 Z" fill="#CFD5DE"/><path d="M33 9 L38 14 H33 Z" fill="#8A93A2"/>'
             '<path class="ColorScheme-Highlight" d="M34 30 V17 H45 V30 Z" fill="currentColor"/>' if full else
             '<path d="M25 14 V9 H39 V14" fill="none" stroke="#AEB6C4" stroke-width="3"/><path d="M11 14 H53 V20 H11 Z" fill="#AEB6C4"/>')
    return (SCHEME + paper + f'<path d="M15 25 H49 V46 L38 57 H15 Z" fill="{SHEET}" stroke="#AEB6C4" stroke-width="2"/>'
            '<path d="M24 32 V49 M32 32 V49 M40 32 V45" fill="none" stroke="#AEB6C4" stroke-width="3"/>')


# The colors a person can give a folder in the file manager.
TINTS = {"black": "#5A6474", "grey": "#8A93A2", "blue": "#4C8DE8", "cyan": "#35B4C4", "green": "#4DAE6E", "yellow": "#EDB92E",
         "orange": "#F0802B", "red": "#DE5252", "magenta": "#C95AA8", "violet": "#8D6AE0", "brown": "#9A6B45"}

PAGE = "M13.75 6.75 H38.7 L50.25 18.3 V57.25 H13.75 Z"
FOLD = "M39 6 L51 18 H39 Z"


def file(glyph, color):
    """A dark page whose cut corner has the color of what is in it."""
    return (f'<path d="{PAGE}" fill="{SHEET}" stroke="#FFF" stroke-opacity=".3" stroke-width="1.5"/>'
            f'<path d="{FOLD}" fill="{color}"/>' + (mark(glyph, 32, 38, 26, color, 1, 2) if glyph else ""))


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
