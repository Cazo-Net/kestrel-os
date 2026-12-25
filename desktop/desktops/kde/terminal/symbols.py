#!/usr/bin/env python3
"""Write the font Valcon Symbols: the falcon, cut into pieces of one character.

usage: symbols.py OUTPUT_DIR LOGO_SVG

A terminal forgets pictures when its window changes size, but it keeps text. Each piece fills
one cell of JetBrains Mono, the terminal's font, and takes the color of the text around it.
valcon-info prints the large falcon from usr/share/valcon/falcon-symbols.txt. Prompts can use the
small one, which is two characters wide.
"""
import pathlib
import re
import sys

import pyclipper
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.basePen import BasePen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path

out, logo = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
WIDTH, ASCENT, DESCENT = 600, 1020, 300   # a cell of JetBrains Mono, in units of 1/1000 em
HEIGHT = ASCENT + DESCENT
SPACE = 340                               # between two lines: 5 pixels at 11.25 points, as themes/generate.py sets it
OVERLAP = 100                             # hides the seams, also with fonts of other heights
LARGE, SMALL = 0x10CA00, 0x10CA40         # private characters that no other font uses


class Outline(BasePen):
    """Collects a path as polygons."""

    def __init__(self):
        super().__init__(None)
        self.polygons = []

    def _moveTo(self, point):
        self.polygons.append([point])

    def _lineTo(self, point):
        self.polygons[-1].append(point)

    def _curveToOne(self, b, c, d):
        a = self._getCurrentPoint()
        for step in range(1, 17):
            t = step / 16
            self.polygons[-1].append(tuple((1 - t) ** 3 * a[i] + 3 * (1 - t) ** 2 * t * b[i] + 3 * (1 - t) * t * t * c[i] + t ** 3 * d[i]
                                           for i in (0, 1)))


outline = Outline()
for d in re.findall(r'<path[^>]* d="([^"]+)"', logo.read_text()):
    parse_path(d, outline)
points = [p for polygon in outline.polygons for p in polygon]
left, top = (min(p[i] for p in points) for i in (0, 1))
right, bottom = (max(p[i] for p in points) for i in (0, 1))

glyphs, characters = {".notdef": TTGlyphPen(None).glyph()}, {}


def pieces(first, columns, rows, space=0):
    """Cut the falcon, as wide as the given cells and in the middle of their height."""
    scale, line = columns * WIDTH / (right - left), HEIGHT + space
    down = (rows * line - (bottom - top) * scale) / 2
    falcon = [[(round((x - left) * scale), round((y - top) * scale + down)) for x, y in polygon] for polygon in outline.polygons]
    for row in range(rows):
        for column in range(columns):
            x, y = column * WIDTH, row * line
            low, high = (x - OVERLAP, y - OVERLAP), (x + WIDTH + OVERLAP, y + line + OVERLAP)
            scissors = pyclipper.Pyclipper()
            scissors.AddPaths(falcon, pyclipper.PT_SUBJECT)
            scissors.AddPath((low, (high[0], low[1]), high, (low[0], high[1])), pyclipper.PT_CLIP)
            pen = TTGlyphPen(None)
            for part in scissors.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO):
                # Here y points down and in the font up, so the direction has to turn around too.
                part = [(px - x, ASCENT + space // 2 - (py - y)) for px, py in part]
                pen.moveTo(part[0])
                for point in part[1:]:
                    pen.lineTo(point)
                pen.closePath()
            code = first + 16 * row + column
            glyphs[f"u{code:X}"] = pen.glyph()
            characters[code] = f"u{code:X}"
    return ["".join(chr(first + 16 * row + column) for column in range(columns)) for row in range(rows)]


large = pieces(LARGE, 9, 4, SPACE)
pieces(SMALL, 2, 1)

font = FontBuilder(1000, isTTF=True)
font.setupGlyphOrder(list(glyphs))
font.setupCharacterMap(characters)
font.setupGlyf(glyphs)
font.setupHorizontalMetrics({name: (WIDTH, glyph.xMin if glyph.numberOfContours else 0) for name, glyph in glyphs.items()})
font.setupHorizontalHeader(ascent=ASCENT, descent=-DESCENT)
font.setupNameTable({"familyName": "Valcon Symbols", "styleName": "Regular", "uniqueFontIdentifier": "Valcon Symbols Regular",
                     "fullName": "Valcon Symbols", "psName": "ValconSymbols-Regular", "version": "Version 1.0",
                     "copyright": "Copyright (C) 2026 CAZO NET", "licenseDescription": "GPL-3.0-only"})
font.setupOS2(sTypoAscender=ASCENT, sTypoDescender=-DESCENT, usWinAscent=ASCENT, usWinDescent=DESCENT)
font.setupPost(isFixedPitch=1)
fonts = out / "usr/share/fonts/truetype/valcon"
fonts.mkdir(parents=True, exist_ok=True)
font.save(fonts / "ValconSymbols.ttf")
share = out / "usr/share/valcon"
share.mkdir(parents=True, exist_ok=True)
(share / "falcon-symbols.txt").write_text("\n".join(large) + "\n")
