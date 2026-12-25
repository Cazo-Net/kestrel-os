"""Screens, brightness and night light. KWin and Plasma's power service do the work."""
import json
import math
import pathlib

from PySide6.QtCore import QTime, QTimer
from PySide6.QtWidgets import QMessageBox, QTimeEdit

from system import Failed, NoAnswer, as_root, call, get, get_all, has, open_app, read, read_bool, read_int, run, write
from widgets import Choice, Page, Row, Slider, Switch, button, in_background

BRIGHT = "org.kde.ScreenBrightness"
BRIGHT_PATH = "/org/kde/ScreenBrightness"
KEEP = 15   # seconds to confirm a change that could leave the screen black
TURNS = ((1, "Normal"), (2, "Turned left"), (4, "Upside down"), (8, "Turned right"))
TURN_NAMES = {1: "none", 2: "left", 4: "inverted", 8: "right"}
SCALES = (1, 1.25, 1.5, 1.75, 2, 2.5, 3)
PLACES = (("right", "Right of the main screen"), ("left", "Left of the main screen"), ("above", "Above the main screen"), ("below", "Below the main screen"))
PLUGS = (("HDMI", "HDMI"), ("DP", "DisplayPort"), ("DVI", "DVI"), ("VGA", "VGA"))
MODES = (("off", "Off"), ("Times", "At set times"), ("Constant", "Always on"), ("Automatic", "Sunset to sunrise"))

GRAPHICS = "/usr/bin/valcon-graphics"
VARY = (("never", "Off"), ("automatic", "Full-screen programs"), ("always", "Always"))
VARY_NAMES = {0: "never", 1: "always", 2: "automatic"}

REST_TOOL = "/usr/lib/valcon-settings/screen-rest"
REST_OFF = pathlib.Path("/etc/default/grub.d/valcon-screen-rest.cfg")
DRM = pathlib.Path("/sys/class/drm")
CMDLINE = pathlib.Path("/proc/cmdline")
GRUB = pathlib.Path("/boot/grub/grub.cfg")


def resting():
    """(may rest from the next start on, may rest now), or None without a built-in screen whose driver knows it, and on the live system."""
    drivers = {(screen / "device/device/driver").resolve().name for screen in DRM.glob("card*-eDP-*")}
    if not drivers & {"amdgpu", "i915", "xe"} or not GRUB.exists():
        return None
    return not REST_OFF.exists(), "amdgpu.dcdebugmask=0x410" not in CMDLINE.read_text().split()


def doctor(*changes):
    """kscreen-doctor waits for ever when KWin is too busy to answer it at once, so ask again after a few seconds."""
    for _ in range(5):
        try:
            return run("kscreen-doctor", *changes, timeout=6)
        except NoAnswer:
            pass
    raise Failed("The desktop is too busy to answer about the screens. This page asks again by itself.")


def screens():
    return [output for output in json.loads(doctor("-j"))["outputs"] if output["connected"]]


def shown_mode(screen):
    return next((m for m in screen["modes"] if m["id"] == screen["currentModeId"]), None)


def size(mode):
    return mode["size"]["width"], mode["size"]["height"]


def area(screen):
    """Where a screen lies on the desktop and how large it is there: x, y, width, height."""
    mode, place = shown_mode(screen), screen["pos"]
    if not screen["enabled"] or mode is None:
        return place["x"], place["y"], 0, 0
    wide, high = size(mode)
    if screen["rotation"] in (2, 8):
        wide, high = high, wide
    return place["x"], place["y"], int(wide / screen["scale"] + .5), int(high / screen["scale"] + .5)


def common(a, b):
    """How much two areas overlap from left to right and from top to bottom. A gap is negative."""
    return min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])


def reachable(areas):
    """The screens that the pointer can get to from the first one. One point in common is not enough."""
    found = [*areas][:1]
    for name in found:   # grows while it runs
        found += [n for n in areas if n not in found and min(shared := common(areas[name], areas[n])) >= 0 and max(shared) > 0]
    return found


