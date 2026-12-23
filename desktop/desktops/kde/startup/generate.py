#!/usr/bin/env python3
"""Draw Valcon's startup: the boot and shutdown screen (a Plymouth theme), the loading screen between
login and desktop, and the pictures of the login screen and of the question before leaving. scene.py
holds the animation.

The pictures of light are the same in every theme, only their palette differs. So the system holds
each of them once, cut in two, and the initramfs puts the palette of the chosen theme in between.

The round that the falcon flies until the start has finished is in solid pictures, which hold the mark
behind the falcon too. Plymouth needs several times as long for a transparent pixel, and the starting
system needs the processor.
How it does that is in includes/usr/share/initramfs-tools/scripts/init-top/valcon.

usage: generate.py OUTPUT_DIR LOGO_SVG HEADER, where HEADER is a file that boot-end.c includes
"""
import pathlib
import shutil
import sys
import tomllib
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageDraw

import scene
from pictures import (FAINT, INK, MAKER, PALETTE_SIZE, cropped, font, letters, levels, name, palette, png, ramp,
                      text, together)

HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1]) / "usr/share"
PER_SECOND = 50
ARRIVAL, IGNITION, ROUND = (round(s * PER_SECOND) for s in (scene.ARRIVAL, scene.IGNITION, scene.LOOP))
MOMENTS = ([(k / PER_SECOND, False) for k in range(-ARRIVAL, 0)] + [(k / PER_SECOND, True) for k in range(IGNITION)]
           + [(scene.LOOP + k / PER_SECOND, False) for k in range(ROUND)])
LEAVING = [k / PER_SECOND for k in range(round((scene.LEAVE - .6) * PER_SECOND), round((scene.LEAVE + scene.DEPARTURE) * PER_SECOND))]
SHAPE, DARK, LIT, HALO = scene.mark(sys.argv[2])
MARK = together(scene.radar() * (1 - SHAPE), LIT, HALO)  # lit, with all that stays around it
LINE, FIELD = "#363C44", "#0C0E11"


def entry(name, size):
    """The start of a file in a cpio archive."""
    name = name.encode() + b"\0"
    fields = (1, 0o100644, 0, 0, 1, 0, size, 0, 0, 0, 0, len(name), 0)
    start = b"070701" + b"".join(b"%08X" % field for field in fields) + name
    return start + bytes(-len(start) % 4)


def cut(name, picture):
    """A picture as a file of a cpio archive, in two pieces with room for the palette in between."""
    header, rest = png(picture)
    size = len(header) + PALETTE_SIZE + len(rest)
    return entry(f"{name}.png", size) + header, rest + bytes(-size % 4)


def boot_picture(job):
    """Write one picture of light. Returns its name and place."""
    folders, name, light, *solid = job
    picture, x, y = cropped(scene.moving(*light), MARK if solid else None) if isinstance(light, tuple) else cropped(light)
    for number, piece in enumerate(cut(name, picture), 1):
        for folder in folders:
            (OUT / f"valcon/{folder}/{name}{'.solid' if solid else ''}.{number}").write_bytes(piece)
    return name, x, y


def field(accent):
    """The frame for a disk's passphrase. One corner is cut like Valcon's windows."""
    w, h, corner = 380, 46, 14
    big = Image.new("RGBA", (4 * w, 4 * h))
    outline = [(2, 2), (4 * w - 3, 2), (4 * w - 3, 4 * (h - corner)), (4 * (w - corner), 4 * h - 3), (2, 4 * h - 3)]
    ImageDraw.Draw(big).polygon(outline, FIELD, accent, 5)
    return big.resize((w, h), Image.LANCZOS)


def filled(file, **values):
    """One of the files beside this one, with its @values@ filled in."""
    values |= {"WIDTH": scene.WIDTH, "HEIGHT": scene.HEIGHT, "NAME_Y": scene.NAME_Y, "PER_SECOND": PER_SECOND,
               "ARRIVAL": ARRIVAL, "FIRST": ARRIVAL + IGNITION, "ROUND": ROUND,
               "LEAVING": len(LEAVING)}
    content = (HERE / file).read_text()
    for key, value in values.items():
        content = content.replace(f"@{key}@", str(value))
    return content


