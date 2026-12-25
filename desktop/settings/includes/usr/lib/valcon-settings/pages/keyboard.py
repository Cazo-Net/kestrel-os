"""Keyboard layouts, repeat speed and shortcuts."""
import pathlib
import re

import mice
import scripts
from system import as_admin, open_app, read, read_int, run, write
from widgets import Choice, Lights, Page, Row, Slider, button

RULES = pathlib.Path("/usr/share/X11/xkb/rules/evdev.lst")
SWITCHES = (("", "No shortcut"), ("grp:alt_shift_toggle", "Alt+Shift"), ("grp:ctrl_shift_toggle", "Ctrl+Shift"),
            ("grp:win_space_toggle", "Meta+Space"), ("grp:caps_toggle", "Caps Lock"), ("grp:toggle", "Right Alt"))
CAPS = (("", "Caps Lock"), ("caps:escape", "Escape"), ("ctrl:nocaps", "Ctrl"), ("caps:swapescape", "Swapped with Escape"), ("caps:none", "Nothing"))


def layouts():
    """Every layout as {code: name}, and every variant as {(code, variant): name}."""
    plain, variants, part = {}, {}, ""
    for line in RULES.read_text().splitlines():
        if line.startswith("!"):
            part = line[1:].strip()
        elif line.strip() and part == "layout":
            code, name = line.split(maxsplit=1)
            plain[code] = name
        elif line.strip() and part == "variant" and (found := re.match(r"\s*(\S+)\s+([^:\s]+): (.+)", line)):
            variants[found[2], found[1]] = found[3]
    plain.pop("custom", None)
    return plain, variants


def current():
    """[(layout, variant)], the first one is active after login."""
    codes = read("kxkbrc", "Layout", "LayoutList") if read("kxkbrc", "Layout", "Use") == "true" else ""
    if not codes:
        system = dict(re.findall(r'^XKB(\w+)="?([^"\n]*)', pathlib.Path("/etc/default/keyboard").read_text(), re.M))
        codes, variants = system.get("LAYOUT") or "us", system.get("VARIANT", "")
    else:
        variants = read("kxkbrc", "Layout", "VariantList")
    codes, variants = codes.split(","), variants.split(",")
    return [(code, variants[i] if i < len(variants) else "") for i, code in enumerate(codes)]


def set_layouts(chosen):
    write("kxkbrc", "Layout", "LayoutList", ",".join(code for code, _variant in chosen))
    write("kxkbrc", "Layout", "VariantList", ",".join(variant for _code, variant in chosen))
    write("kxkbrc", "Layout", "Use", True)
    reload()


def options():
    return [option for option in read("kxkbrc", "Layout", "Options").split(",") if option]


def set_option(prefixes, value):
    """Set one option and keep the others."""
    kept = [option for option in options() if not option.startswith(prefixes)]
    write("kxkbrc", "Layout", "Options", ",".join(kept + [value] * bool(value)))
    write("kxkbrc", "Layout", "ResetOldOptions", True)
    if read("kxkbrc", "Layout", "Use") != "true":
        set_layouts(current())
    reload()


def add_layout(chosen, key):
    """The second layout brings a shortcut, so that a person can change between the two right away."""
    if len(chosen) == 1 and not any(option.startswith("grp:") for option in options()):
        set_option("grp:", "grp:alt_shift_toggle")
    set_layouts([*chosen, key])


def reload():
    run("busctl", "--user", "emit", "/Layouts", "org.kde.keyboard", "reloadConfig")