def bring_back(areas):
    """Move the screens that lost touch along the edge they shared, until they lie beside another one again."""
    while len(near := reachable(areas)) < len(areas):
        lost = {n: areas[n] for n in areas if n not in near}
        group = reachable(lost)
        ways = []
        for mine in group:
            for other in near:
                a, b = areas[mine], areas[other]
                shared = common(a, b)
                for along in 0, 1:                 # 1: they stand side by side, so this one moves up or down
                    if shared[1 - along] != 0:
                        continue
                    most = min(a[2 + along], b[2 + along])
                    while most > 0:                # less than the whole edge, where another screen is in the way
                        step = most - shared[along]
                        if a[along] > b[along]:
                            step = -step
                        moved = {n: tuple(v + step * (i == along) for i, v in enumerate(areas[n])) for n in group}
                        if not any(min(common(place, areas[n])) > 0 for place in moved.values() for n in near):
                            ways.append((abs(step), moved))
                            break
                        most //= 2
        if not ways:                               # no edge in common: put them at the right end, like a new screen
            end = max((areas[n] for n in near), key=lambda place: place[0] + place[2])
            first = min((areas[n] for n in group), key=lambda place: place[0])
            right, down = end[0] + end[2] - first[0], end[1] - first[1]
            ways = [(0, {n: (areas[n][0] + right, areas[n][1] + down, *areas[n][2:]) for n in group})]
        areas.update(min(ways, key=lambda way: way[0])[1])


def side_by_side(everything, name, new):
    """Changes that keep the screens beside each other when the one with this name gets new values. KWin leaves
    the others where they are, and the pointer can't cross a gap between two screens."""
    screen = next(s for s in everything if s["name"] == name)
    others = {s["name"]: area(s) for s in everything if s["enabled"] and s is not screen}
    if new.get("enabled"):
        x, y, wide, _high = max(others.values(), key=lambda place: place[0] + place[2], default=(0, 0, 0, 0))
        return [f"output.{name}.position.{x + wide},{y}"]
    x, y, wide, high = before = area(screen)
    _x, _y, new_wide, new_high = after = area({**screen, **new})
    areas = {name: after} if new_wide else {}
    for other, (left, top, *extent) in others.items():
        areas[other] = (left + (new_wide - wide if left >= x + wide else 0), top + (new_high - high if top >= y + high else 0), *extent)
    if len(reachable({name: before, **others})) == len(others) + 1:
        bring_back(areas)
    # Nothing may lie left of or above the start of the desktop, unless it did before.
    old = {name: before, **others}
    right, down = (max(0, min(0, *(place[i] for place in old.values())) - min(place[i] for place in areas.values())) for i in (0, 1))
    return [f"output.{n}.position.{place[0] + right},{place[1] + down}" for n, place in areas.items()
            if (place[0] + right, place[1] + down) != old[n][:2]]


def model(name):
    """What a screen calls itself in its data (EDID), or nothing."""
    for path in DRM.glob(f"card*-{name}/edid"):
        try:
            data = path.read_bytes()
        except OSError:
            continue
        for part in (data[at:at + 18] for at in (54, 72, 90, 108)):
            if part[:4] == b"\0\0\0\xfc":
                return "".join(chr(c) for c in part[5:].split(b"\n")[0] if 32 <= c < 127).strip()
    return ""


def titles(names):
    """{name: what people call it}, for names of plugs such as HDMI-A-1."""
    found = {}
    for name in names:
        plug = next((words for start, words in PLUGS if name.startswith(start)), "")
        if name.startswith(("eDP", "LVDS", "DSI")):
            found[name] = "Built-in screen"
        elif known := model(name):
            found[name] = f"{known} ({plug})" if plug else known
        else:
            found[name] = f"{plug} screen" if plug else f"Screen {name}"
    return {name: f"{words}, {name}" if [*found.values()].count(words) > 1 else words for name, words in found.items()}


def in_order(everything):
    """The screens with the main one first, and those that are off last."""
    return sorted(everything, key=lambda s: (not s["enabled"], s["priority"]))


