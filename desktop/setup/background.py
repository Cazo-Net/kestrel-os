#!/usr/bin/env python3
"""Draw the picture behind the setup: the landscape of the desktop at dusk, without its falcon.

usage: background.py THEMES_FOLDER > setup.svg

The falcon is in the window. The landscape is the one the desktop shows afterwards, so the setup
leads into it.
"""
import pathlib
import sys
import tomllib

themes = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(themes))
import drawing  # noqa: E402

look = tomllib.loads((themes / "dark.toml").read_text())["wallpaper"]
land = drawing.scene(look).rsplit("<g transform", 1)[0]  # the falcon is the last part
dusk = f'<rect width="{drawing.WIDTH}" height="{drawing.HEIGHT}" fill="#07080A" opacity=".42"/>'
print(drawing.svg(land + dusk, 1920, 1080), end="")
