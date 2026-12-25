#!/usr/bin/env python3
"""Write the Valcon icon themes.

usage: generate.py OUTPUT_DIR LOGO_SVG

ValconDark and ValconLight hold the same drawings: line icons for toolbars, lists and the top
bar, and icons for applications, folders, files, settings and messages where there is room.
Line icons follow the text color and folders the accent color of the active theme. Whatever
Valcon does not draw comes from Breeze. Programs by others keep their own icon: Valcon draws none
for them. Security tools bring none along, so the folder brands has the official ones.
"""
import json
import pathlib
import re
import shutil
import sys

from apps import apps, drawing_tile
from files import BRIGHT, FILES, FOLDERS, SCHEME, TINTS, file, folder, trash
from glyphs import GLYPHS
from lines import FOLDER, LINES
from messages import EMBLEMS, MESSAGES
from settings import SETTINGS

THEME = pathlib.Path(sys.argv[1]) / "usr/share/icons/ValconDark"
FALCON = "".join(re.findall(r"<path[^>]*/>", pathlib.Path(sys.argv[2]).read_text()))

# Hardware is a line icon in a list and a tile where there is room.
HARDWARE = ("drive-harddisk drive-harddisk-root drive-partition drive-multidisk drive", "media-optical media-optical-data drive-optical",
            "drive-removable-media drive-removable-media-usb drive-removable-media-usb-pendrive media-flash-memory-stick",
            "computer", "computer-laptop", "video-display monitor", "printer", "input-keyboard", "input-mouse", "input-touchpad",
            "input-gamepad", "audio-card", "audio-headphones audio-headset", "audio-input-microphone", "camera-web camera-video",
            "smartphone phone", "network-wired", "network-wireless", "network-bluetooth preferences-system-bluetooth")

SIZES = {"apps": (22, 512, "Applications"), "lines": (16, 31, "Actions"), "large": (32, 512, "Places"), "files": (32, 512, "MimeTypes"),
         "files-small": (16, 31, "MimeTypes"), "emblems": (8, 64, "Emblems")}
# On a screen with larger letters, KDE looks for a small icon in twice or three times its size. Without these
# folders it would find the large, colored drawing in place of the line icon.
SCALED = {f"{directory}@{scale}x": (directory, scale) for directory in ("lines", "files-small") for scale in (2, 3)}


def write(directory, names, size, body):
    """Write one icon, with links for its other names."""
    first, *others = names.split()
    folder_ = THEME / directory
    folder_.mkdir(parents=True, exist_ok=True)
    icon = folder_ / f"{first}.svg"
    icon.unlink(missing_ok=True)   # it may be a link to an icon that keeps its drawing
    icon.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}">{body}</svg>\n')
    for other in others:
        link = folder_ / f"{other}.svg"
        link.unlink(missing_ok=True)
        link.symlink_to(f"{first}.svg")


def wire(paths):
    body = SCHEME
    for path in paths:
        role, d = ("Text", path) if isinstance(path, str) else path
        color = role if role not in ("faint", "solid") else "Text"
        if role == "solid":
            body += f'<path class="ColorScheme-{color}" d="{d}" fill="currentColor"/>'
        else:
            body += (f'<path class="ColorScheme-{color}" d="{d}" fill="none" stroke="currentColor" stroke-opacity="{.35 if role == "faint" else 1}" '
                     'stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>')
    return body


def symbolic(names):
    """Programs may ask for the same line icon with -symbolic at the end."""
    names = [name.removesuffix("-symbolic") for name in names.split()]
    return " ".join(names + [f"{name}-symbolic" for name in names])


for names, body in apps(FALCON).items():
    write("apps", names, 64, body)
write("apps", "start-here start-here-kde start-here-kde-plasma plasma plasmashell org.kde.plasmashell", 64,
      f'<g transform="translate(5 8.5) scale(.06)">{FALCON}</g>')

for icon in sorted((pathlib.Path(__file__).parent / "brands").glob("*.[ps][nv]g")):
    shutil.copyfile(icon, THEME / "apps" / f"valcon-tool-{icon.name}")

for names, paths in LINES.items():
    write("lines", symbolic(names), 22, wire(paths))
for glyph, names in SETTINGS.items():
    write("lines", symbolic(names), 22, wire([GLYPHS[glyph]]))
    write("large", names, 64, drawing_tile(GLYPHS[glyph]))
for names in HARDWARE:
    paths = next(paths for known, paths in LINES.items() if names.split()[0] in known.split())
    write("large", names, 64, drawing_tile(" ".join(paths)))
for names, body in MESSAGES.items():
    write("large", names, 64, SCHEME + body)
for names, body in EMBLEMS.items():
    write("emblems", names, 16, SCHEME + body)

for glyph, names in FOLDERS.items():
    write("lines", symbolic(names), 22, wire([GLYPHS[glyph] if glyph else FOLDER]))
    write("large", names, 64, folder(glyph))
for name, color in TINTS.items():
    write("lines", f"folder-{name}", 22, wire([FOLDER]).replace('stroke="currentColor"', f'stroke="{color}"'))
    write("large", f"folder-{name}", 64, folder(color=color))
write("lines", symbolic("user-trash trash-empty"), 22, wire([GLYPHS["trash"]]))
write("lines", symbolic("user-trash-full"), 22, wire([GLYPHS["trash"], ("solid", "M7.8 10 H14.2 L13.8 16.4 H8.2 Z")]))
write("large", "user-trash trash-empty", 64, trash(full=False))
write("large", "user-trash-full", 64, trash(full=True))

for kind, (glyph, color, pattern) in FILES.items():
    write("files", f"valcon-{kind}", 64, file(glyph, color))
    small = wire([GLYPHS[glyph or "page"]])
    write("files-small", f"valcon-{kind}", 22, small.replace('stroke="currentColor"', f'stroke="{BRIGHT[color]}"') if BRIGHT[color] else small)
# The hook 0620-valcon-file-icons gives these icons the names of all file types, and removes this list.
(THEME / "files/kinds.json").write_text(json.dumps({kind: pattern for kind, (_, _, pattern) in FILES.items()}, indent=1) + "\n")

index = """[Icon Theme]
Name=Valcon {name}
Comment=Icons of Valcon OS, by CAZO NET
Inherits={base},hicolor
Example=utilities-terminal
FollowsColorScheme=true
Directories={directories}
ScaledDirectories={scaled}
"""
for directory, (source, scale) in ({d: (d, 1) for d in SIZES} | SCALED).items():
    smallest, largest, context = SIZES[source]
    index += (f"\n[{directory}]\nSize={min(64, max(22, smallest))}\nScale={scale}\nMinSize={smallest}\nMaxSize={largest}\n"
              f"Context={context}\nType=Scalable\n")
light = THEME.with_name("ValconLight")
light.mkdir(exist_ok=True)
for theme, name, base in ((THEME, "Dark", "breeze-dark"), (light, "Light", "breeze")):
    (theme / "index.theme").write_text(index.format(name=name, base=base, directories=",".join(SIZES), scaled=",".join(SCALED)))
    for directory, (source, _) in SCALED.items():
        link = theme / directory
        link.unlink(missing_ok=True)
        link.symlink_to(source)
for directory in SIZES:
    link = light / directory
    link.unlink(missing_ok=True)
    link.symlink_to(f"../ValconDark/{directory}")
