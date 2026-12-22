#!/usr/bin/env python3
"""Turn each palette in this folder into a complete Plasma theme.

usage: generate.py OUTPUT_DIR

For every NAME.toml this writes a color scheme, a Konsole profile, colors for text editors, two
wallpapers (SVG) and a global theme that ties them together. To add a theme, add a .toml file.
"""
import json
import pathlib
import sys
import tomllib

from drawing import FALCON, HEIGHT, WIDTH, mix, rgb, scene, svg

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
    """The theme's own wallpaper: a falcon of lines, without the surrounding svg element."""
    u, accent = t["ui"], t["ui"]["accent"]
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
    """The theme's wallpaper with a simple drawing of the side bar and a window."""
    u = t["ui"]
    apps = "".join(f'<rect x="105" y="{760 + i * 220}" width="90" height="90" fill="{u["muted"]}"/>' for i in range(5))
    text = "".join(f'<rect x="1000" y="{940 + i * 150}" width="{w}" height="56" fill="{c}"/>'
                   for i, (w, c) in enumerate(((760, u["accent"]), (1240, u["muted"]), (1000, u["muted"]))))
    return svg(line_falcon(t) + f'''<rect width="300" height="{HEIGHT}" fill="{u["window"]}"/>
<path d="M0 420 H300 V580 L240 640 H0 Z" fill="{u["accent"]}"/>
{apps}<rect x="860" y="560" width="1900" height="1060" fill="{u["view"]}" stroke="{u["accent"]}" stroke-width="10"/>
<rect x="865" y="565" width="1890" height="150" fill="{u["button"]}"/>
<path d="M865 565 H1480 L1560 715 H865 Z" fill="{u["accent"]}"/>
{text}''', 960, 540)


