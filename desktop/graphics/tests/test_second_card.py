#!/usr/bin/env python3
"""Which computers start games on their second graphics card. Needs nothing but this folder."""
import pathlib
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).parents[1] / "includes/usr/lib/valcon-graphics/second-card-is-faster"
CARD, SECOND, SOUND, SECURITY, USB = "0x030000", "0x030200", "0x040300", "0x108000", "0x0c0330"


class SecondCard(unittest.TestCase):
    def check_that(self, faster, devices, main=None):
        with tempfile.TemporaryDirectory() as folder:
            for place, kind in devices.items():
                device = pathlib.Path(folder, f"0000:{place}")
                device.mkdir()
                (device / "class").write_text(f"{kind}\n")
                if kind == CARD:
                    (device / "boot_vga").write_text(f"{int(place == main)}\n")
            self.assertEqual(not subprocess.run([SCRIPT, folder], stderr=subprocess.DEVNULL).returncode, faster)

    def test_laptops(self):
        self.check_that(True, {"00:02.0": CARD, "01:00.0": SECOND, "01:00.1": SOUND}, "00:02.0")  # Intel and NVIDIA
        self.check_that(True, {"01:00.0": CARD, "06:00.0": CARD, "06:00.1": SOUND, "06:00.2": SECURITY}, "06:00.0")  # AMD and any

    def test_the_main_card_is_the_fast_one(self):
        self.check_that(False, {"00:02.0": CARD, "01:00.0": CARD, "01:00.1": SOUND}, "01:00.0")
        self.check_that(False, {"01:00.0": CARD, "01:00.2": USB, "0d:00.0": CARD, "0d:00.2": SECURITY}, "01:00.0")

    def test_one_card(self):
        self.check_that(False, {"01:00.0": CARD, "01:00.1": SOUND}, "01:00.0")
        self.check_that(False, {"00:02.0": CARD}, "00:02.0")

    def test_no_main_card(self):
        self.check_that(True, {"00:02.0": CARD, "01:00.0": SECOND})


if __name__ == "__main__":
    unittest.main()
