#!/usr/bin/env python3
"""Turn each palette in this folder into a complete Plasma theme.

usage: generate.py OUTPUT_DIR

For every NAME.toml this writes a color scheme, a Konsole profile, colors for code, its wallpapers
(SVG) and a global theme that ties them together. To add a theme, add a .toml file. A theme whose
[wallpaper] has only a name takes the picture of that name from wallpapers/generate.py.
"""
import json
import pathlib
import sys
import tomllib

from drawing import FALCON, HEIGHT, WIDTH, falcon_color, mix, rgb, scene, svg

HERE = pathlib.Path(__file__).resolve().parent
OUT = pathlib.Path(sys.argv[1]) / "usr/share"


def kde(color):
    return ",".join(map(str, rgb(color)))


def write(path, text):
    path = OUT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def toward_text(t, share):
    """The window color with a share of the text color: lines, headers and other quiet parts."""
    return mix(t["ui"]["window"], t["ui"]["text"], share)


def line_falcon(t):
    """The wallpaper with the theme's name: a falcon of lines, without the surrounding svg element."""
    u, accent = t["ui"], falcon_color(t)
    ground = mix(u["view"], "#000000", .4) if t["dark"] else mix(u["window"], u["text"], .04)
    bright = mix(accent, "#FFFFFF", .38) if t["dark"] else mix(accent, "#000000", .12)
    # One line for every 10 pixels of a full HD screen. Inside the falcon they are thicker, most of
    # all at its body.
    faint = "".join(f'<rect y="{y}" width="{WIDTH}" height="2"/>' for y in range(0, HEIGHT, 20))
    thick = "".join(f'<rect y="{y}" width="{WIDTH}" height="{10.4 - 6.4 * abs(y - 800) / 1120:.1f}"/>'
                    for y in range(0, HEIGHT, 20))
    return f'''<defs>
<linearGradient id="f" x1="1120" y1="0" x2="3500" y2="1520" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{mix(accent, ground, .58)}"/><stop offset=".45" stop-color="{accent}"/><stop offset=".7" stop-color="{bright}"/><stop offset="1" stop-color="{mix(accent, ground, .46)}"/></linearGradient>
<clipPath id="b"><path transform="translate(1120 -192) translate(0 1736) scale(1 -1)" d="{FALCON}"/></clipPath>
</defs>
<rect width="{WIDTH}" height="{HEIGHT}" fill="{ground}"/>
<g fill="{mix(ground, u["text"], .06)}">{faint}</g>
<g clip-path="url(#b)" fill="url(#f)">{thick}</g>
'''


def preview(t):
    """The theme's wallpaper with a simple drawing of the bar and a window."""
    u = t["ui"]
    apps = "".join(f'<rect x="{80 + i * 165}" y="1990" width="110" height="110" rx="30" fill="{falcon_color(t) if i == 0 else u["muted"]}"/>' for i in range(6))
    text = "".join(f'<rect x="1000" y="{900 + i * 150}" width="{w}" height="56" rx="16" fill="{c}"/>'
                   for i, (w, c) in enumerate(((760, u["accent"]), (1240, u["muted"]), (1000, u["muted"]))))
    ground = scene(t["wallpaper"]) if "sky" in t["wallpaper"] else line_falcon(t)
    bar = "".join(f'<rect x="{x}" y="1960" width="{w}" height="170" rx="46" fill="{u["window"]}" stroke="{toward_text(t, .2)}" stroke-width="6"/>'
                  for x, w in ((30, 1040), (1720, 400), (3310, 500)))
    return svg(ground + f'''{bar}
<rect x="1800" y="2020" width="240" height="22" rx="11" fill="{u["text"]}"/><rect x="1840" y="2060" width="160" height="16" rx="8" fill="{u["muted"]}"/>
{apps}<rect x="860" y="480" width="1900" height="1060" rx="50" fill="{u["view"]}" stroke="{toward_text(t, .2)}" stroke-width="8"/>
<path d="M864 630 V530 A46 46 0 0 1 910 484 H2710 A46 46 0 0 1 2756 530 V630 Z" fill="{u["button"]}"/>
<rect x="1650" y="545" width="320" height="26" rx="13" fill="{u["text"]}"/>
{text}''', 960, 540)


