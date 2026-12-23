#!/usr/bin/env python3
"""Draw Valcon's startup: the boot and shutdown screen (a Plymouth theme), the loading screen between
login and desktop, and the pictures of the login screen and of the question before leaving. scene.py
draws the mark and the line below it.

The pictures are the same in every theme, only their palette differs. So the system holds each of
them once, cut in two, and the initramfs puts the palette of the chosen theme in between.
How it does that is in includes/usr/share/initramfs-tools/scripts/init-top/valcon.

usage: generate.py OUTPUT_DIR LOGO_SVG HEADER, where HEADER is a file that boot-end.c includes
"""
import pathlib
import shutil
import sys
import tomllib

import numpy as np
from PIL import Image, ImageDraw

import scene
from pictures import FAINT, INK, PALETTE_SIZE, cropped, font, levels, palette, png, ramp, text

HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1]) / "usr/share"
MARK = scene.mark(sys.argv[2])


def entry(name, size):
    """The start of a file in a cpio archive."""
    name = name.encode() + b"\0"
    fields = (1, 0o100644, 0, 0, 1, 0, size, 0, 0, 0, 0, len(name), 0)
    start = b"070701" + b"".join(b"%08X" % field for field in fields) + name
    return start + bytes(-len(start) % 4)


def cut(folder, name, light):
    """Write a picture as a file of a cpio archive, in two pieces with room for the palette in between.
    Returns its place."""
    picture, x, y = cropped(light)
    header, rest = png(picture)
    size = len(header) + PALETTE_SIZE + len(rest)
    (folder / f"{name}.1").write_bytes(entry(f"{name}.png", size) + header)
    (folder / f"{name}.2").write_bytes(rest + bytes(-size % 4))
    return x, y


def field():
    """The frame for a disk's passphrase, round like Valcon's windows."""
    w, h = 340, 44
    big = Image.new("L", (4 * w, 4 * h))
    ImageDraw.Draw(big).rounded_rectangle((2, 2, 4 * w - 3, 4 * h - 3), 40, round(255 * .04), round(255 * scene.FULL), 5)
    return np.asarray(big.resize((w, h), Image.LANCZOS), np.float32) / 255


def filled(file, places):
    """One of the files beside this one, with its @values@ filled in."""
    values = {"WIDTH": scene.WIDTH, "HEIGHT": scene.HEIGHT, "NAME_Y": scene.NAME_Y, "PER_SECOND": scene.PER_SECOND,
              "ROUND": scene.ROUND, "MARK_X": places["mark"][0], "MARK_Y": places["mark"][1],
              "LINE_X": places["line"][0], "LINE_Y": places["line"][1]}
    content = (HERE / file).read_text()
    for key, value in values.items():
        content = content.replace(f"@{key}@", str(value))
    return content


def boot_screen(themes):
    """Write the Plymouth theme and the pieces of its pictures. Returns the pictures' places."""
    pieces, theme = OUT / "valcon/startup", OUT / "plymouth/themes/valcon"
    for folder in (pieces, theme):
        folder.mkdir(parents=True, exist_ok=True)
    places = {"mark": cut(pieces, "mark", MARK)}
    cut(pieces, "entry", field())
    for number in range(scene.ROUND):
        places["line"] = cut(pieces, number, scene.line(number))  # the same for all of them
    (pieces / "end").write_bytes(entry("TRAILER!!!", 0))
    for slug, t in themes.items():
        (pieces / f"{slug}.palette").write_bytes(palette(t["ui"]["accent"]))

    text("Enter the passphrase for this disk", font(17, 400), INK, 28).save(theme / "hint.png")
    text("Enter the passphrase of your Valcon storage", font(17, 400), INK, 28).save(theme / "storage.png")
    text("Or press Enter to start without it. Nothing will be kept.", font(14, 400), FAINT, 24).save(theme / "skip.png")
    text("That passphrase didn't work. Try again.", font(17, 500), "#FF8A7A", 28).save(theme / "retry.png")
    text("Shutting down", font(15, 400), FAINT, 24, 1).save(theme / "shutdown.png")
    text("Restarting", font(15, 400), FAINT, 24, 1).save(theme / "reboot.png")
    text("Caps Lock is on", font(14, 400), FAINT, 24).save(theme / "caps.png")
    dot = Image.new("L", (40, 40))
    ImageDraw.Draw(dot).ellipse((4, 4, 35, 35), 255)
    picture = Image.new("RGBA", (10, 10), INK)
    picture.putalpha(dot.resize((10, 10), Image.LANCZOS))
    picture.save(theme / "dot.png")

    (theme / "valcon.script").write_text(filled("valcon.script", places))
    where = "/usr/share/plymouth/themes/valcon"
    (theme / "valcon.plymouth").write_text(
        "[Plymouth Theme]\nName=Valcon\nDescription=The boot screen of Valcon OS\nModuleName=script\n\n"
        f"[script]\nImageDir={where}\nScriptFile={where}/valcon.script\n")
    return places


