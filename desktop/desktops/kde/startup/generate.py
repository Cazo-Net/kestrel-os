#!/usr/bin/env python3
"""Draw Valcon's startup: the boot and shutdown screen (a Plymouth theme), the loading screen between
login and desktop, and the pictures of the login screen and of the question before leaving. scene.py
draws the mark and the light that draws it.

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
from pictures import FAINT, INK, PALETTE_SIZE, font, levels, palette, png, ramp, text
from drawing import falcon_color   # pictures knows where it is

HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1]) / "usr/share"
SCENE = scene.Scene(sys.argv[2])
MARK = SCENE.mark
LIGHTS = [SCENE.light(number) for number in range(scene.LAST + 1)]


def entry(name, size):
    """The start of a file in a cpio archive."""
    name = name.encode() + b"\0"
    fields = (1, 0o100644, 0, 0, 1, 0, size, 0, 0, 0, 0, len(name), 0)
    start = b"070701" + b"".join(b"%08X" % field for field in fields) + name
    return start + bytes(-len(start) % 4)


def box():
    """The part of the scene where the falcon is, and its place. All its pictures have this size."""
    picture = levels(np.maximum.reduce([MARK, *LIGHTS]))
    rows, columns = picture.any(1).nonzero()[0], picture.any(0).nonzero()[0]
    return (slice(rows[0], rows[-1] + 1), slice(columns[0], columns[-1] + 1)), (columns[0], rows[0])


FALCON, PLACE = box()


def cut(folder, name, light):
    """Write a picture as a file of a cpio archive, in two pieces with room for the palette in between."""
    header, rest = png(levels(light))
    size = len(header) + PALETTE_SIZE + len(rest)
    (folder / f"{name}.1").write_bytes(entry(f"{name}.png", size) + header)
    (folder / f"{name}.2").write_bytes(rest + bytes(-size % 4))


def field():
    """The frame for a disk's passphrase, round like Valcon's windows."""
    w, h = 340, 44
    big = Image.new("L", (4 * w, 4 * h))
    ImageDraw.Draw(big).rounded_rectangle((2, 2, 4 * w - 3, 4 * h - 3), 4 * 9, round(255 * .04), round(255 * scene.FULL), 5)
    return np.asarray(big.resize((w, h), Image.LANCZOS), np.float32) / 255


def on_black(themes, t):
    """A theme's colors for the login screen and the question before leaving. They stand on black, so
    a light theme takes those of Plume."""
    ui = (t if t["dark"] else themes["plume"])["ui"]
    return {"INK": ui["text"], "MUTED": ui["muted"], "SHEET": ui["window"]}


def filled(file, colors={}):
    """One of the files beside this one, with its @values@ filled in."""
    values = {"WIDTH": scene.WIDTH, "HEIGHT": scene.HEIGHT, "NAME_Y": scene.NAME_Y, "PER_SECOND": scene.PER_SECOND,
              "ROUND": scene.ROUND, "BEGIN": scene.BEGIN, "LAST": scene.LAST, "MARK_X": PLACE[0], "MARK_Y": PLACE[1], **colors}
    content = (HERE / file).read_text()
    for key, value in values.items():
        content = content.replace(f"@{key}@", str(value))
    return content


def boot_screen(themes):
    """Write the Plymouth theme and the pieces of its pictures."""
    pieces, theme = OUT / "valcon/startup", OUT / "plymouth/themes/valcon"
    for folder in (pieces, theme):
        folder.mkdir(parents=True, exist_ok=True)
    cut(pieces, "mark", MARK[FALCON])
    cut(pieces, "entry", field())
    for number, light in enumerate(LIGHTS):
        cut(pieces, number, light[FALCON])
    (pieces / "end").write_bytes(entry("TRAILER!!!", 0))
    for slug, t in themes.items():
        (pieces / f"{slug}.palette").write_bytes(palette(falcon_color(t)))

    text("Enter the passphrase for this disk", font(17, 400), INK, 28).save(theme / "hint.png")
    text("Enter the passphrase of your Valcon storage", font(17, 400), INK, 28).save(theme / "storage.png")
    text("Or press Enter to start without it. Nothing will be kept.", font(14, 400), FAINT, 24).save(theme / "skip.png")
    text("That passphrase didn't work. Try again.", font(17, 500), "#F08A78", 28).save(theme / "retry.png")
    text("Shutting down", font(15, 400), FAINT, 24, 1).save(theme / "shutdown.png")
    text("Restarting", font(15, 400), FAINT, 24, 1).save(theme / "reboot.png")
    text("Caps Lock is on", font(14, 400), FAINT, 24).save(theme / "caps.png")
    dot = Image.new("L", (40, 40))
    ImageDraw.Draw(dot).ellipse((4, 4, 35, 35), 255)
    picture = Image.new("RGBA", (10, 10), INK)
    picture.putalpha(dot.resize((10, 10), Image.LANCZOS))
    picture.save(theme / "dot.png")

    (theme / "valcon.script").write_text(filled("valcon.script"))
    where = "/usr/share/plymouth/themes/valcon"
    (theme / "valcon.plymouth").write_text(
        "[Plymouth Theme]\nName=Valcon\nDescription=The boot screen of Valcon OS\nModuleName=script\n\n"
        f"[script]\nImageDir={where}\nScriptFile={where}/valcon.script\n")


def header():
    """What boot-end.c and loading.c need to know of the pictures."""
    lines = [f"#define {key} {getattr(scene, key)}" for key in ("WIDTH", "HEIGHT", "PER_SECOND", "ROUND", "BEGIN", "LAST")]
    lines += [f"#define MARK_X {PLACE[0]}", f"#define MARK_Y {PLACE[1]}"]
    return "\n".join(lines) + "\n"


def loading_screen(slug, accent, colors):
    """The splash after login and the question before leaving, inside the global theme that
    themes/generate.py wrote. Both show the still picture."""
    out = OUT / f"plasma/look-and-feel/com.cazonet.valcon.{slug}/contents"
    (out / "splash/images").mkdir(parents=True, exist_ok=True)
    (out / "previews").mkdir(exist_ok=True)
    start, rest = png(levels(MARK[FALCON]))
    (out / "splash/images/still.png").write_bytes(start + palette(accent) + rest)
    (out / "splash/Splash.qml").write_text(filled("Splash.qml"))
    (out / "logout").mkdir(exist_ok=True)
    (out / "logout/Logout.qml").write_text(filled("../shell/Logout.qml", colors))
    shutil.copy(HERE.parent / "shell/countdown.js", out / "logout")

    # A small picture of it for KDE's settings and Valcon Customize.
    picture = Image.new("RGB", (640, 360), "black")
    picture.paste(Image.fromarray((ramp(accent)[levels(MARK)] * 255).round().astype(np.uint8)), (120, 0))
    picture.quantize(255).save(out / "previews/splash.png", optimize=True)


def login_screen(slug, t, colors):
    """The colors of the login screen, which shows the loading screen's picture at the same place."""
    out = OUT / "sddm/themes/valcon"
    (out / "palettes").mkdir(parents=True, exist_ok=True)
    (out / f"palettes/{slug}.png").symlink_to(
        f"/usr/share/plasma/look-and-feel/com.cazonet.valcon.{slug}/contents/splash/images/still.png")
    (out / f"palettes/{slug}.conf").write_text(f"""[General]
picture=palettes/{slug}.png
pictureX={PLACE[0]}
pictureY={PLACE[1]}
accent={t["ui"]["accent"]}
onAccent={t["ui"]["on_accent"]}
text={colors["INK"]}
muted={colors["MUTED"]}
sheet={colors["SHEET"]}
""")


def main():
    themes = {path.stem: tomllib.loads(path.read_text()) for path in sorted((HERE.parent / "themes").glob("*.toml"))}
    boot_screen(themes)
    pathlib.Path(sys.argv[3]).write_text(header())
    for slug, t in themes.items():
        colors = on_black(themes, t)
        loading_screen(slug, falcon_color(t), colors)
        login_screen(slug, t, colors)
    # Without a chosen theme, as in the live system
    (OUT / "sddm/themes/valcon/theme.conf.user").symlink_to("palettes/plume.conf")


if __name__ == "__main__":
    main()
