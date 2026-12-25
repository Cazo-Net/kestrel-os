"""Help with seeing, hearing and typing."""

import os
import pathlib

import scripts
from system import has, open_app, read, read_bool, read_int, run, set_effect, write
from widgets import Choice, Page, Switch

from pages.appearance import animations, set_animations, set_text_size, text_size

FILTERS = ((None, "Off"), (0, "Red weakness (protan)"), (1, "Green weakness (deutan)"), (2, "Blue weakness (tritan)"), (3, "Shades of gray"))


def effect(name):
    return read_bool("kwinrc", "Plugins", f"{name}Enabled")


def set_filter(mode):
    if mode is not None:
        write("kwinrc", "Effect-colorblindnesscorrection", "Mode", mode)
    if mode is not None and effect("colorblindnesscorrection"):
        set_effect("colorblindnesscorrection", False)   # the effect reads its mode when it starts
    set_effect("colorblindnesscorrection", mode is not None)


def drawable(name):
    """KWin draws some effects only on the graphics chip. On a computer without one they do nothing."""
    return run("qdbus6", "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.isEffectSupported", name, check=False) == "true"


def set_access(group, key, on):
    """KWin watches the file for the keyboard. kaccess, which does the rest, reads it when it is started once more."""
    write("kaccessrc", group, key, on)
    if group in ("ScreenReader", "Bell"):
        open_app("kaccess")


def reading():
    """Meta+Alt+S turns the reader off without a word in kaccessrc, so this asks where Orca looks."""
    return run("gsettings", "get", "org.gnome.desktop.a11y.applications", "screen-reader-enabled") == "true"


KEYBOARD_NOTE = "Comes when you touch a place to write in. After the next login, also when you click it."
# Plasma 6.3's KWin cannot do this on Wayland yet. The row shows once an update brings it.
SLOW = pathlib.Path("/usr/lib/x86_64-linux-gnu/qt6/plugins/kwin/plugins/SlowKeysPlugin.so")


class Accessibility(Page):
    name, title, icon = "accessibility", "Accessibility", "preferences-desktop-accessibility-symbolic"
    also = ("text-size", "screen-reader", "magnifier")
    note = "Help with seeing, hearing and typing."
    words = "disability blind vision hearing help assistive"
    more = (("kcm_access", "All accessibility options"), ("kcm_kwin_effects", "Magnifier options"))

    def build(self):
        card = self.card("Seeing")
        self.text = card.row("Text size", "Web pages have their own size: Ctrl and + in the browser.", Choice(((9, "Small"), (11, "Normal"), (13, "Large"), (15, "Very large"), (18, "Huge"))), words="font bigger letters")
        self.text.control.chosen.connect(lambda v: self.do(lambda: set_text_size(v)))
        self.zoom = card.row("Magnifier", "Meta and + zooms in, Meta and - zooms out.", Switch(), words="zoom enlarge")
        self.zoom.control.chosen.connect(lambda on: self.do(lambda: set_effect("zoom", on)))
        self.reader = card.row("Screen reader", "Reads out what is on the screen. Turn it off again with Meta+Alt+S.", Switch(), words="orca speech voice blind narrator")
        self.reader.control.chosen.connect(lambda on: self.do(lambda: set_access("ScreenReader", "Enabled", on)))
        self.filter = card.row("Color filter", "", Choice(FILTERS), words="color blind daltonism grayscale")
        self.filter.control.chosen.connect(lambda v: self.do(lambda: set_filter(v)))
        self.still = card.row("Less movement", "Turns animations off.", Switch(), words="reduce motion animation")
        self.still.control.chosen.connect(lambda on: self.do(lambda: set_animations(0.0 if on else 0.75)))
        card = self.card("Hearing")
        self.flash = card.row("Flash the screen instead of a beep", "", Switch(), words="visual bell deaf")
        self.flash.control.chosen.connect(lambda on: self.do(lambda: set_access("Bell", "VisibleBell", on)))
        card = self.card("Typing and pointing")
        self.screen_keys = card.row("Keyboard on the screen", KEYBOARD_NOTE, Switch(), words="on-screen virtual touch osk tablet type with mouse")
        self.screen_keys.control.chosen.connect(lambda on: self.do(lambda: scripts.show_keyboard(on)))
        self.sticky = card.row("Press shortcut keys one after another", "Ctrl, Alt, Shift and Meta stay down until the next key.", Switch(), words="sticky keys")
        self.sticky.control.chosen.connect(lambda on: self.do(lambda: set_access("Keyboard", "StickyKeys", on)))
        self.slow = card.row("Ignore short presses", "A key has to be held for a moment.", Switch(), words="slow filter keys tremor")
        self.slow.control.chosen.connect(lambda on: self.do(lambda: set_access("Keyboard", "SlowKeys", on)))
        self.bounce = card.row("Ignore repeated presses", "", Switch(), words="bounce filter keys tremor")
        self.bounce.control.chosen.connect(lambda on: self.do(lambda: set_access("Keyboard", "BounceKeys", on)))
        self.keys = card.row("Move the pointer with the number pad", "", Switch(), words="mouse keys numpad")
        self.keys.control.chosen.connect(lambda on: self.do(lambda: set_access("Mouse", "MouseKeys", on)))

    def load(self):
        return {"text": text_size(), "zoom": read_bool("kwinrc", "Plugins", "zoomEnabled", default=True),
                "keyboard": read("kwinrc", "Wayland", "InputMethod"), "filters": drawable("colorblindnesscorrection"), "bell": drawable("systembell"),
                "reader": reading() if has("orca") else None,
                "filter": read_int("kwinrc", "Effect-colorblindnesscorrection", "Mode") if effect("colorblindnesscorrection") else None,
                "still": animations() == 0, "flash": read_bool("kaccessrc", "Bell", "VisibleBell"),
                "sticky": read_bool("kaccessrc", "Keyboard", "StickyKeys"), "slow": read_bool("kaccessrc", "Keyboard", "SlowKeys"),
                "bounce": read_bool("kaccessrc", "Keyboard", "BounceKeys"), "keys": read_bool("kaccessrc", "Mouse", "MouseKeys")}

    def show_state(self, state):
        self.reader.set_available(state["reader"] is not None)
        # Without 3D graphics KWin's magnifier stops the whole picture, see valcon-graphics.sh.
        self.zoom.set_available(os.environ.get("VALCON_GRAPHICS") != "software")
        self.filter.set_available(state["filters"])
        self.flash.set_available(state["bell"])
        self.slow.set_available(SLOW.exists())
        self.screen_keys.set_available(scripts.SCREEN_KEYBOARD.exists())
        self.screen_keys.control.show_value(state["keyboard"].endswith(scripts.SCREEN_KEYBOARD.name))
        self.screen_keys.set_note("Takes the place of Fcitx, with which you type now." if scripts.current(state["keyboard"]) else KEYBOARD_NOTE)
        self.text.control.show_value(state["text"], f"{state['text']} points")
        self.filter.control.setCurrentIndex(next((i for i, (mode, _w) in enumerate(FILTERS) if mode == state["filter"]), -1))
        for key in ("zoom", "reader", "still", "flash", "sticky", "slow", "bounce", "keys"):
            getattr(self, key).control.show_value(state[key])
