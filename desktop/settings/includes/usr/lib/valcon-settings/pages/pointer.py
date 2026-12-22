"""Mouse and touchpad. KWin applies every change at once and remembers it for the device."""
from system import get, get_all, kde_changed, put, read_bool, read_int, reload_kwin, write
from widgets import Choice, Page, Slider, Switch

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
        card = self.card("Pointer")
        self.size = card.row("Pointer size", "", Choice(((24, "Normal"), (36, "Large"), (48, "Very large"), (72, "Huge"))), words="cursor big")
        self.size.control.chosen.connect(lambda v: self.do(lambda: self.set_size(v)))
        self.shake = card.row("Shake to find the pointer", "Shaking the mouse makes the pointer large for a moment.", Switch(), words="lost locate", advanced=True)
        self.shake.control.chosen.connect(lambda on: self.do(lambda: self.set_shake(on)))

    def set_size(self, pixels):
        write("kcminputrc", "Mouse", "cursorSize", pixels)
        kde_changed(5)

    def set_shake(self, on):
        write("kwinrc", "Plugins", "shakecursorEnabled", on)
        reload_kwin()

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
        return {**pointers(), "size": read_int("kcminputrc", "Mouse", "cursorSize", default=24),
                "shake": read_bool("kwinrc", "Plugins", "shakecursorEnabled", default=True)}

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
        self.missing.set_available(not state["mouse"] and not state["touchpad"])
        self.size.control.show_value(state["size"], f"{state['size']} pixels")
        self.shake.control.show_value(state["shake"])
