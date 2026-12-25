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
RULE = pathlib.Path("/etc/udev/rules.d/71-valcon-steam-controllers.rules")     # "admin" writes it
# Microsoft's adapters for its own radio. Linux has no driver for them.
ADAPTERS = {"02e6", "02f9", "02fe", "091e"}
MICROSOFT, NINTENDO = 0x045E, 0x057E


@dataclasses.dataclass
class Controller:
    path: str           # its file in /dev/input
    name: str
    way: str            # "Bluetooth" or "cable"
    uniq: str           # its Bluetooth address, if it says one
    battery: str        # in words, or ""
    shakes: bool        # it can vibrate
    gamepad: bool       # sticks and buttons in the usual places, or a wheel, a flight stick and the like
    swapped: bool       # Linux has the left and the upper button the other way round for Xbox
    letters: str        # the words on the right, lower, left and upper button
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
    gamepad = ecodes.BTN_SOUTH in keys
    if ecodes.ABS_X not in axes or not (gamepad or ecodes.BTN_TRIGGER in keys):
        return None
    place = INPUT / pathlib.Path(path).name / "device"
    if "/devices/virtual/input/" in str(place.resolve()):
        return None   # made by a program, such as Steam's copy of each controller
    device = place / "device"
    maker = node.info.vendor
    driver = (device / "driver").resolve().name
    return Controller(
        path=path, name=node.name.removeprefix("Sony Interactive Entertainment "),
        way="Bluetooth" if node.info.bustype == ecodes.BUS_BLUETOOTH else "cable", uniq=node.uniq.lower(), battery=charge(device),
        shakes=ecodes.FF_RUMBLE in node.capabilities().get(ecodes.EV_FF, []), gamepad=gamepad,
        swapped=driver == "xpad" or maker == MICROSOFT,
        letters="○✕□△" if driver in ("playstation", "sony") else "ABYX" if maker == NINTENDO else "BAXY",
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
    return [d.get("Alias") or "Controller" for d in paired
            if d.get("Connected") and d.get("Icon") == "input-gaming" and d.get("Address", "").lower() not in heard]


def usb(name):
    for file in USB.glob(f"*/{name}"):
        with contextlib.suppress(OSError):
            yield file.parent, file.read_text().strip()


def adapter():
    """Is Microsoft's own wireless adapter plugged in?"""
    products = dict(usb("idProduct"))
    return any(maker == "045e" and products.get(place) in ADAPTERS for place, maker in usb("idVendor"))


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
        usual = ecodes.ABS_RX in self.axes and ecodes.ABS_RY in self.axes
        self.right = (ecodes.ABS_RX, ecodes.ABS_RY) if usual else (ecodes.ABS_Z, ecodes.ABS_RZ)
        self.pulls = (ecodes.ABS_Z, ecodes.ABS_RZ) if usual else (ecodes.ABS_BRAKE, ecodes.ABS_GAS)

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
        across = self.at.get(ecodes.ABS_HAT0X, 0) or (ecodes.BTN_DPAD_RIGHT in self.down) - (ecodes.BTN_DPAD_LEFT in self.down)
        along = self.at.get(ecodes.ABS_HAT0Y, 0) or (ecodes.BTN_DPAD_DOWN in self.down) - (ecodes.BTN_DPAD_UP in self.down)
        return across, along

    def faces(self):
        """Are the right, lower, left and upper button pressed?"""
        left, upper = (ecodes.BTN_NORTH, ecodes.BTN_WEST) if self.controller.swapped else (ecodes.BTN_WEST, ecodes.BTN_NORTH)
        return [code in self.down for code in (ecodes.BTN_EAST, ecodes.BTN_SOUTH, left, upper)]
