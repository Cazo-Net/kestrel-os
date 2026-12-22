#!/usr/bin/env python3
"""Cut the desktop's fonts from Saira, which holds every weight and width in one file.

usage: generate.py OUTPUT_DIR SAIRA_TTF

Valcon writes at 92 % of Saira's width. The files made here have that width built in, so that
every program gets it from the family's name, "Saira Valcon", also a program that knows nothing
about the width of a font. The big clock on the home screen has a narrow, thin cut of its own.
"""
import pathlib
import sys

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

out = pathlib.Path(sys.argv[1]) / "usr/share/fonts/truetype/valcon"
out.mkdir(parents=True, exist_ok=True)


def cut(family, style, weight, width, letters=None):
    font = instantiateVariableFont(TTFont(sys.argv[2]), {"wght": weight, "wdth": width})
    if letters:
        subsetter = Subsetter(Options(layout_features=["*"], name_IDs=["*"]))
        subsetter.populate(text=letters)
        subsetter.subset(font)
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
    cut("Saira Valcon", style, weight, 92)
cut("Saira Valcon Clock", "Regular", 200, 75, "0123456789:.  AMPamp")