def best(modes):
    return max(modes, key=lambda m: (math.prod(size(m)), m["refreshRate"] or 0))


def usual(screen):
    """The mode that a screen was made for."""
    preferred = [size(m) for m in screen["modes"] if m["id"] in screen.get("preferredModes", ())]
    return best([m for m in screen["modes"] if not preferred or size(m) == preferred[0]])


def same_picture(first, second):
    """Whether a screen shows (nearly) all of what another one shows."""
    a, b = area(first), area(second)
    wide, high = common(a, b)
    return min(wide, high) > 0 and wide * high > .5 * max(a[2] * a[3], b[2] * b[3])


def together(everything):
    """How the screens work together: "extend", "mirror", or the name of the only one in use."""
    on = [s for s in in_order(everything) if s["enabled"]]
    if len(on) == 1:
        return on[0]["name"]
    return "mirror" if on and all(same_picture(on[0], s) for s in on[1:]) else "extend"


def mirror(everything):
    """Changes that put the same picture on every screen."""
    first, *others = in_order(everything)
    mode, scale = shown_mode(first) or usual(first), first["scale"]
    shape = size(mode)[0] / size(mode)[1]
    chosen = {}
    for screen in others:
        alike = [m for m in screen["modes"] if abs(size(m)[0] / size(m)[1] / shape - 1) < .01]
        if screen["rotation"] == first["rotation"] and alike:
            chosen[screen["name"]] = best(alike)
    shared = set.intersection(*({size(m) for m in s["modes"]} for s in everything))
    if len(chosen) < len(others) and shared:    # a projector of another shape: a size that all of them have
        wanted = max(shared, key=math.prod)
        chosen = {s["name"]: best([m for m in s["modes"] if size(m) == wanted]) for s in others}
        scale = max(1, round(4 * scale * wanted[0] / size(mode)[0]) / 4)
        mode = best([m for m in first["modes"] if size(m) == wanted])
    name = f"output.{first['name']}"
    changes = [f"{name}.enable", f"{name}.mode.{mode['id']}", f"{name}.scale.{scale}", f"{name}.position.0,0", f"{name}.priority.1"]
    whole = area({**first, "enabled": True, "currentModeId": mode["id"], "scale": scale})
    for number, screen in enumerate(others, 2):
        name, mode = f"output.{screen['name']}", chosen.get(screen["name"]) or usual(screen)
        wide, high = area({**screen, "enabled": True, "currentModeId": mode["id"], "scale": 1})[2:]
        # Rounded up to KWin's steps, so that the picture is never larger than that of the first screen.
        fit = math.ceil(max(wide / whole[2], high / whole[3]) * 120 - .001) / 120
        x, y = int((whole[2] - wide / fit) / 2), int((whole[3] - high / fit) / 2)
        changes += [f"{name}.enable", f"{name}.mode.{mode['id']}", f"{name}.scale.{fit:.6f}", f"{name}.position.{x},{y}", f"{name}.priority.{number}"]
    return changes


