#!/usr/bin/env python3
"""Which laptops tell NVIDIA's driver to switch an idle card off. Needs nothing but the add-ons' own code."""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

DESKTOP = pathlib.Path(__file__).parents[2]
sys.path[:0] = [str(DESKTOP / part / "includes/usr/lib/valcon-apps") for part in ("graphics", "apps")]
sys.dont_write_bytecode = True
from valcon_graphics import cards, drivers


class Battery(unittest.TestCase):
    def test_which_computers_need_it(self):
        intel = cards.Card("Intel", cards.INTEL, 0x3e9b, "i915")
        for kind, device, expected in (("10", 0x1f10, True), ("10", 0x2191, True), ("31", 0x1f99, True),  # RTX 2070, GTX 1660 Ti, 1650
                                       ("3", 0x1f08, False),  # an RTX 2060 in a desktop computer
                                       ("10", 0x2520, False), ("10", 0x1c20, False)):  # RTX 3060 does it by itself, GTX 1060 can't
            card = cards.Card("NVIDIA", cards.NVIDIA, device, "nvidia")
            with mock.patch.object(cards, "cards", return_value=[intel, card]), \
                    mock.patch.object(pathlib.Path, "exists", return_value=True), \
                    mock.patch.object(pathlib.Path, "read_text", return_value=kind + "\n"):
                self.assertEqual(cards.stays_awake(), expected, (kind, hex(device)))

    def test_an_update_adds_it_only_to_a_finished_driver(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        target = pathlib.Path(folder.name, "modprobe.d/battery.conf")
        data = DESKTOP / "graphics/includes/usr/share/valcon-graphics"
        with mock.patch.multiple(drivers, STATE=pathlib.Path(folder.name), DATA=data), \
                mock.patch.dict(drivers.NVIDIA.files, {drivers.BATTERY: str(target)}), \
                mock.patch.object(cards, "stays_awake", return_value=True):
            drivers.save_battery()
            self.assertFalse(target.exists())
            pathlib.Path(folder.name, "nvidia.json").write_text(json.dumps({"finished": True}))
            drivers.save_battery()
            self.assertIn("\noptions nvidia NVreg_DynamicPowerManagement=0x02\n", target.read_text())
            target.write_text("# changed by its owner\n")
            drivers.save_battery()
            self.assertEqual(target.read_text(), "# changed by its owner\n")

    def test_an_update_lets_driver_580_hibernate(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        place = pathlib.Path(folder.name)
        data = DESKTOP / "graphics/includes/usr/share/valcon-graphics"
        targets = {name: str(place / name) for name in drivers.NVIDIA_580.files}
        with mock.patch.multiple(drivers, STATE=place, DATA=data), mock.patch.dict(drivers.NVIDIA_580.files, targets):
            drivers.save_battery()
            self.assertEqual(list(place.iterdir()), [])
            (place / "nvidia-580.json").write_text(json.dumps({"finished": True}))
            drivers.save_battery()
        self.assertIn("Wants=nvidia-hibernate.service", (place / "nvidia-580-hibernate.conf").read_text())
        self.assertEqual(len(list(place.glob("*.conf"))), 4)


if __name__ == "__main__":
    unittest.main()
