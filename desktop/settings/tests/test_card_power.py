#!/usr/bin/env python3
"""The power limit of graphics cards, with cards made of files and a pretended nvidia-smi."""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("card_power", str(PROGRAM / "card-power"))
power = importlib.util.module_from_spec(importlib.util.spec_from_loader("card_power", loader))
loader.exec_module(power)
SMI = """#!/bin/sh
case $1 in
	--query-gpu=*) printf '%s\\n' "$(cat "$0.says")" ;;
	-i) [ "$3" = -pl ] && [ ! -e "$0.no" ] && echo "$2 $4" >> "$0.told" ;;
esac
"""


class Cards(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.smi = self.root / "nvidia-smi"
        self.smi.write_text(SMI)
        self.smi.chmod(0o755)
        for name, value in ("PCI", self.root / "pci"), ("SMI", str(self.smi)), ("SAVED", self.root / "keep/card-power.json"):
            patch = mock.patch.object(power, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def plug(self, place, driver, status="active", watts=None):
        folder = self.root / "pci" / place
        (folder / "power").mkdir(parents=True)
        (folder / "power/runtime_status").write_text(status + "\n")
        (self.root / "drivers" / driver).mkdir(parents=True, exist_ok=True)
        (folder / "driver").symlink_to(self.root / "drivers" / driver)
        if watts:
            (folder / "hwmon/hwmon3").mkdir(parents=True)
            for end, value in zip(("", "_default", "_min", "_max"), watts):
                (folder / f"hwmon/hwmon3/power1_cap{end}").write_text(f"{value * 1_000_000}\n")
        return folder

    def says(self, line):
        pathlib.Path(f"{self.smi}.says").write_text(line)

    def told(self):
        file = pathlib.Path(f"{self.smi}.told")
        return file.read_text().splitlines() if file.exists() else []

    def test_nvidia(self):
        self.plug("0000:01:00.0", "nvidia")
        self.says("00000000:01:00.0, 160.00, 160.00, 125.00, 190.00, NVIDIA GeForce RTX 2060")
        self.assertEqual(power.cards(), [{"card": "0000:01:00.0", "name": "NVIDIA GeForce RTX 2060", "now": 160, "usual": 160, "least": 125, "most": 190}])
        power.main(["set", "0000:01:00.0", "130"])
        self.assertEqual(self.told(), ["0000:01:00.0 130"])
        power.restore()                                     # after a restart the driver says 160 again
        self.assertEqual(self.told(), ["0000:01:00.0 130"] * 2)
        power.main(["set", "0000:01:00.0", "160"])          # the maker's own value needs no note
        self.assertEqual(json.loads(power.SAVED.read_text()), {})

    def test_amd(self):
        folder = self.plug("0000:03:00.0", "amdgpu", watts=(203, 203, 100, 233))
        power.main(["set", "0000:03:00.0", "150"])
        self.assertEqual((folder / "hwmon/hwmon3/power1_cap").read_text(), "150000000")
        self.assertEqual(power.cards()[0]["now"], 150)
        self.assertEqual(self.told(), [])

    def test_nothing_to_choose(self):
        self.plug("0000:01:00.0", "nvidia")
        for line in ("00000000:01:00.0, [N/A], [N/A], [N/A], [N/A], NVIDIA GeForce RTX 4060 Laptop GPU",
                     "00000000:01:00.0, 75.00, 75.00, 75.00, 75.00, NVIDIA X", ""):
            self.says(line)
            self.assertEqual(power.cards(), [])
        self.plug("0000:04:00.0", "amdgpu", watts=(15, 15, 0, 15))
        self.plug("0000:00:02.0", "i915")
        self.assertEqual(power.cards(), [])

    def test_a_sleeping_card_is_left_alone(self):
        self.plug("0000:01:00.0", "nvidia", status="suspended")
        self.says("00000000:01:00.0, 160.00, 160.00, 125.00, 190.00, NVIDIA GeForce RTX 2060")
        with mock.patch.object(power, "smi", side_effect=AssertionError("it was asked")):
            self.assertEqual(power.cards(), [])

    def test_refused(self):
        self.plug("0000:01:00.0", "nvidia")
        self.says("00000000:01:00.0, 160.00, 160.00, 125.00, 190.00, NVIDIA GeForce RTX 2060")
        for words in (["set", "0000:01:00.0", "191"], ["set", "0000:01:00.0", "124"], ["set", "0000:01:00.0", "-1"], ["set", "0000:09:00.0", "150"],
                      ["set", "../../x", "150"], []):
            self.assertRaises(SystemExit, power.main, words)
        pathlib.Path(f"{self.smi}.no").touch()
        self.assertRaises(SystemExit, power.main, ["set", "0000:01:00.0", "150"])
        self.assertEqual(self.told(), [])
        self.assertFalse(power.SAVED.exists())              # what a card refused isn't tried at each start

    def test_another_card_in_this_place(self):
        self.plug("0000:01:00.0", "nvidia")
        self.says("00000000:01:00.0, 160.00, 160.00, 125.00, 190.00, NVIDIA GeForce RTX 2060")
        power.main(["set", "0000:01:00.0", "130"])
        os.unlink(f"{self.smi}.told")
        self.says("00000000:01:00.0, 575.00, 575.00, 100.00, 600.00, NVIDIA GeForce RTX 5090")
        power.restore()
        self.assertEqual(self.told(), [])


if __name__ == "__main__":
    unittest.main()