def extend(everything):
    """Changes that put all screens beside each other, the main one at the left."""
    changes, x = [], 0
    mirrored = together(everything) == "mirror"
    for number, screen in enumerate(in_order(everything), 1):
        name = f"output.{screen['name']}"
        mode = usual(screen) if mirrored or not screen["enabled"] else shown_mode(screen)
        scale = max(1, screen["scale"])
        if mirrored and number == 1:
            scale = max(1, round(4 * scale * size(mode)[0] / size(shown_mode(screen))[0]) / 4)
        elif mirrored:      # its size was only right for the same picture
            scale = max(1, size(mode)[0] // 1920)
        changes += [f"{name}.enable", f"{name}.mode.{mode['id']}", f"{name}.scale.{scale}", f"{name}.position.{x},0", f"{name}.priority.{number}"]
        x += area({**screen, "enabled": True, "currentModeId": mode["id"], "scale": scale})[2]
    return changes


def only(everything, name):
    screen = next(s for s in everything if s["name"] == name)
    mode = shown_mode(screen) if together(everything) == "extend" and screen["enabled"] else usual(screen)
    return [f"output.{name}.enable", f"output.{name}.mode.{mode['id']}", f"output.{name}.scale.{max(1, screen['scale'])}", f"output.{name}.position.0,0",
            f"output.{name}.priority.1", *(f"output.{s['name']}.disable" for s in everything if s is not screen)]


def place(first, second):
    """On which side of the first screen the second one stands."""
    a, b = area(first), area(second)
    wide, high = common(a, b)
    if wide > high:
        return "above" if b[1] < a[1] else "below"
    return "left" if b[0] < a[0] else "right"


def put(first, second, side):
    """Changes that put the second screen on a side of the first one."""
    a, b = area(first), area(second)
    x, y = {"right": (a[2], 0), "left": (-b[2], 0), "above": (0, -b[3]), "below": (0, a[3])}[side]
    right, down = max(0, -x), max(0, -y)       # the desktop starts at 0,0
    return [f"output.{first['name']}.position.{right},{down}", f"output.{second['name']}.position.{x + right},{y + down}"]


def as_now(everything):
    """Changes that bring back how the screens are now."""
    changes = []
    for screen in everything:
        name = f"output.{screen['name']}"
        if not screen["enabled"]:
            changes.append(f"{name}.disable")
            continue
        changes += [f"{name}.enable", f"{name}.mode.{screen['currentModeId']}", f"{name}.scale.{screen['scale']}",
                    f"{name}.rotation.{TURN_NAMES.get(screen['rotation'], 'none')}", f"{name}.position.{screen['pos']['x']},{screen['pos']['y']}"]
        if screen.get("vrrPolicy") in VARY_NAMES:
            changes.append(f"{name}.vrrpolicy.{VARY_NAMES[screen['vrrPolicy']]}")
    # The main screen is the first one. A screen that was off has lost its place in this order.
    order = sorted((s for s in everything if s["enabled"]), key=lambda s: s["priority"])
    return changes + [f"output.{screen['name']}.priority.{i}" for i, screen in enumerate(order, 1)]


def lights():
    """[(id, name, percent)] of the screens whose brightness can change."""
    found = []
    try:
        for screen in get(BRIGHT, BRIGHT_PATH, BRIGHT, "DisplaysDBusNames"):
            now = get_all(BRIGHT, f"{BRIGHT_PATH}/{screen}", f"{BRIGHT}.Display")
            if now["MaxBrightness"] > 0:
                found.append((screen, now["Label"], round(100 * now["Brightness"] / now["MaxBrightness"])))
    except Failed:
        pass
    return found


def set_light(screen, percent):
    path = f"{BRIGHT_PATH}/{screen}"
    most = get(BRIGHT, path, f"{BRIGHT}.Display", "MaxBrightness")
    call(BRIGHT, path, f"{BRIGHT}.Display", "SetBrightness", "iu", round(most * percent / 100), 1)   # 1: no pop-up


def night():
    return {"mode": read("kwinrc", "NightColor", "Mode", default="Automatic") if read_bool("kwinrc", "NightColor", "Active") else "off",
            "warmth": read_int("kwinrc", "NightColor", "NightTemperature", default=4500),
            "from": read("kwinrc", "NightColor", "EveningBeginFixed", default="1800"),
            "to": read("kwinrc", "NightColor", "MorningBeginFixed", default="0600")}


def set_night(mode):
    if mode != "off":
        write("kwinrc", "NightColor", "Mode", mode)
    write("kwinrc", "NightColor", "Active", mode != "off")


class Display(Page):
    name, title, icon = "display", "Screen", "monitor-symbolic"
    also = ("screen", "brightness", "monitor", "nightlight", "night-light", "night")
    note = "Brightness, night light, resolution and more than one screen."
    words = "screen monitor resolution brightness light scale projector beamer tv second external mirror duplicate extend"
    more = (("kcm_kscreen", "Arrange several screens, HDR and color range"), ("kcm_nightlight", "Night light by location"),
            ("kcm_colord", "Color profiles"), ("kcm_touchscreen", "Touch screen gestures"), ("kcm_kwinxwayland", "Older programs"))

    def build(self):
        self.lights = self.card("Brightness")
        self.shown_lights = self.shown_screens = None
        self.asking = self.changed = False
        card = self.card("Night light")
        self.night = card.row("Night light", "Warmer colors in the evening are easier on the eyes.", Choice(MODES),
                              words="blue light filter warm redshift night shift eye")
        self.night.control.chosen.connect(lambda v: self.do(lambda: set_night(v)))
        self.warmth = card.row("Warmth", "", Slider(2000, 6000, step=250, describe=lambda n: f"{n} K"), words="temperature kelvin")
        self.warmth.control.bar.setInvertedAppearance(True)
        self.warmth.control.bar.setInvertedControls(True)
        self.warmth.control.chosen.connect(self.set_warmth)
        self.hours = {}
        for key, words in (("from", "Starts at"), ("to", "Ends at")):
            field = QTimeEdit()
            field.setDisplayFormat("HH:mm")
            field.wheelEvent = lambda event: event.ignore()
            self.hours[key] = card.row(words, "", field, words="schedule time")
            field.editingFinished.connect(lambda k=key: self.set_hour(k))
        self.several = self.card("Projector or second screen").row("What the screens show", "Meta+P asks this too, for example before a meeting.", Choice(),
                                                                   words="projector beamer tv mirror duplicate clone extend external second")
        self.several.control.chosen.connect(self.set_together)
        self.several.set_available(False)
        self.graphics = self.card("").row("Graphics and 3D", "Graphics cards, their drivers and programs for 3D work.",
                                          button("Open", lambda: self.do(lambda: open_app(GRAPHICS, "window"))), words="gpu nvidia amd intel driver video card blender")
        self.graphics.set_available(has(GRAPHICS))
        self.rest = self.graphics.card.row("Let the screen rest while nothing moves", "", Switch(),
                                           words="freeze frozen flicker psr panel self refresh replay battery laptop hang")
        self.rest.control.chosen.connect(lambda on: self.do(lambda: as_root(REST_TOOL, "on" if on else "off")))
        self.screens = []
        self.end_preview = QTimer(self, singleShot=True, interval=2500)
        self.end_preview.timeout.connect(lambda: self.do(lambda: call("org.kde.KWin", "/org/kde/KWin/NightLight", "org.kde.KWin.NightLight", "stopPreview")))

    def load(self):
        return {"lights": lights(), "night": night(), "rest": resting()}

    def show_state(self, state):
        look = [light[:2] for light in state["lights"]]
        if look != self.shown_lights:
            self.shown_lights = look
            self.lights.replace_rows([self.light_row(*light, len(look)) for light in state["lights"]])
        for row, light in zip(self.lights.rows, state["lights"]):
            row.control.show_value(light[2])
        now = state["night"]
        self.night.control.show_value(now["mode"], "At my location")
        self.warmth.set_available(now["mode"] != "off")
        self.warmth.control.show_value(now["warmth"])
        for key, row in self.hours.items():
            row.set_available(now["mode"] == "Times")
            if not row.control.hasFocus():
                row.control.setTime(QTime.fromString(now[key], "HHmm"))
        self.rest.set_available(state["rest"])
        if state["rest"]:
            chosen, now = state["rest"]
            self.rest.control.show_value(chosen)
            self.rest.set_note("Saves battery. Turn it off if the picture freezes or flickers."
                               + ("" if chosen == now else " The change works after a restart."))
        self.ask_screens()

    def ask_screens(self):
        """Apart from load(), because the answer can take long and nothing else should wait for it."""
        if not self.asking:
            self.asking, self.changed = True, False
            in_background(screens, self.show_screens)

    def show_screens(self, found, error):
        self.asking = False
        if self.jobs or any(row.busy() for row in self.rows()):
            return      # the next look at the page asks again
        if self.changed:
            self.ask_screens()
            return
        self.unread("screens", error and str(error))
        if error:
            return
        if [s["name"] for s in found] != self.shown_screens:
            self.make_screens(found)
        self.several.set_available(len(found) > 1)
        self.several.control.show_value(together(found))
        for screen, rows in zip(found, self.screens):
            self.show_screen(screen, rows, found)

    def change(self, function, then=None):
        self.changed = True
        self.do(function, then)

    def light_row(self, screen, label, percent, count):
        slider = Slider(5, 100)
        slider.show_value(percent)
        slider.chosen.connect(lambda n: self.do(lambda: set_light(screen, n)))
        return Row("Brightness" if count == 1 else label, "" if count > 1 else label, slider, words="light dim backlight")

    def set_warmth(self, kelvin):
        def change():
            write("kwinrc", "NightColor", "NightTemperature", kelvin)
            call("org.kde.KWin", "/org/kde/KWin/NightLight", "org.kde.KWin.NightLight", "preview", "u", kelvin)
        self.do(change)
        self.end_preview.start()

    def set_hour(self, key):
        value = self.hours[key].control.time().toString("HHmm")
        self.do(lambda: write("kwinrc", "NightColor", {"from": "EveningBeginFixed", "to": "MorningBeginFixed"}[key], value))

    # Screens

    def make_screens(self, found):
        self.shown_screens = [screen["name"] for screen in found]
        for rows in self.screens:
            self.cards.remove(rows["card"])
            rows["card"].deleteLater()
        self.screens = []
        known = titles(self.shown_screens)
        self.several.control.set_options((("extend", "One large desktop"), ("mirror", "The same picture"), *((n, f"Only: {words}") for n, words in known.items())))
        for i, screen in enumerate(found):
            card = self.card(known[screen["name"]] if len(found) > 1 else "")
            self.column.removeWidget(card)
            self.column.insertWidget(self.column.indexOf(self.several.card) + 1 + i, card)
            rows = {"card": card,
                    "on": card.row("Use this screen", "", Switch(), words="enable disable external"),
                    "main": card.row("Main screen", "Shows the bar.", Switch(), words="primary"),
                    "place": card.row("Position", "Where it stands, so that the pointer goes there.", Choice(PLACES), words="arrange left right order"),
                    "size": card.row("Resolution", "", Choice(), words="pixels size"),
                    "rate": card.row("Refresh rate", "Higher is smoother and uses more power.", Choice(), words="hertz hz fps"),
                    "vary": card.row("Variable refresh rate", "The screen waits for each picture, so movement does not tear.", Choice(VARY),
                                     words="vrr freesync gsync adaptive sync tearing", advanced=True),
                    "scale": card.row("Size of everything", "", Choice(), words="scale zoom dpi hidpi bigger text"),
                    "turn": card.row("Rotation", "", Choice(TURNS), words="orientation portrait landscape", advanced=True)}
            name = screen["name"]
            rows["on"].control.chosen.connect(lambda on, n=name: self.try_out(n, "enable" if on else "disable", enabled=on))
            rows["main"].control.chosen.connect(lambda _on, n=name: self.change(lambda: doctor(f"output.{n}.primary")))
            rows["place"].control.chosen.connect(lambda v, n=name: self.set_place(n, v))
            rows["size"].control.chosen.connect(lambda v, n=name: self.set_size(n, v))
            rows["rate"].control.chosen.connect(lambda v, n=name: self.try_out(n, f"mode.{v}", currentModeId=v))
            rows["vary"].control.chosen.connect(lambda v, n=name: self.try_out(n, f"vrrpolicy.{v}"))
            rows["scale"].control.chosen.connect(lambda v, n=name: self.try_out(n, f"scale.{v}", scale=v))
            rows["turn"].control.chosen.connect(lambda v, n=name: self.try_out(n, f"rotation.{TURN_NAMES[v]}", rotation=v))
            self.screens.append(rows)
            card.arrange()

    def show_screen(self, screen, rows, everything):
        rows["screen"] = screen
        now = shown_mode(screen)
        on = screen["enabled"] and now is not None
        rows["on"].set_available(len(everything) > 1)
        rows["on"].control.show_value(on)
        rows["on"].control.setEnabled(not on or sum(s["enabled"] for s in everything) > 1)
        rows["main"].set_available(len(everything) > 1 and on)
        rows["main"].control.show_value(screen["priority"] == 1)
        rows["main"].control.setEnabled(screen["priority"] != 1)
        used = [s for s in in_order(everything) if s["enabled"]]
        beside = len(used) == 2 and screen is used[1] and together(everything) == "extend"
        rows["place"].set_available(beside)
        if beside:
            rows["place"].control.show_value(place(*used))
        for key in ("size", "scale", "turn"):
            rows[key].set_available(on)
        rows["vary"].set_available(on and screen.get("vrrPolicy") in VARY_NAMES)   # missing where the screen can't do it
        if not on:
            rows["rate"].set_available(False)
            return
        rows["vary"].control.show_value(VARY_NAMES.get(screen.get("vrrPolicy")))
        sizes = sorted({size(mode) for mode in screen["modes"]}, reverse=True)
        rows["size"].control.set_options((s, f"{s[0]} × {s[1]}") for s in sizes)
        rows["size"].control.show_value(size(now))
        rates = {}
        for mode in screen["modes"]:
            if size(mode) == size(now):
                rates.setdefault(f"{mode['refreshRate'] or 0:.2f} Hz", mode["id"])
        rates[f"{now['refreshRate'] or 0:.2f} Hz"] = now["id"]
        rows["rate"].control.set_options((mode, words) for words, mode in rates.items())
        rows["rate"].control.show_value(now["id"])
        rows["rate"].set_available(len(rates) > 1)
        rows["scale"].control.set_options((s, f"{s:.0%}") for s in sorted({*SCALES, round(screen["scale"], 4)}))
        rows["scale"].control.show_value(round(screen["scale"], 4))
        rows["turn"].control.show_value(screen["rotation"], "Mirrored")

    def set_size(self, name, wanted):
        screen = next(rows["screen"] for rows in self.screens if rows["screen"]["name"] == name)
        best = max((m for m in screen["modes"] if size(m) == tuple(wanted)), key=lambda m: m["refreshRate"] or 0)
        self.try_out(name, f"mode.{best['id']}", currentModeId=best["id"])

    def set_together(self, how):
        everything = [rows["screen"] for rows in self.screens]
        if how != together(everything):
            self.attempt({"extend": extend, "mirror": mirror}.get(how, lambda screens: only(screens, how))(everything))

    def set_place(self, name, side):
        first, second = [s for s in in_order(rows["screen"] for rows in self.screens) if s["enabled"]]
        self.attempt(put(first, second, side))

    def try_out(self, name, change, **new):
        self.attempt([f"output.{name}.{change}", *side_by_side([rows["screen"] for rows in self.screens], name, new)])

    def attempt(self, changes):
        """Make a change to the screens and take it back unless the user confirms that the picture is good."""
        everything = [rows["screen"] for rows in self.screens]
        self.change(lambda: doctor(*changes), then=lambda _done: self.confirm(as_now(everything)))

    def confirm(self, before):
        box = QMessageBox(QMessageBox.Icon.Question, self.window().windowTitle(), "Keep these screen settings?", parent=self)
        keep = box.addButton("Keep", QMessageBox.ButtonRole.AcceptRole)
        back = box.addButton("Go back", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(back)
        left = [KEEP]

        def count():
            if left[0] == 0:
                back.click()
                return
            box.setInformativeText(f"The old settings return in {left[0]} seconds.")
            left[0] -= 1
        clock = QTimer(box, interval=1000)
        clock.timeout.connect(count)
        count()
        clock.start()
        box.exec()
        clock.stop()
        if box.clickedButton() is not keep:
            self.change(lambda: doctor(*before))
