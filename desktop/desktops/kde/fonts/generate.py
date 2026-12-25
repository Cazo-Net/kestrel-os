#!/usr/bin/env python3
"""Cut the desktop's fonts from Hanken Grotesk, which holds every weight in one file.

usage: generate.py OUTPUT_DIR HANKEN_GROTESK_TTF

The family is called "Hanken Valcon". A name of its own keeps it apart from a Hanken Grotesk that
the user installs. The big clock of the lock screen has a thin cut of its own.
"""
import pathlib
import sys

from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

out = pathlib.Path(sys.argv[1]) / "usr/share/fonts/truetype/valcon"
out.mkdir(parents=True, exist_ok=True)


# Marks without width: where a word may break, joins, and the direction of a text. Without them here
# they come from another font, and its higher lines push the names of files and the rows of lists apart.
MARKS = (*range(0x200B, 0x2010), *range(0x202A, 0x202F), 0x2060, *range(0x2066, 0x206A))


def add_marks(font):
    font["glyf"]["mark"] = TTGlyphPen(None).glyph()
    font["hmtx"]["mark"] = (0, 0)
    font.setGlyphOrder([*dict.fromkeys([*font.getGlyphOrder(), "mark"])])
    known = font.getBestCmap()
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap.update({mark: "mark" for mark in MARKS if mark not in known})


def cut(family, style, weight, letters=None):
    font = instantiateVariableFont(TTFont(sys.argv[2]), {"wght": weight})
    if letters:
        subsetter = Subsetter(Options(layout_features=["*"], name_IDs=["*"]))
        subsetter.populate(text=letters)
        subsetter.subset(font)
    else:
        add_marks(font)
    # Programs that know only regular and bold find the other weights as families of their own.
    simple = style in ("Regular", "Bold")
    names = {1: family if simple else f"{family} {style}", 2: style if simple else "Regular",
             3: f"CAZO NET: {family} {style}", 4: f"{family} {style}", 6: f"{family.replace(' ', '')}-{style.replace(' ', '')}",
             16: None if simple else family, 17: None if simple else style, 21: None, 22: None, 25: None}
    table = font["name"]
    for number, text in names.items():
        table.removeNames(nameID=number)
        if text:
            table.setName(text, number, 3, 1, 0x409)
    font["OS/2"].usWeightClass = weight
    font["OS/2"].usWidthClass = 5  # normal, because the family has no other width
    font["OS/2"].fsSelection = font["OS/2"].fsSelection & ~0x61 | (0x20 if style == "Bold" else 0x40)
    font["head"].macStyle = 1 if style == "Bold" else 0
    if "STAT" in font:
        del font["STAT"]
    font.save(out / f"{names[6]}.ttf")


for style, weight in (("Light", 300), ("Regular", 400), ("Medium", 500), ("SemiBold", 600), ("Bold", 700)):
    cut("Hanken Valcon", style, weight)
cut("Hanken Valcon Clock", "Regular", 200, "0123456789:.  AMPamp")
