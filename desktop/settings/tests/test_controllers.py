#!/usr/bin/env python3
"""What Settings says about game controllers. uhid_pad.py connects pretended ones to try the page itself."""
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

from evdev import AbsInfo, ecodes as e

HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
sys.path.insert(0, str(PROGRAM if PROGRAM.exists() else "/usr/lib/valcon-settings"))
sys.dont_write_bytecode = True
import controllers  # noqa: E402

FACES = [e.BTN_SOUTH, e.BTN_EAST, e.BTN_NORTH, e.BTN_WEST]


def axis(least=0, most=255, value=None):
    return AbsInfo(value=(least + most) // 2 if value is None else value, min=least, max=most, fuzz=0, flat=0, resolution=0)


def node(axes, keys=FACES, vendor=0x045E, bus=e.BUS_USB, shakes=True, name="Pad"):
    able = {e.EV_KEY: list(keys), e.EV_ABS: list(axes.items()), e.EV_FF: [e.FF_RUMBLE] if shakes else []}
    return types.SimpleNamespace(name=name, uniq="AA:BB", info=types.SimpleNamespace(bustype=bus, vendor=vendor),
                                 capabilities=lambda: able, active_keys=lambda: [])


def event(kind, code, value):
    return types.SimpleNamespace(type=kind, code=code, value=value)


class Describe(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        for name in "INPUT", "HID":
            patch = mock.patch.object(controllers, name, self.root / {"INPUT": "class"}.get(name, name))
            patch.start()
            self.addCleanup(patch.stop)

    def plug(self, driver="xpad", where="devices/pci/input/input5", **files):
        place, device = self.root / where, self.root / "hid"
        for folder in (place, device / "power_supply/pad", self.root / "class/event5", self.root / driver):
            folder.mkdir(parents=True)
        (device / "driver").symlink_to(self.root / driver)
        (place / "device").symlink_to(device)
        (self.root / "class/event5/device").symlink_to(place)
        for name, words in files.items():
            (device / "power_supply/pad" / name).write_text(words + "\n")

    def test_xbox(self):
        self.plug(capacity_level="Full")
        found = controllers.describe("/dev/input/event5", node({e.ABS_X: axis(), e.ABS_Y: axis()}))
        self.assertEqual((found.way, found.battery, found.shakes, found.gamepad, found.swapped, found.letters, found.uniq),
                         ("USB", "full", True, True, True, "BAXY", "aa:bb"))

    def test_playstation(self):
        self.plug("playstation", capacity="75")
        found = controllers.describe("/dev/input/event5", node({e.ABS_X: axis()}, vendor=0x054C, bus=e.BUS_BLUETOOTH,
                                                               name="Sony Interactive Entertainment DualSense Wireless Controller"))
        self.assertEqual((found.name, found.way, found.battery, found.swapped, found.letters),
                         ("DualSense Wireless Controller", "Bluetooth", "75 %", False, "○✕□△"))

    def test_left_and_upper_button(self):
        """Which drivers name them by place, as in Linux 7.3. SDL has the same exceptions."""
        for number, (driver, swapped, letters) in enumerate((("hid-generic", True, "BAXY"), ("hid-steam", True, "BAXY"), ("xpad", True, "BAXY"),
                                                             ("sony", False, "○✕□△"), ("nintendo", False, "ABYX"))):
            self.root = self.root / str(number)
            with self.subTest(driver), mock.patch.object(controllers, "INPUT", self.root / "class"):
                self.plug(driver)
                found = controllers.describe("/dev/input/event5", node({e.ABS_X: axis()}, vendor=0x2DC8))
                self.assertEqual((found.swapped, found.letters), (swapped, letters))

    def test_parts_of_a_controller(self):
        self.plug("nintendo")
        cross = [e.BTN_DPAD_UP, e.BTN_DPAD_DOWN, e.BTN_DPAD_LEFT, e.BTN_DPAD_RIGHT]
        for what, axes, keys in (("left Joy-Con", (e.ABS_X, e.ABS_Y), [e.BTN_TL, *cross]), ("right Joy-Con", (e.ABS_RX, e.ABS_RY), FACES),
                                 ("only a cross", (e.ABS_HAT0X, e.ABS_HAT0Y), FACES)):
            with self.subTest(what):
                self.assertTrue(controllers.describe("/dev/input/event5", node(dict.fromkeys(axes, axis()), keys, vendor=0x057E)).gamepad)

    def test_steam_controller_of_2026_starts_as_a_mouse(self):
        self.plug("hid-steam")
        for axes, mouse in (((e.ABS_X, e.ABS_HAT1X), True), ((e.ABS_X, e.ABS_HAT0X), False)):     # then the one of 2015
            self.assertEqual(controllers.describe("/dev/input/event5", node(dict.fromkeys(axes, axis()), vendor=0x28DE)).mouse, mouse)

    def test_steam_may_only_after_the_switch(self):
        rule = self.root / "steam.rules"
        with mock.patch.object(controllers, "RULE", rule):
            self.assertFalse(controllers.steam_may())
            rule.write_text("")
            self.assertTrue(controllers.steam_may())

    def test_not_a_controller(self):
        self.plug()
        for keys, axes in (([e.BTN_LEFT], {e.ABS_X: axis()}), ([e.KEY_A], {}), (FACES, {})):
            self.assertIsNone(controllers.describe("/dev/input/event5", node(axes, keys)))

    def test_copies_made_by_steam_are_left_out(self):
        self.plug(where="devices/virtual/input/input5")
        self.assertIsNone(controllers.describe("/dev/input/event5", node({e.ABS_X: axis()})))

    def test_usb(self):
        def look():
            return controllers.adapter(), controllers.held_back()
        with mock.patch.object(controllers, "USB", self.root / "usb"):
            self.assertEqual(look(), (False, False))
            for place, product, allowed in ("1-1", "0b12", "1"), ("1-2", "02fe", "0"):   # a controller, then the adapter
                (self.root / "usb" / place).mkdir(parents=True)
                for name, words in ("idVendor", "045e"), ("idProduct", product), ("authorized", allowed):
                    (self.root / "usb" / place / name).write_text(words + "\n")
                self.assertEqual(look(), (place == "1-2",) * 2)
            self.assertFalse(controllers.switch_2())
            (self.root / "usb/1-1/idVendor").write_text("057e\n")
            for product, new in ("2009", False), ("2069", True):
                (self.root / "usb/1-1/idProduct").write_text(product + "\n")
                self.assertEqual(controllers.switch_2(), new)

    def test_silent(self):
        def paired(**changes):
            return [{"Alias": "Xbox Wireless Controller", "Icon": "input-gaming", "Connected": True, "Address": "AA:BB", **changes}]
        self.assertEqual(controllers.silent([], paired()), ["Xbox Wireless Controller"])
        self.assertEqual(controllers.silent([types.SimpleNamespace(uniq="aa:bb")], paired()), [])
        self.assertEqual(controllers.silent([], paired(Connected=False) + paired(Icon="input-mouse")), [])
        # Steam uses this one, so Linux has taken it off the list
        (self.root / "HID/0005:28DE:1303.0001").mkdir(parents=True)
        (self.root / "HID/0005:28DE:1303.0001/uevent").write_text("DRIVER=hid-steam\nHID_UNIQ=aa:bb\n")
        self.assertEqual(controllers.silent([], paired()), [])


class Moves(unittest.TestCase):
    def state(self, axes, keys=FACES, swapped=False):
        return controllers.State(types.SimpleNamespace(swapped=swapped), node(axes, keys))

    def test_sticks_and_triggers(self):
        usual = {e.ABS_X: axis(-32768, 32767), e.ABS_Y: axis(-32768, 32767), e.ABS_RX: axis(), e.ABS_RY: axis(), e.ABS_Z: axis(0, 255, 0),
                 e.ABS_RZ: axis(0, 255, 0)}
        other = {e.ABS_X: axis(), e.ABS_Y: axis(), e.ABS_Z: axis(), e.ABS_RZ: axis(), e.ABS_BRAKE: axis(0, 1023, 0), e.ABS_GAS: axis(0, 1023, 0)}
        valve = {e.ABS_X: axis(), e.ABS_Y: axis(), e.ABS_RX: axis(), e.ABS_RY: axis(), e.ABS_HAT2X: axis(0, 32767, 0), e.ABS_HAT2Y: axis(0, 32767, 0)}
        for axes, stick, pull in ((usual, e.ABS_RY, e.ABS_RZ), (other, e.ABS_RZ, e.ABS_GAS), (valve, e.ABS_RY, e.ABS_HAT2X)):
            state = self.state(axes)
            self.assertTrue(all(abs(part) < 0.01 for part in state.stick() + state.stick(right=True)))
            self.assertEqual((state.trigger(), state.trigger(right=True)), (0, 0))
            state.take(event(e.EV_ABS, stick, 255))
            state.take(event(e.EV_ABS, pull, 99999))     # more than it said it would send
            self.assertEqual(state.stick(right=True)[1], 1)
            self.assertEqual((state.trigger(), state.trigger(right=True)), (0, 1))

    def test_buttons(self):
        for swapped, left in ((False, e.BTN_WEST), (True, e.BTN_NORTH)):
            state = self.state({e.ABS_X: axis()}, swapped=swapped)
            state.take(event(e.EV_KEY, left, 1))
            self.assertEqual(state.faces(), [False, False, True, False])
            state.take(event(e.EV_KEY, left, 0))
            self.assertEqual(state.faces(), [False] * 4)

    def test_cross(self):
        state = self.state({e.ABS_X: axis(), e.ABS_HAT0X: axis(-1, 1), e.ABS_HAT0Y: axis(-1, 1)})
        state.take(event(e.EV_ABS, e.ABS_HAT0X, -1))
        self.assertEqual(state.cross(), (-1, 0))

    def test_cross_and_trigger_as_buttons(self):
        state = self.state({e.ABS_X: axis(), e.ABS_HAT0X: axis(-32767, 32767, 9000)}, FACES + [e.BTN_DPAD_UP, e.BTN_DPAD_LEFT, e.BTN_TR2])
        for code in (e.BTN_DPAD_UP, e.BTN_DPAD_LEFT, e.BTN_TR2):
            state.take(event(e.EV_KEY, code, 1))
        self.assertEqual((state.cross(), state.trigger(), state.trigger(right=True)), ((-1, -1), 0, 1))


if __name__ == "__main__":
    unittest.main()