class Keyboard(Page):
    name, title, icon, again = "keyboard", "Keyboard", "input-keyboard-symbolic", 0
    also = ("layout", "shortcuts")
    note = "Languages, typing and shortcuts."
    words = "keys typing layout language input shortcut"
    more = (("kcm_keyboard", "All keyboard options"), ("kcm_keys", "Every shortcut"), ("kcm_fcitx5", "More languages, and how each one works"), ("kcm_virtualkeyboard", "On-screen keyboard"),
            ("kcm_workspace", "Clicks and scrolling"))

    def build(self):
        self.plain, self.variants = layouts()
        self.list = self.card("Layouts")
        add = self.card()
        choices = sorted([((code, ""), name) for code, name in self.plain.items()] + [(key, name) for key, name in self.variants.items()],
                         key=lambda item: item[1].lower())
        self.add = add.row("Add a layout", "Type the first letters of a language to jump to it.", Choice(choices), words="language input keymap")
        self.add.control.setCurrentIndex(-1)
        self.add.control.setPlaceholderText("Choose")
        self.add.control.chosen.connect(self.add_layout)
        self.toggle = add.row("Switch layouts with", "", Choice(SWITCHES), words="shortcut language toggle")
        self.toggle.control.chosen.connect(lambda v: self.do(lambda: set_option("grp:", v)))
        self.script = add.row("Chinese, Japanese, Korean, Vietnamese", "", Choice([("", "Off"), *scripts.KINDS.items()]),
                              words="ime input method pinyin zhuyin bopomofo hanzi kanji kana hangul fcitx telex")
        self.script.control.chosen.connect(self.set_script)
        card = self.card("Typing")
        self.delay = card.row("Delay before a key repeats", "", Slider(150, 1000, step=50, unit=" ms"), words="repeat hold", advanced=True)
        self.delay.control.chosen.connect(lambda n: self.do(lambda: write("kcminputrc", "Keyboard", "RepeatDelay", n)))
        self.rate = card.row("Repeat speed", "", Slider(5, 80, step=5, unit=" per second"), words="repeat")
        self.rate.control.chosen.connect(lambda n: self.do(lambda: write("kcminputrc", "Keyboard", "RepeatRate", n)))
        self.numbers = card.row("Num Lock at login", "", Choice(((0, "On"), (1, "Off"), (2, "Leave as it was"))), words="numlock number pad", advanced=True)
        self.numbers.control.chosen.connect(lambda v: self.do(lambda: write("kcminputrc", "Keyboard", "NumLock", v)))
        self.caps = card.row("The Caps Lock key is", "", Choice(CAPS), words="capslock remap ctrl escape", advanced=True)
        self.caps.control.chosen.connect(lambda v: self.do(lambda: set_option(("caps:", "ctrl:nocaps"), v)))
        self.lights = card.add(Lights(self))
        card = self.card("Shortcuts")
        card.row("Valcon's shortcuts", "Windows, workspaces, terminal and launcher.",
                 button("Show", lambda: self.do(lambda: open_app("valcon-customize", "shortcuts"))), words="hotkey keybinding")

    def load(self):
        return {"layouts": current(), "options": options(), "delay": read_int("kcminputrc", "Keyboard", "RepeatDelay", default=600),
                "rate": read_int("kcminputrc", "Keyboard", "RepeatRate", default=25),
                "numbers": read_int("kcminputrc", "Keyboard", "NumLock", default=2), "bright": mice.bright(),
                "script": scripts.current(read("kwinrc", "Wayland", "InputMethod"))}

    def show_state(self, state):
        chosen = self.chosen = state["layouts"]
        self.list.replace_rows([self.layout_row(i, key) for i, key in enumerate(chosen)])
        self.add.control.setCurrentIndex(-1)
        self.toggle.set_available(len(chosen) > 1)
        shortcut = next((o for o in state["options"] if o.startswith("grp:")), "")
        self.toggle.control.show_value(shortcut, "Another shortcut")
        self.toggle.set_note("Alt+Space still opens the search." if shortcut == "grp:win_space_toggle" else "Or click its short name in the bar at the top.")
        self.script.control.show_value(state["script"], "Set in Fcitx")
        self.script.set_note("Ctrl+Space changes between it and the usual letters." if state["script"] else "Type them with the usual keys.")
        self.caps.control.show_value(next((o for o in state["options"] if o.startswith(("caps:", "ctrl:nocaps"))), ""), "Something else")
        self.delay.control.show_value(state["delay"])
        self.rate.control.show_value(state["rate"])
        self.numbers.control.show_value(state["numbers"])
        self.lights.show_makers(state["bright"])

    def layout_row(self, i, key):
        name = self.variants.get(key) if key[1] else self.plain.get(key[0])
        row = Row(name or "-".join(key), "Used after login" if i == 0 and len(self.chosen) > 1 else "", icon="keyboard")
        rest = [other for other in self.chosen if other != key]
        if i:
            row.line.addWidget(button("Use first", lambda: self.do(lambda: set_layouts([key, *rest]))))
        if rest:
            row.line.addWidget(button("Remove", lambda: self.do(lambda: set_layouts(rest))))
        return row

    def set_script(self, kind):
        def work():
            if kind and not scripts.ready(kind):
                as_admin("typing", kind)
            scripts.choose(kind, "-".join(part for part in self.chosen[0] if part))
        if kind and not scripts.ready(kind):
            self.script.set_note("Installing it. This can take a minute.")
        self.do(work)

    def add_layout(self, key):
        if len(self.chosen) >= 4:
            self.say("Four layouts are the most that can be switched between. Remove one first.")
        elif tuple(key) not in self.chosen:
            self.do(lambda: add_layout(self.chosen, tuple(key)))
        self.add.control.setCurrentIndex(-1)
