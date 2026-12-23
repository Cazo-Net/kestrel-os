"""Mouse and touchpad. KWin applies every change at once and remembers it for the device."""
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog

import mice
from system import get, get_all, kde_changed, put, read_bool, read_int, set_effect, write
from widgets import Choice, Lights, Page, Row, Slider, Switch, button, text

KWIN, PATH, DEVICE = "org.kde.KWin", "/org/kde/KWin/InputDevice", "org.kde.KWin.InputDevice"


def pointers():
    """{"mouse": [device...], "touchpad": [device...]}"""
    found = {"mouse": [], "touchpad": []}
    for name in get(KWIN, PATH, "org.kde.KWin.InputDeviceManager", "devicesSysNames"):
        device = get_all(KWIN, f"{PATH}/{name}", DEVICE)
        if device["touchpad"]:
            found["touchpad"].append(device)
        elif device["pointer"] and (device["supportsPointerAcceleration"] or device["supportsNaturalScroll"]) and not device["tabletTool"]:
            found["mouse"].append(device)
    return found


def set_all(devices, name, kind, value):
    for device in devices:
        put(KWIN, f"{PATH}/{device['sysName']}", DEVICE, name, kind, value)


class Pointer(Page):
    name, title, icon = "pointer", "Mouse and touchpad", "input-mouse-symbolic"
    also = ("mouse", "touchpad")
    note = "Speed, scrolling and taps."
    words = "mouse touchpad trackpad cursor click scroll tap gesture"
    more = (("kcm_mouse", "Mouse buttons and each mouse by itself"), ("kcm_touchpad", "Gestures and each touchpad by itself"),
            ("kcm_tablet", "Drawing tablet"), ("kcm_wacomtablet", "Wacom tablet"), ("kcm_gamecontroller", "Game controller"),
            ("kcm_cursortheme", "Look of the pointer"))

    def build(self):
        self.missing = self.card()
        self.missing.row("No mouse or touchpad found", "Connect one and it appears here.")
        self.missing.set_available(False)
        self.found = {"mouse": [], "touchpad": []}
        self.parts = {}
        for kind, title in (("touchpad", "Touchpad"), ("mouse", "Mouse")):
            card = self.card(title)
            speed = Slider(-10, 10, step=1, describe=lambda n: f"{n:+d}" if n else "0")
            rows = {"pointerAcceleration": card.row("Pointer speed", "", speed, words="sensitivity fast slow"),
                    "naturalScroll": card.row("Natural scrolling", "The page follows your fingers.", Switch(), words="reverse direction"),
                    "pointerAccelerationProfileFlat": card.row("Same speed however fast you move", "Turns acceleration off.", Switch(),
                                                               words="acceleration flat", advanced=True),
                    "leftHanded": card.row("Left-handed", "Swaps the left and right buttons.", Switch(), words="swap buttons", advanced=True)}
            if kind == "touchpad":
                rows |= {"enabled": card.row("Use the touchpad", "", Switch(), words="disable"),
                         "tapToClick": card.row("Tap to click", "", Switch()),
                         "disableWhileTyping": card.row("Ignore while typing", "", Switch(), words="palm", advanced=True),
                         "disableEventsOnExternalMouse": card.row("Off when a mouse is connected", "", Switch(), advanced=True)}
            for key, row in rows.items():
                if isinstance(row.control, Slider):
                    row.control.chosen.connect(lambda n, k=kind, p=key: self.do(lambda: set_all(self.found[k], p, "d", n / 10)))
                else:
                    row.control.chosen.connect(lambda on, k=kind, p=key: self.change(k, p, on))
            self.parts[kind] = card, rows
        self.gaming, self.kept = self.card("Kept in the mouse"), None
        self.lights = self.card().add(Lights(self))
        card = self.card("Pointer")
        self.size = card.row("Pointer size", "", Choice(((24, "Normal"), (36, "Large"), (48, "Very large"), (72, "Huge"))), words="cursor big")
        self.size.control.chosen.connect(lambda v: self.do(lambda: self.set_size(v)))
        self.shake = card.row("Shake to find the pointer", "Shaking the mouse makes the pointer large for a moment.", Switch(), words="lost locate", advanced=True)
        self.shake.control.chosen.connect(lambda on: self.do(lambda: self.set_shake(on)))

    def gaming_rows(self, found):
        """The settings that a gaming mouse keeps itself, so they stay with it on another computer."""
        for mouse in found:
            of = mouse["name"] if len(found) > 1 else ""
            if len(mouse["can"]) > 1:
                steps = Choice((n, f"{n} DPI") for n in mouse["can"])
                steps.show_value(mouse["dots"], f"{mouse['dots']} DPI")
                steps.chosen.connect(lambda n, m=mouse: self.do(lambda: mice.set_dots(m, n)))
                yield Row("Sensitivity", of or "How far the pointer goes for each inch of the mouse.", steps, words="dpi speed gaming")
            if len(mouse["rates"]) > 1:
                rate = Choice((n, f"{n} times") for n in mouse["rates"])
                rate.show_value(mouse["rate"], f"{mouse['rate']} times")
                rate.chosen.connect(lambda n, m=mouse: self.do(lambda: mice.set_rate(m, n)))
                yield Row("Reports per second", of or "More is smoother in games, and uses more battery.", rate, words="polling report rate hz")
            if mouse.get("battery") is not None:
                yield Row("Battery", of, text(f"{mouse['battery']} %"), words="charge wireless")
            if len(mouse["modes"]) > 1:
                light = Choice((n, mice.LIGHTS[n]) for n in mouse["modes"])
                light.show_value(mouse["light"], "Another effect")
                light.chosen.connect(lambda n, m=mouse: self.do(lambda: mice.set_light(m, n)))
                yield Row("Lights", of, light, words="rgb led color")
            if mouse["colorful"] and mouse["light"] in mice.COLORED:
                yield Row("Color of the lights", of, button("Choose", lambda m=mouse: self.pick_color(m)), words="rgb led")

    def pick_color(self, mouse):
        color = QColorDialog.getColor(QColor(*mouse["color"]), self, "Color of the lights")
        if color.isValid():
            self.do(lambda: mice.set_light(mouse, mouse["light"], color.getRgb()[:3]))

    def set_size(self, pixels):
        write("kcminputrc", "Mouse", "cursorSize", pixels)
        kde_changed(5)

    def set_shake(self, on):
        set_effect("shakecursor", on)

    def change(self, kind, name, on):
        if name == "enabled" and not on and not self.found["mouse"]:
            if not self.sure("Turn the touchpad off?", "No mouse is connected, so only the keyboard is left to turn it on again.", "Turn off"):
                self.refresh()
                return

        def work():
            if name == "pointerAccelerationProfileFlat" and not on:
                set_all(self.found[kind], "pointerAccelerationProfileAdaptive", "b", True)
            else:
                set_all(self.found[kind], name, "b", on)
        self.do(work)

    def load(self):
        found = pointers()
        return {**found, "own": mice.mice() if found["mouse"] else [], "bright": mice.bright(),
                "size": read_int("kcminputrc", "Mouse", "cursorSize", default=24), "shake": read_bool("kwinrc", "Plugins", "shakecursorEnabled", default=True)}

    def show_state(self, state):
        supports = {"tapToClick": lambda d: d["tapFingerCount"] > 0, "naturalScroll": lambda d: d["supportsNaturalScroll"],
                    "leftHanded": lambda d: d["supportsLeftHanded"], "disableWhileTyping": lambda d: d["supportsDisableWhileTyping"],
                    "disableEventsOnExternalMouse": lambda d: d["supportsDisableEventsOnExternalMouse"],
                    "pointerAcceleration": lambda d: d["supportsPointerAcceleration"],
                    "pointerAccelerationProfileFlat": lambda d: d["supportsPointerAccelerationProfileFlat"]}
        for kind, (card, rows) in self.parts.items():
            self.found[kind] = state[kind]
            card.set_available(state[kind])
            for key, row in rows.items():
                able = [d for d in state[kind] if supports.get(key, lambda _d: True)(d)]
                row.set_available(able)
                if able:
                    value = able[0][key]
                    row.control.show_value(round(value * 10) if key == "pointerAcceleration" else value)
        if state["own"] != self.kept and not any(row.busy() for row in self.gaming.rows):
            self.kept = state["own"]
            self.gaming.replace_rows(self.gaming_rows(self.kept))
        self.lights.show_makers(state["bright"])
        self.missing.set_available(not state["mouse"] and not state["touchpad"])
        self.size.control.show_value(state["size"], f"{state['size']} pixels")
        self.shake.control.show_value(state["shake"])
