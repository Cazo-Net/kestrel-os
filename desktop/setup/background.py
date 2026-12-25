#!/usr/bin/env python3
"""Draw the picture behind the setup: the desktop's own wallpaper, a little darker.

usage: background.py DESKTOP_FOLDER > setup.jpg

DESKTOP_FOLDER holds themes/ and wallpapers/. The desktop shows the same feathers afterwards, so the
setup leads into it.
"""
import pathlib
import subprocess
import sys
import tempfile
import tomllib

from PIL import Image

desktop = pathlib.Path(sys.argv[1])
name = tomllib.loads((desktop / "themes/plume.toml").read_text())["wallpaper"]["name"]
with tempfile.TemporaryDirectory() as folder:
    subprocess.run([sys.executable, desktop / "wallpapers/generate.py", folder, "1920", name], check=True)
    picture = Image.open(next(pathlib.Path(folder).glob("**/1920x1080.*"))).convert("RGB")
picture.point(lambda level: round(level * .75)).save(sys.stdout.buffer, "JPEG", quality=92, subsampling=0)