def header(places):
    """The places of the pictures for boot-end.c and loading.c."""
    lines = [f"#define {key} {getattr(scene, key)}" for key in ("WIDTH", "HEIGHT", "PER_SECOND", "ROUND")]
    lines += [f"static const short {name}_place[] = {{{x}, {y}}};" for name, (x, y) in places.items()]
    return "\n".join(lines) + "\n"


def loading_screen(slug, accent, places):
    """The splash after login and the question before leaving, inside the global theme that
    themes/generate.py wrote. Both show the still picture."""
    out = OUT / f"plasma/look-and-feel/com.cazonet.valcon.{slug}/contents"
    (out / "splash/images").mkdir(parents=True, exist_ok=True)
    (out / "previews").mkdir(exist_ok=True)
    start, rest = png(cropped(MARK)[0])
    (out / "splash/images/still.png").write_bytes(start + palette(accent) + rest)
    (out / "splash/Splash.qml").write_text(filled("Splash.qml", places))
    (out / "logout").mkdir(exist_ok=True)
    (out / "logout/Logout.qml").write_text(filled("../shell/Logout.qml", places))
    shutil.copy(HERE.parent / "shell/countdown.js", out / "logout")

    # A small picture of it for KDE's settings and Valcon Customize.
    light = np.maximum(MARK, scene.line(scene.ROUND // 2))
    picture = Image.new("RGB", (640, 360), "black")
    picture.paste(Image.fromarray((ramp(accent)[levels(light)] * 255).round().astype(np.uint8)), (120, 0))
    picture.quantize(255).save(out / "previews/splash.png", optimize=True)


def login_screen(slug, t, place):
    """The colors of the login screen, which shows the loading screen's picture at the same place."""
    out = OUT / "sddm/themes/valcon"
    (out / "palettes").mkdir(parents=True, exist_ok=True)
    (out / f"palettes/{slug}.png").symlink_to(
        f"/usr/share/plasma/look-and-feel/com.cazonet.valcon.{slug}/contents/splash/images/still.png")
    (out / f"palettes/{slug}.conf").write_text(f"""[General]
picture=palettes/{slug}.png
pictureX={place[0]}
pictureY={place[1]}
accent={t["ui"]["accent"]}
onAccent={t["ui"]["on_accent"]}
""")


def main():
    themes = {path.stem: tomllib.loads(path.read_text()) for path in sorted((HERE.parent / "themes").glob("*.toml"))}
    places = boot_screen(themes)
    pathlib.Path(sys.argv[3]).write_text(header(places))
    for slug, t in themes.items():
        loading_screen(slug, t["ui"]["accent"], places)
        login_screen(slug, t, places["mark"])
    # Without a chosen theme, as in the live system
    (OUT / "sddm/themes/valcon/theme.conf.user").symlink_to("palettes/dark.conf")


if __name__ == "__main__":
    main()
