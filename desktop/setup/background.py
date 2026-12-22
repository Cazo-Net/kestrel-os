#!/usr/bin/env python3
"""Draw the picture behind the setup: Talon's falcon in amber scan lines, right of the questions.

usage: background.py FALCON_PATH_FILE > setup.svg
"""
import pathlib
import sys

falcon = pathlib.Path(sys.argv[1]).read_text().strip()
thin = "".join(f'<rect y="{y}" width="1920" height="1" fill="#14171B"/>' for y in range(0, 1080, 10))
thick = "".join(f'<rect y="{y}" width="1920" height="{5.2 - 3.2 * abs((y - 400) / 560):.1f}" fill="url(#g)"/>' for y in range(-10, 1090, 10))
print(f'''<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080"><defs>
<linearGradient id="g" gradientUnits="userSpaceOnUse" x1="800" y1="0" x2="1900" y2="760"><stop offset="0" stop-color="#6B3A08"/>
<stop offset=".45" stop-color="#FF9A1F"/><stop offset=".7" stop-color="#FFC36B"/><stop offset="1" stop-color="#8A4A0C"/></linearGradient>
<clipPath id="f"><path transform="translate(790 60) scale(.44) translate(0 1736) scale(1 -1)" d="{falcon}"/></clipPath></defs>
<rect width="1920" height="1080" fill="#07080A"/>{thin}<g clip-path="url(#f)">{thick}</g></svg>''')
