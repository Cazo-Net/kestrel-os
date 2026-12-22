#!/usr/bin/env python3
"""Cut the desktop's own wallpapers into the pictures that the website uses.

usage: make-art.py DESKTOP_DIR      (the repository's desktop/ folder)

Writes to site/assets/: one transparent picture per range of hills, the falcon, the logo,
and a small wallpaper for each theme. Needs rsvg-convert and cwebp.
"""
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import tomllib

desktop = pathlib.Path(sys.argv[1])
themes = desktop / "desktops/kde/themes"
assets = pathlib.Path(__file__).resolve().parent / "site/assets"
work = pathlib.Path(tempfile.mkdtemp())


def webp(svg, name, width, quality):
    source, png = work / f"{name}.svg", work / f"{name}.png"
    source.write_text(svg)
    subprocess.run(["rsvg-convert", "-w", str(width), source, "-o", png], check=True)
    subprocess.run(["cwebp", "-quiet", "-m", "6", "-q", str(quality), "-alpha_q", "90", png,
                    "-o", assets / f"{name}.webp"], check=True)


subprocess.run([sys.executable, themes / "generate.py", work], check=True)
svg = (work / "usr/share/wallpapers/ValconDark/contents/images/3840x2160.svg").read_text()
head = svg[:svg.index("<rect")]
for n in range(4):
    hill = re.search(rf'<clipPath id="h{n}">.*?</clipPath>\s*<g clip-path="url\(#h{n}\)">.*?</g>', svg, re.S)[0]
    webp(head + hill + "</svg>", f"hill-{n}", 2400, 82)
clouds = re.search(r'<g fill="#FFB52E">.*?</g>', svg, re.S)[0]
webp(head + clouds + "</svg>", "clouds", 1600, 60)

path = (themes / "falcon.txt").read_text().strip()
(assets / "falcon.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 2480 1736">'
    f'<g transform="translate(0 1736) scale(1 -1)"><path fill="#0C1220" d="{path}"/></g></svg>\n')
(assets / "logo.svg").write_text((desktop / "art/logo.svg").read_text())

palettes = {}
for file in sorted(themes.glob("*.toml")):
    theme = tomllib.loads(file.read_text())
    name = theme["name"]
    wallpaper = work / f"usr/share/wallpapers/Valcon{name}/contents/images/3840x2160.svg"
    webp(wallpaper.read_text(), f"wallpaper-{file.stem}", 1600, 76)
    palettes[file.stem] = {"name": name, **theme["ui"], "green": theme["ansi"]["green"]}
(assets / "themes.js").write_text(
    "// Written by make-art.py from the desktop's theme files.\n"
    f"window.VALCON_THEMES = {json.dumps(palettes, indent=1)};\n")