def color_scheme(t, scheme):
    u, ansi = t["ui"], t["ansi"]
    alternate = toward_text(t, .035)
    header = toward_text(t, .016 if t["dark"] else .05)
    quiet = mix(u["muted"], u["text"], .55)

    def group(name, background, alt, text=u["text"], muted=u["muted"], accent=u["accent"], link=ansi["blue"]):
        values = {"BackgroundNormal": background, "BackgroundAlternate": alt,
                  "DecorationFocus": u["accent"], "DecorationHover": u["accent"],
                  "ForegroundNormal": text, "ForegroundInactive": muted, "ForegroundActive": accent,
                  "ForegroundLink": link, "ForegroundVisited": muted, "ForegroundNegative": ansi["red"],
                  "ForegroundNeutral": ansi["yellow"], "ForegroundPositive": ansi["green"]}
        return f"[Colors:{name}]\n" + "".join(f"{k}={kde(v)}\n" for k, v in values.items()) + "\n"

    on = u["on_accent"]
    return (
        "[ColorEffects:Disabled]\nColor=56,56,56\nColorAmount=0\nColorEffect=0\nContrastAmount=0.65\n"
        "ContrastEffect=1\nIntensityAmount=0.1\nIntensityEffect=2\n\n"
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
        # The prompt and the falcon are bright yellow, so that has the theme's accent color.
        bright = {"Background": c, "Color0": mix(c, u["muted"], .6), "Color3": u["accent"]}.get(name) or mix(c, toward, .3)
        text += f"[{name}]\nColor={kde(c)}\n\n[{name}Intense]\nColor={kde(bright)}\n\n"
    write(f"konsole/{scheme}.colorscheme",
          text + f"[General]\nDescription=Valcon {t['name']}\nOpacity=1\nBlur=false\n")
    write(f"konsole/{scheme}.profile",
          f"[Appearance]\nColorScheme={scheme}\nFont=JetBrains Mono,11.25,-1,5,400,0,0,0,0,0,0,0,0,0,0,1\nLineSpacing=5\n\n"
          f"[General]\nName={scheme}\nParent=FALLBACK/\nLocalTabTitleFormat=%d\nTerminalColumns=110\nTerminalRows=20\nTerminalMargin=18\n\n[Scrolling]\nScrollBarPosition=2\nHighlightScrolledLines=false\n\n"
          "[Interaction Options]\nAutoCopySelectedText=true\n")


def editor(t, slug):
    """Colors for Kate and KDE's other editors, which pick the theme that has the background of their window."""
    u, ansi = t["ui"], t["ansi"]
    text, muted, accent = u["text"], u["muted"], u["accent"]
    red, green, yellow, blue, magenta, cyan = ansi.values()

    def tint(color, share):
        return mix(u["view"], color, share)

    styles = {}
    for color, names in ((text, "Normal Operator Others"), (accent, "Keyword ControlFlow Information"),
                         (blue, "Function Extension Attribute DataType RegionMarker"), (cyan, "Variable BuiltIn Char SpecialChar"),
                         (green, "String VerbatimString SpecialString"), (muted, "Comment CommentVar Documentation"),
                         (magenta, "Preprocessor Import Annotation Constant DecVal BaseN Float"), (red, "Warning Alert Error")):
        styles |= {name: {"text-color": color, "selected-text-color": color} for name in names.split()}
    for name in ("Keyword", "ControlFlow", "Alert"):
        styles[name]["bold"] = True
    styles["Error"]["underline"] = True
    styles["Alert"]["background-color"] = tint(red, .2)
    styles["RegionMarker"]["background-color"] = tint(blue, .16)
    write(f"org.kde.syntax-highlighting/themes/valcon-{slug}.theme", json.dumps({
        "metadata": {"name": f"Valcon {t['name']}", "revision": 1, "license": "GPL-3.0-only", "copyright": ["CAZO NET"]},
        "text-styles": styles,
        "editor-colors": {
            "BackgroundColor": u["view"], "TextSelection": tint(accent, .3), "CurrentLine": tint(text, .05),
            "IconBorder": u["view"], "Separator": tint(text, .11), "LineNumbers": tint(muted, .6), "CurrentLineNumber": accent,
            "CodeFolding": tint(accent, .16), "BracketMatching": tint(accent, .45), "IndentationLine": tint(text, .11),
            "SearchHighlight": tint(accent, .4), "ReplaceHighlight": tint(green, .35), "ModifiedLines": accent, "SavedLines": green,
            "MarkBookmark": blue, "MarkBreakpointActive": red, "MarkBreakpointReached": yellow, "MarkBreakpointDisabled": magenta,
            "MarkExecution": tint(text, .25), "MarkWarning": yellow, "MarkError": red, "SpellChecking": red,
            "TabMarker": tint(text, .2), "WordWrapMarker": tint(text, .11), "TemplateBackground": tint(text, .05),
            "TemplatePlaceholder": tint(green, .16), "TemplateFocusedPlaceholder": tint(green, .3),
            "TemplateReadOnlyPlaceholder": tint(red, .2)},
    }, indent=4) + "\n")


def main():
    layout = (HERE / "layout.js").read_text()
    for path in sorted(HERE.glob("*.toml")):
        slug, t = path.stem, tomllib.loads(path.read_text())
        scheme, ident = "Valcon" + t["name"], f"com.cazonet.valcon.{slug}"
        write(f"color-schemes/{scheme}.colors", color_scheme(t, scheme))
        konsole(t, scheme)
        editor(t, slug)
        light = t["wallpaper"]["name"]
        for folder, title, drawing in ((scheme, f"Valcon {t['name']}", line_falcon(t)),
                                       (f"Valcon{light}", f"Falcon {light.lower()}", scene(t["wallpaper"]))):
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
Image={scheme}

[kcminputrc][Mouse]
cursorTheme=breeze_cursors

[kwinrc][org.kde.kdecoration2]
library=com.cazonet.valcon
theme=Valcon

[KSplash]
Theme={ident}
""")
        write(f"{package}/contents/layouts/org.kde.plasma.desktop-layout.js", layout.replace("@WALLPAPER@", scheme))
        write(f"{package}/contents/previews/preview.svg", preview(t))


main()