def boot_screen(themes):
    """Write the Plymouth theme and the pieces of its pictures. Returns the pictures' places."""
    pieces, last, theme = OUT / "valcon/startup", OUT / "valcon/shutdown", OUT / "plymouth/themes/valcon"
    for folder in (pieces, last, theme):
        folder.mkdir(parents=True, exist_ok=True)
    still = {"radar": scene.radar() * (1 - SHAPE), "dark": DARK, "lit": together(LIT, HALO), "flash": np.minimum(SHAPE + 1.5 * HALO, 1)}
    # The shutdown's pictures have a folder of their own, because the initramfs doesn't need them.
    jobs = ([(("startup", "shutdown"), *item) for item in still.items()]
            + [(("startup",), "mark", MARK, "solid")]
            + [(("startup",), k, (t, SHAPE, ignite), *(["solid"] if k >= ARRIVAL + IGNITION else []))
               for k, (t, ignite) in enumerate(MOMENTS)]
            + [(("shutdown",), f"leave{k}", (t, SHAPE)) for k, t in enumerate(LEAVING)])
    with Pool() as pool:
        places = pool.map(boot_picture, jobs, 4)
    for folder in (pieces, last):
        (folder / "end").write_bytes(entry("TRAILER!!!", 0))
        for slug, t in themes.items():
            (folder / f"{slug}.palette").write_bytes(palette(t["ui"]["accent"]))
    for slug, t in themes.items():
        (pieces / f"{slug}.solid.palette").write_bytes(palette(t["ui"]["accent"], solid=True))

    pictures, row = letters()
    for c, picture in pictures.items():
        picture.save(theme / f"{c}.png")
    text(*MAKER).save(theme / "maker.png")
    name().save(pieces / "name.png")
    text("Enter the passphrase for this disk", font(17, 400), INK, 28).save(theme / "hint.png")
    text("Enter the passphrase of your Valcon storage", font(17, 400), INK, 28).save(theme / "storage.png")
    text("Or press Enter to start without it. Nothing will be kept.", font(14, 400), FAINT, 24).save(theme / "skip.png")
    text("That passphrase didn't work. Try again.", font(17, 500), "#FF8A7A", 28).save(theme / "retry.png")
    text("Shutting down", font(15, 400), FAINT, 24, 1).save(theme / "shutdown.png")
    text("Restarting", font(15, 400), FAINT, 24, 1).save(theme / "reboot.png")
    text("Caps Lock is on", font(14, 400), FAINT, 24).save(theme / "caps.png")
    field(LINE).save(theme / "entry.png")
    dot = Image.new("L", (40, 40))
    ImageDraw.Draw(dot).ellipse((4, 4, 35, 35), 255)
    picture = Image.new("RGBA", (10, 10), INK)
    picture.putalpha(dot.resize((10, 10), Image.LANCZOS))
    picture.save(theme / "dot.png")

    (theme / "valcon.script").write_text(filled(
        "valcon.script", LETTER_COUNT=len(row),
        PLACES="\n".join(f'place_x["{n}"] = {x};  place_y["{n}"] = {y};' for n, x, y in places),
        LETTERS="\n".join(f'letter[{i}] = picture("{c}", 6);  letter_x[{i}] = {x:.1f};' for i, (c, x) in enumerate(row)))
        + filled("shutdown.script"))
    where = "/usr/share/plymouth/themes/valcon"
    (theme / "valcon.plymouth").write_text(
        "[Plymouth Theme]\nName=Valcon\nDescription=The boot screen of Valcon OS\nModuleName=script\n\n"
        f"[script]\nImageDir={where}\nScriptFile={where}/valcon.script\n")
    return places


def header(places):
    """The places of the pictures for boot-end.c, which draws the scene when the boot screen has ended."""
    where = {n: (x, y) for n, x, y in places} | {"name": (scene.WIDTH // 2 - 220, scene.NAME_Y - 22)}
    lines = [f"#define {key} {value}" for key, value in {
        "WIDTH": scene.WIDTH, "HEIGHT": scene.HEIGHT, "PER_SECOND": PER_SECOND, "ARRIVAL": ARRIVAL,
        "FIRST": ARRIVAL + IGNITION, "ROUND": ROUND, "NAME_SPACE": 50 + 22}.items()]
    lines += [f"static const short {n}[] = {{{x}, {y}}};" for n, (x, y) in where.items() if n in ("mark", "name")]
    lines += [f"static const short place[][2] = {{{', '.join('{%d, %d}' % where[n] for n in range(len(MOMENTS)))}}};"]
    return "\n".join(lines) + "\n"


def loading_screen(slug, accent, places):
    """The splash after login and the question before leaving, inside the global theme that
    themes/generate.py wrote. Returns the place of the still picture, which both show."""
    out = OUT / f"plasma/look-and-feel/com.cazonet.valcon.{slug}/contents"
    (out / "splash/images").mkdir(parents=True, exist_ok=True)
    (out / "previews").mkdir(exist_ok=True)
    picture, x, y = cropped(MARK)
    start, rest = png(picture)
    (out / "splash/images/still.png").write_bytes(start + palette(accent) + rest)
    name().save(out / "splash/images/name.png")
    qml = filled("Splash.qml", STILL_X=x, STILL_Y=y, PLACES=", ".join(f"[{x}, {y}]" for n, x, y in places if isinstance(n, int)))
    (out / "splash/Splash.qml").write_text(qml)
    (out / "logout").mkdir(exist_ok=True)
    (out / "logout/Logout.qml").write_text(filled("../shell/Logout.qml", STILL_X=x, STILL_Y=y))
    shutil.copy(HERE.parent / "shell/countdown.js", out / "logout")

    # A small picture of it for KDE's settings.
    light = together(scene.moving(scene.LOOP * .9, SHAPE), MARK)
    picture = Image.new("RGBA", (1200, 676), "black")
    picture.paste(Image.fromarray((ramp(accent)[levels(light)] * 255).round().astype(np.uint8)), (0, 0))
    picture.alpha_composite(name(), (380, scene.NAME_Y - 22))
    picture.convert("RGB").resize((600, 338), Image.LANCZOS).quantize(255).save(out / "previews/splash.png", optimize=True)
    return x, y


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
        place = loading_screen(slug, t["ui"]["accent"], places)
        login_screen(slug, t, place)
    # Without a chosen theme, as in the live system
    (OUT / "sddm/themes/valcon/theme.conf.user").symlink_to("palettes/dark.conf")


if __name__ == "__main__":
    main()