def color_scheme(t, scheme):
    u, ansi = t["ui"], t["ansi"]
    alternate = toward_text(t, .035)
    header = toward_text(t, .016 if t["dark"] else .02)
    quiet = mix(u["muted"], u["text"], .55)

    def group(name, background, alt, text=u["text"], muted=u["muted"], accent=falcon_color(t), link=ansi["blue"]):
        values = {"BackgroundNormal": background, "BackgroundAlternate": alt,
                  "DecorationFocus": u["accent"], "DecorationHover": u["accent"],
                  "ForegroundNormal": text, "ForegroundInactive": muted, "ForegroundActive": accent,
                  "ForegroundLink": link, "ForegroundVisited": muted, "ForegroundNegative": ansi["red"],
                  "ForegroundNeutral": ansi["yellow"], "ForegroundPositive": ansi["green"]}
        return f"[Colors:{name}]\n" + "".join(f"{k}={kde(v)}\n" for k, v in values.items()) + "\n"

    on = u["on_accent"]
    darker = 2 if t["dark"] else 0      # what is disabled gets darker, but on ivory that would look yellow
    return (
        "[ColorEffects:Disabled]\nColor=56,56,56\nColorAmount=0\nColorEffect=0\nContrastAmount=0.65\n"
        f"ContrastEffect=1\nIntensityAmount=0.1\nIntensityEffect={darker}\n\n"
        "[ColorEffects:Inactive]\nEnable=false\n\n"
        + group("Button", u["button"], alternate) + group("Complementary", u["window"], alternate)
        + group("Header", header, u["window"]) + group("Header][Inactive", u["window"], header)
        + group("Selection", u["accent"], u["accent"], on, mix(on, u["accent"], .3), on, on)
        + group("Tooltip", u["window"], alternate) + group("View", u["view"], mix(u["view"], u["text"], .03))
        + group("Window", u["window"], alternate)
        + f"[General]\nColorScheme={scheme}\nName=Valcon {t['name']}\n\n[KDE]\ncontrast=4\n\n"
        f"[WM]\nactiveBackground={kde(header)}\nactiveBlend={kde(u['text'])}\nactiveForeground={kde(u['text'])}\n"
        f"inactiveBackground={kde(header)}\ninactiveBlend={kde(quiet)}\ninactiveForeground={kde(quiet)}\n")


def konsole(t, scheme):
    u, ansi = t["ui"], t["ansi"]
    black, white = (u["button"], mix(u["text"], u["muted"], .4)) if t["dark"] else (u["text"], u["muted"])
    colors = {"Background": u["view"], "Foreground": u["text"], "Color0": black,
              **{f"Color{i}": c for i, c in enumerate(ansi.values(), 1)}, "Color7": white}
    toward = "#FFFFFF" if t["dark"] else "#000000"
    text = ""
    for name, c in colors.items():
        # The prompt and the falcon are bright yellow, so that has the color of the theme's falcon.
        bright = {"Background": c, "Color0": mix(c, u["muted"], .6), "Color3": falcon_color(t)}.get(name) or mix(c, toward, .3)
        text += f"[{name}]\nColor={kde(c)}\n\n[{name}Intense]\nColor={kde(bright)}\n\n"
    write(f"konsole/{scheme}.colorscheme",
          text + f"[General]\nDescription=Valcon {t['name']}\nOpacity=1\nBlur=false\n")
    write(f"konsole/{scheme}.profile",
          f"[Appearance]\nColorScheme={scheme}\nFont=JetBrains Mono,11.25,-1,5,400,0,0,0,0,0,0,0,0,0,0,1\nLineSpacing=5\n\n"
          f"[General]\nName={scheme}\nParent=FALLBACK/\nLocalTabTitleFormat=%d\nTerminalColumns=110\nTerminalRows=20\nTerminalMargin=18\n\n[Scrolling]\nScrollBarPosition=2\nHighlightScrolledLines=false\n\n"
          "[Interaction Options]\nAutoCopySelectedText=true\n")


