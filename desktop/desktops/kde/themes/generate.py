#!/usr/bin/env python3
"""Turn each palette in this folder into a complete Plasma theme.

usage: generate.py OUTPUT_DIR

For every NAME.toml this writes a color scheme, a Konsole profile, a wallpaper (SVG) and
a global theme that ties them together. To add a theme, add a .toml file.
"""
import json
import pathlib
import sys
import tomllib

from drawing import HEIGHT, WIDTH, mix, rgb, scene, svg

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


def preview(t):
    """The wallpaper with a simple drawing of the bar and a window."""
    u = t["ui"]
    lines = "".join(f'<rect x="960" y="{860 + i * 130}" width="{w}" height="40" fill="{c}"/>'
                    for i, (w, c) in enumerate(((760, u["accent"]), (1500, u["muted"]), (1160, u["muted"]))))
    entries = "".join(f'<rect x="110" y="{460 + i * 230}" width="80" height="80" fill="{c}"/>'
                      for i, c in enumerate((u["on_accent"], *[u["muted"]] * 5)))
    return svg(scene(t["wallpaper"]) + f'''<rect width="300" height="{HEIGHT}" fill="{u["window"]}"/>
<path d="M0 385 H300 V560 L245 615 H0 Z" fill="{u["accent"]}"/>{entries}
<rect x="780" y="440" width="2200" height="1240" fill="{u["window"]}" stroke="{u["accent"]}" stroke-width="10"/>
<rect x="785" y="445" width="2190" height="190" fill="{toward_text(t, .04)}"/>
<path d="M785 445 H1480 L1580 635 H785 Z" fill="{u["accent"]}"/>
{lines}
''', 960, 540)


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
        # Yellow stays the same because the prompt uses it in bold.
        bright = c if name in ("Background", "Color3") else mix(c, u["muted"], .6) if name == "Color0" else mix(c, toward, .3)
        text += f"[{name}]\nColor={kde(c)}\n\n[{name}Intense]\nColor={kde(bright)}\n\n"
    write(f"konsole/{scheme}.colorscheme",
          text + f"[General]\nDescription=Valcon {t['name']}\nOpacity=1\nBlur=false\n")
    write(f"konsole/{scheme}.profile",
          f"[Appearance]\nColorScheme={scheme}\nFont=JetBrains Mono,11.25,-1,5,400,0,0,0,0,0,0,0,0,0,0,1\nLineSpacing=5\n\n"
          f"[General]\nName={scheme}\nParent=FALLBACK/\nLocalTabTitleFormat=%d\nTerminalColumns=110\nTerminalRows=20\nTerminalMargin=18\n\n[Scrolling]\nScrollBarPosition=2\nHighlightScrolledLines=false\n\n"
          "[Interaction Options]\nAutoCopySelectedText=true\n")


def main():
    layout = (HERE / "layout.js").read_text()
    for path in sorted(HERE.glob("*.toml")):
        slug, t = path.stem, tomllib.loads(path.read_text())
        scheme, ident = "Valcon" + t["name"], f"com.cazonet.valcon.{slug}"
        write(f"color-schemes/{scheme}.colors", color_scheme(t, scheme))
        konsole(t, scheme)
        write(f"wallpapers/{scheme}/contents/images/3840x2160.svg", svg(scene(t["wallpaper"])))
        write(f"wallpapers/{scheme}/metadata.json", json.dumps({"KPlugin": {
            "Authors": [{"Name": "CAZO NET"}], "License": "GPL-3.0-only", "Id": scheme, "Name": f"Valcon {t['name']}"}}, indent=4) + "\n")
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
name=valcon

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
