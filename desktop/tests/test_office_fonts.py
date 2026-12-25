#!/usr/bin/env python3
"""Checks of the fonts that stand in for those of Word documents. The last one needs fontconfig and Valcon's fonts."""
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ElementTree

FILES = pathlib.Path(__file__).resolve().parents[1] / "common/includes/usr"
FONTS = FILES / "share/valcon/office-fonts.conf"
UNITS = FILES / "lib/systemd/user"
WANTED = {"Aptos": "Liberation Sans", "Segoe UI": "Noto Sans", "Consolas": "Liberation Mono", "Georgia": "Noto Serif"}


class OfficeFonts(unittest.TestCase):
    def test_stand_ins(self):
        aliases = {alias.findtext("family"): alias.findtext("accept/family") for alias in ElementTree.parse(FONTS).iter("alias")}
        for font, stand_in in WANTED.items():
            self.assertEqual(aliases.get(font), stand_in, font)

    def test_service(self):
        """The service starts at login, and copies the file that is there, once."""
        self.assertEqual((UNITS / "default.target.wants/valcon-office-fonts.service").resolve(), UNITS / "valcon-office-fonts.service")
        lines = dict(line.split("=", 1) for line in (UNITS / "valcon-office-fonts.service").read_text().splitlines() if "=" in line)
        source, target = lines["ExecStart"].split()[-2:]
        self.assertEqual(source, "/" + str(FONTS.relative_to(FILES.parent)))
        self.assertEqual(lines["ConditionPathExists"], "!" + target)

    @unittest.skipUnless(shutil.which("fc-match") and "Noto Serif" in subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout, "needs Valcon's fonts")
    def test_match(self):
        with tempfile.TemporaryDirectory() as home:
            folder = pathlib.Path(home, "fontconfig/conf.d")
            folder.mkdir(parents=True)
            shutil.copy(FONTS, folder / "60-valcon-office.conf")
            for font, stand_in in WANTED.items():
                found = subprocess.run(["fc-match", "-f", "%{family}", font], env={**os.environ, "XDG_CONFIG_HOME": home}, capture_output=True, text=True).stdout
                self.assertIn(stand_in, found, font)


if __name__ == "__main__":
    unittest.main()