def code(t):
    """Colors for the editor. It takes the ones whose background is that of the desktop's color scheme."""
    u, a = t["ui"], t["ansi"]
    view, text = u["view"], u["text"]

    def on(color, amount):
        return mix(view, color, amount)

    def style(color, **more):
        return {"text-color": color, "selected-text-color": text, **more}

    bold, slanted = {"bold": True}, {"italic": True}
    quiet = mix(u["muted"], text, .1)
    styles = {
        "Normal": style(text), "Operator": style(mix(text, u["muted"], .45)), "Variable": style(mix(text, a["cyan"], .45)),
        "Keyword": style(a["magenta"]), "ControlFlow": style(a["magenta"], **bold), "Import": style(a["magenta"]),
        "Function": style(a["blue"]), "Extension": style(a["blue"]), "BuiltIn": style(a["cyan"]), "DataType": style(a["cyan"]),
        "String": style(a["green"]), "VerbatimString": style(a["green"]), "Char": style(a["green"]),
        "SpecialString": style(mix(a["green"], a["yellow"], .5)), "SpecialChar": style(a["cyan"]), "Others": style(a["green"]),
        "DecVal": style(a["yellow"]), "BaseN": style(a["yellow"]), "Float": style(a["yellow"]), "Constant": style(a["yellow"]),
        "Attribute": style(a["yellow"]), "Preprocessor": style(mix(a["red"], a["yellow"], .3)),
        "Comment": style(quiet, **slanted), "Documentation": style(quiet, **slanted), "Annotation": style(quiet, **bold),
        "CommentVar": style(mix(quiet, text, .4), **slanted), "RegionMarker": style(a["blue"], **{"background-color": on(a["blue"], .12)}),
        "Information": style(a["yellow"], **bold), "Warning": style(a["red"]), "Alert": style(a["red"], **bold, **{"background-color": on(a["red"], .15)}),
        "Error": style(a["red"], underline=True)}
    colors = {
        "BackgroundColor": view, "TextSelection": on(u["accent"], .35), "CurrentLine": on(text, .05), "CurrentLineNumber": text,
        "LineNumbers": mix(u["muted"], view, .3 if t["dark"] else .1), "IconBorder": view, "Separator": on(text, .1), "IndentationLine": on(text, .12),
        "WordWrapMarker": on(text, .1), "TabMarker": on(text, .22), "BracketMatching": on(u["accent"], .3), "CodeFolding": on(u["accent"], .14),
        "SearchHighlight": on(a["yellow"], .38), "ReplaceHighlight": on(a["green"], .38), "SpellChecking": a["red"],
        "ModifiedLines": a["yellow"], "SavedLines": a["green"], "MarkBookmark": on(a["blue"], .5), "MarkExecution": on(text, .3),
        "MarkBreakpointActive": on(a["red"], .5), "MarkBreakpointReached": on(a["yellow"], .5), "MarkBreakpointDisabled": on(a["magenta"], .5),
        "MarkWarning": a["yellow"], "MarkError": a["red"], "TemplateBackground": on(text, .06), "TemplatePlaceholder": on(a["green"], .2),
        "TemplateFocusedPlaceholder": on(a["green"], .32), "TemplateReadOnlyPlaceholder": on(a["red"], .2)}
    return json.dumps({"metadata": {"name": f"Valcon {t['name']}", "revision": 1, "copyright": ["CAZO NET"], "license": "GPL-3.0-only"},
                       "text-styles": styles, "editor-colors": colors}, indent=1) + "\n"


def main():
    layout = (HERE / "layout.js").read_text()
    for path in sorted(HERE.glob("*.toml")):
        slug, t = path.stem, tomllib.loads(path.read_text())
        scheme, ident = "Valcon" + t["name"], f"com.cazonet.valcon.{slug}"
        write(f"color-schemes/{scheme}.colors", color_scheme(t, scheme))
        konsole(t, scheme)
        write(f"org.kde.syntax-highlighting/themes/{scheme}.theme", code(t))
        light = t["wallpaper"]["name"]
        drawings = [(scheme, f"Valcon {t['name']}", line_falcon(t))]
        if "sky" in t["wallpaper"]:
            drawings.append((f"Valcon{light}", f"Falcon {light.lower()}", scene(t["wallpaper"])))
        for folder, title, drawing in drawings:
            write(f"wallpapers/{folder}/contents/images/3840x2160.svg", svg(drawing))
            write(f"wallpapers/{folder}/metadata.json", json.dumps({"KPlugin": {
                "Authors": [{"Name": "CAZO NET"}], "License": "GPL-3.0-only", "Id": folder, "Name": title}}, indent=4) + "\n")
        package = f"plasma/look-and-feel/{ident}"
        write(f"{package}/metadata.json", json.dumps({
            "KPackageStructure": "Plasma/LookAndFeel",
            "KPlugin": {"Authors": [{"Name": "CAZO NET"}], "License": "GPL-3.0-only", "Category": "", "Id": ident, "Version": "0.1.0",
                        "Name": f"Valcon {t['name']}", "Description": t["description"]},
            "X-Plasma-APIVersion": "2"}, indent=4) + "\n")
        icons = "ValconDark" if t["dark"] else "ValconLight"
        write(f"{package}/contents/defaults", f"""[kdeglobals][KDE]
widgetStyle=Valcon

[kdeglobals][General]
ColorScheme={scheme}

[kdeglobals][Icons]
Theme={icons}

[plasmarc][Theme]
name=valcon-{slug}

[Wallpaper]
Image=Valcon{light}

[kcminputrc][Mouse]
cursorTheme=breeze_cursors

[kwinrc][org.kde.kdecoration2]
library=com.cazonet.valcon
theme=Valcon

[KSplash]
Theme={ident}
""")
        write(f"{package}/contents/layouts/org.kde.plasma.desktop-layout.js", layout.replace("@WALLPAPER@", f"Valcon{light}"))
        write(f"{package}/contents/previews/preview.svg", preview(t))


main()
