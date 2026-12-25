"""Game controllers: which are connected, what they send, and why one that seems connected does nothing."""
import contextlib
import dataclasses
import pathlib
import time

import evdev
from evdev import ecodes, ff

from system import Failed

INPUT = pathlib.Path("/sys/class/input")
USB = pathlib.Path("/sys/bus/usb/devices")
HID = pathlib.Path("/sys/bus/hid/devices")
RULE = pathlib.Path("/etc/udev/rules.d/71-valcon-steam-controllers.rules")     # "admin" writes it
# Microsoft's adapters for its own radio. Linux has no driver for them.
ADAPTERS = {"02e6", "02f9", "02fe", "091e"}
# Nintendo's controllers for the Switch 2, right and left Joy-Con, Pro and GameCube. Linux 7.3 has no driver for them.
SWITCH_2 = {"2066", "2067", "2069", "2073"}
NINTENDO = 0x057E
# These drivers name the left and the upper button by their place. All others, also Linux' general one, go by the letters X and Y.
BY_PLACE = ("playstation", "sony", "nintendo", "wiimote")


@dataclasses.dataclass
class Controller:
    path: str           # its file in /dev/input
    name: str
    way: str            # "Bluetooth" or "USB", which is a cable or the controller's own receiver
    uniq: str           # its Bluetooth address, if it says one
    battery: str        # in words, or ""
    shakes: bool        # it can vibrate
    gamepad: bool       # sticks and buttons in the usual places, or a wheel, a flight stick and the like
    swapped: bool       # its driver has the left and the upper button the other way round
    letters: str        # the words on the right, lower, left and upper button
    mouse: bool         # it moves the mouse until its Start button is held
    rows: tuple         # how many rows its axes and its buttons fill, where nothing has a usual place


def charge(device):
    """The battery of a controller in words. Some only say "low" or "full"."""
    for battery in sorted(device.glob("power_supply/*")):
        with contextlib.suppress(OSError):
            return f"{int((battery / 'capacity').read_text())} %"
        with contextlib.suppress(OSError):
            level = (battery / "capacity_level").read_text().strip().lower()
            return "" if level == "unknown" else level
    return ""


