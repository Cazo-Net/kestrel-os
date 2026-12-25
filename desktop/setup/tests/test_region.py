#!/usr/bin/env python3
"""The paper size and the units follow the country, also for those who choose another country's language."""
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-setup"
sys.path.insert(0, str(PROGRAM if PROGRAM.exists() else "/usr/lib/valcon-setup"))
sys.dont_write_bytecode = True
import rules  # noqa: E402


class Paper(unittest.TestCase):
    def test_the_country_decides(self):
        a4 = {"LC_PAPER": "en_DK", "LC_MEASUREMENT": "en_DK"}
        for language, zone, expected in (("en_US", "America/New_York", {}), ("en_US", "Europe/Berlin", a4), ("en_US", "Asia/Riyadh", a4),
                                         ("en_US", "UTC", {}), ("de_DE", "Europe/Berlin", {}), ("ar_EG", "Africa/Cairo", {}),
                                         ("es_ES", "America/Mexico_City", {"LC_PAPER": "en_US"}), ("en_US", "America/Toronto", {})):
            self.assertEqual(rules.paper(language, zone), expected, (language, zone))

    def test_every_suggested_zone_has_the_paper_of_its_language(self):
        for language, _name, _layout, zone in rules.languages():
            self.assertEqual(rules.paper(language, zone), {}, language)


if __name__ == "__main__":
    unittest.main()
