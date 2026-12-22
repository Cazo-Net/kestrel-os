"""Folders and files: one shape each, with a mark from glyphs.py that tells them apart."""
from glyphs import mark

# Breeze's names. KDE replaces the colors in this style by those of the active theme.
SCHEME = ('<style id="current-color-scheme" type="text/css">.ColorScheme-Text { color:#E6EAF0; } .ColorScheme-Highlight { color:#F7931E; } '
          '.ColorScheme-NegativeText { color:#E5534B; } .ColorScheme-NeutralText { color:#F0B429; } '
          '.ColorScheme-PositiveText { color:#4DAE6E; }</style>')


BACK = "M6 16 a5 5 0 0 1 5 -5 H23 a5 5 0 0 1 3.6 1.5 L30 16 H53 a5 5 0 0 1 5 5 V40 H6 Z"
FRONT = "M6 29 a4 4 0 0 1 4 -4 H54 a4 4 0 0 1 4 4 V48 a5 5 0 0 1 -5 5 H11 a5 5 0 0 1 -5 -5 Z"


def folder(glyph=None, color=None):
    """A folder in the accent color of the theme, or in a color of its own."""
    fill = f'fill="{color}"' if color else 'class="ColorScheme-Highlight" fill="currentColor"'
    return (SCHEME + '<defs><linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFF" stop-opacity=".42"/>'
            '<stop offset="1" stop-color="#FFF" stop-opacity=".2"/></linearGradient></defs>'
            f'<path d="{BACK}" {fill}/><path d="{BACK}" fill="#000" fill-opacity=".1"/>'
            '<rect x="9" y="20" width="46" height="14" rx="2" fill="#FFF"/>'
            f'<path d="{FRONT}" {fill}/><path d="{FRONT}" fill="url(#f)"/>'
            + (mark(glyph, 32, 39, 21, "#1B1206", .62) if glyph else ""))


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
    paper = ('<path d="M20 30 L24 10 L37 13 L34 30 Z" fill="#FFF"/><path d="M31 30 L36 16 L47 21 L43 32 Z" fill="#F7931E"/>' if full else
             '<path d="M26 14 V12 a3 3 0 0 1 3 -3 H35 a3 3 0 0 1 3 3 V14" fill="none" stroke="#8A93A2" stroke-width="3"/>'
             '<rect x="12" y="14" width="40" height="7" rx="3" fill="#AEB6C4"/>')
    return (paper + '<path d="M15.5 24 H48.5 L45.9 52.4 a4 4 0 0 1 -4 3.6 H22.1 a4 4 0 0 1 -4 -3.6 Z" fill="#D5DAE3"/>'
            '<path d="M25 30 L26 50 M32 30 V50 M39 30 L38 50" fill="none" stroke="#8A93A2" stroke-width="3" stroke-linecap="round"/>')


# The colors a person can give a folder in the file manager.
TINTS = {"black": "#3B4250", "grey": "#8A93A2", "blue": "#4C8DE8", "cyan": "#35B4C4", "green": "#4DAE6E", "yellow": "#EDB92E",
         "orange": "#F0802B", "red": "#DE5252", "magenta": "#C95AA8", "violet": "#8D6AE0", "brown": "#9A6B45"}

PAGE = "M16 5 H39 L52 18 V54 a5 5 0 0 1 -5 5 H17 a5 5 0 0 1 -5 -5 V10 a5 5 0 0 1 5 -5 Z"
FOLD = "M39 5 L52 18 H43 a4 4 0 0 1 -4 -4 Z"


def file(glyph, color):
    return (f'<path d="{PAGE}" fill="#EEF1F6"/><path d="{PAGE}" fill="none" stroke="#000" stroke-opacity=".16"/>'
            f'<path d="{FOLD}" fill="{color}" fill-opacity=".85"/>' + (mark(glyph, 32, 37, 28, color, 1, 2) if glyph else ""))


# What a file is: its mark, the color of the mark, and a pattern for the names of its icons.
# The first pattern that fits decides. link-file-icons uses them on the names Breeze has.
INK, AMBER, BLUE, GREEN, RED, VIOLET, TEAL = "#5A6474", "#D97706", "#2F6FC2", "#2E8B57", "#C93C3C", "#7A54C7", "#17808F"
# Small icons have no page behind them, so the same colors must work on light and on dark.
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