def describe(path, node):
    """What is known about one input device, or None if it isn't a controller."""
    keys, axes = node.capabilities().get(ecodes.EV_KEY, []), dict(node.capabilities().get(ecodes.EV_ABS, []))
    gamepad = ecodes.BTN_SOUTH in keys or ecodes.BTN_DPAD_UP in keys   # a left Joy-Con only has the cross
    # A right Joy-Con has no left stick, and Nintendo's old controllers only have a cross.
    if not {ecodes.ABS_X, ecodes.ABS_RX, ecodes.ABS_HAT0X} & set(axes) or not (gamepad or ecodes.BTN_TRIGGER in keys):
        return None
    place = INPUT / pathlib.Path(path).name / "device"
    if "/devices/virtual/input/" in str(place.resolve()):
        return None   # made by a program, such as Steam's copy of each controller
    device = place / "device"
    driver = (device / "driver").resolve().name
    return Controller(
        path=path, name=node.name.removeprefix("Sony Interactive Entertainment "),
        way="Bluetooth" if node.info.bustype == ecodes.BUS_BLUETOOTH else "USB", uniq=node.uniq.lower(), battery=charge(device),
        shakes=ecodes.FF_RUMBLE in node.capabilities().get(ecodes.EV_FF, []), gamepad=gamepad,
        swapped=driver not in BY_PLACE,
        letters="○✕□△" if driver in ("playstation", "sony") else "ABYX" if driver == "nintendo" or node.info.vendor == NINTENDO else "BAXY",
        mouse=driver == "hid-steam" and ecodes.ABS_HAT1X in axes,   # the Steam Controller of 2026 and the Steam Deck
        rows=((min(len(plain(axes)), 8) + 3) // 4, (min(len(keys), 30) + 14) // 15))


def plain(axes):
    """The axes without those of a cross."""
    return [code for code in axes if not ecodes.ABS_HAT0X <= code <= ecodes.ABS_HAT3Y]


def connected():
    found = []
    for path in sorted(evdev.list_devices()):   # only those that this user may read
        with contextlib.suppress(OSError):
            node = evdev.InputDevice(path)
            with contextlib.closing(node):
                found.append(describe(path, node))
    return [c for c in found if c]


def silent(found, paired):
    """Names of the controllers that Bluetooth calls connected although no program can read them."""
    heard = {c.uniq for c in found}
    # Valve's say a serial number instead of their address, and Linux takes them off the list while Steam uses them.
    for file in HID.glob("*:28DE:*/uevent"):
        with contextlib.suppress(OSError):
            heard |= {line[9:].lower() for line in file.read_text().splitlines() if line.startswith("HID_UNIQ=")}
    return [d.get("Alias") or "Controller" for d in paired
            if d.get("Connected") and d.get("Icon") == "input-gaming" and d.get("Address", "").lower() not in heard]


def usb(name):
    for file in USB.glob(f"*/{name}"):
        with contextlib.suppress(OSError):
            yield file.parent, file.read_text().strip()


def plugged(maker, products):
    found = dict(usb("idProduct"))
    return any(one == maker and found.get(place) in products for place, one in usb("idVendor"))


def adapter():
    """Is Microsoft's own wireless adapter plugged in?"""
    return plugged("045e", ADAPTERS)


def switch_2():
    """Is a controller for the Switch 2 plugged in?"""
    return plugged("057e", SWITCH_2)


def held_back():
    """Does security mode keep a USB device off?"""
    return any(allowed == "0" for _place, allowed in usb("authorized"))


def steam_may():
    """May Steam make virtual controllers? It needs them to change what buttons do."""
    return RULE.exists()


def shake(path):
    """Vibrate for a moment. The effect ends when the file is closed, so the caller waits."""
    try:
        with contextlib.closing(evdev.InputDevice(path)) as node:
            rumble = ff.EffectType(ff_rumble_effect=ff.Rumble(strong_magnitude=0xC000, weak_magnitude=0xC000))
            number = node.upload_effect(ff.Effect(ecodes.FF_RUMBLE, -1, 0, ff.Trigger(0, 0), ff.Replay(600, 0), rumble))
            node.write(ecodes.EV_FF, number, 1)
            time.sleep(0.8)
            node.erase_effect(number)
    except OSError:
        raise Failed("The controller did not vibrate. Is it still connected?") from None


class State:
    """What a controller's sticks and buttons do now, as a drawing needs it."""

    def __init__(self, controller, node):
        self.controller, self.axes = controller, dict(node.capabilities().get(ecodes.EV_ABS, []))
        self.keys = sorted(node.capabilities().get(ecodes.EV_KEY, []))
        self.at = {code: info.value for code, info in self.axes.items()}
        self.down = set(node.active_keys())
        # Two ways are common: the right stick on RX and RY with the triggers on Z and RZ, or the stick on Z and RZ.
        # Triggers of Android's kind are on BRAKE and GAS, and those of Valve's controllers on HAT2Y and HAT2X.
        usual = ecodes.ABS_RX in self.axes and ecodes.ABS_RY in self.axes
        self.right = (ecodes.ABS_RX, ecodes.ABS_RY) if usual else (ecodes.ABS_Z, ecodes.ABS_RZ)
        ways = (ecodes.ABS_HAT2Y, ecodes.ABS_HAT2X), (ecodes.ABS_BRAKE, ecodes.ABS_GAS), (ecodes.ABS_Z, ecodes.ABS_RZ)
        self.pulls = next((way for way in ways if way[0] in self.axes and way != self.right), ways[0])

    def take(self, event):
        if event.type == ecodes.EV_ABS:
            self.at[event.code] = event.value
        elif event.type == ecodes.EV_KEY:
            (self.down.add if event.value else self.down.discard)(event.code)

    def part(self, code):
        """An axis from 0 to 1."""
        info = self.axes.get(code)
        if not info or info.max <= info.min:
            return 0.0
        return min(max((self.at[code] - info.min) / (info.max - info.min), 0.0), 1.0)

    def stick(self, right=False):
        """From -1 to 1, to the right and down."""
        across, along = self.right if right else (ecodes.ABS_X, ecodes.ABS_Y)
        return tuple(self.part(code) * 2 - 1 if code in self.axes else 0.0 for code in (across, along))

    def trigger(self, right=False):
        """Its way from 0 to 1. Some controllers only have a button there."""
        code = self.pulls[right]
        if code in self.axes:
            return self.part(code)
        return float((ecodes.BTN_TR2 if right else ecodes.BTN_TL2) in self.down)

    def cross(self):
        """The pressed directions of the cross: -1, 0 or 1 to the right and down."""
        if ecodes.BTN_DPAD_UP in self.keys:     # then HAT0 is something else, such as the left touchpad of Valve's
            return ((ecodes.BTN_DPAD_RIGHT in self.down) - (ecodes.BTN_DPAD_LEFT in self.down),
                    (ecodes.BTN_DPAD_DOWN in self.down) - (ecodes.BTN_DPAD_UP in self.down))
        return self.at.get(ecodes.ABS_HAT0X, 0), self.at.get(ecodes.ABS_HAT0Y, 0)

    def faces(self):
        """Are the right, lower, left and upper button pressed?"""
        left, upper = (ecodes.BTN_NORTH, ecodes.BTN_WEST) if self.controller.swapped else (ecodes.BTN_WEST, ecodes.BTN_NORTH)
        return [code in self.down for code in (ecodes.BTN_EAST, ecodes.BTN_SOUTH, left, upper)]
