#!/usr/bin/env python3
"""Check the rules of the first-start setup and its languages. Needs X11's keyboard files and libzxcvbn0, no Valcon."""
import pathlib
import re
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent.parent / "setup/includes/usr/lib/valcon-setup"
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import rules


class Rules(unittest.TestCase):
    def test_languages_point_to_real_layouts_and_zones(self):
        codes, zones = {code for _name, code in rules.layouts()}, rules.zones()
        listed = rules.languages()
        self.assertEqual(listed[0][0], "en_US")
        for locale, _name, layout, zone in listed:
            self.assertRegex(locale, "^[a-z]{2}_[A-Z]{2}$")
            self.assertIn(layout, codes)
            self.assertIn(zone, zones)

    def test_other_scripts_keep_latin_letters(self):
        self.assertEqual(rules.keyboard("ara"), ("us,ara", rules.SWITCH))
        self.assertEqual(rules.keyboard("de"), ("de", ""))
        for layout in ("ara", "ru", "ua", "in"):
            self.assertIn(layout, rules.OTHER_SCRIPTS)

    def test_region(self):
        good = {"language": "de_DE", "layout": "de", "zone": "Europe/Berlin"}
        self.assertEqual(rules.region_problem(good), "")
        for wrong in ({"language": "xx_XX"}, {"layout": "../../etc/passwd"}, {"layout": "us;id"}, {"zone": "../passwd"}):
            self.assertTrue(rules.region_problem(good | wrong), wrong)

    def test_names(self):
        self.assertEqual(rules.name_problem("Robin Téster"), "")
        for wrong in ("", "  ", "a:b", "a,b", "a\nb", "x" * 61):
            self.assertTrue(rules.name_problem(wrong), repr(wrong))
        self.assertEqual(rules.user_name_from("Élodie Durand"), "elodie")
        self.assertEqual(rules.user_name_from("李 雷"), "")
        self.assertEqual(rules.user_name_from("9lives"), "lives")

    def test_user_names(self):
        self.assertEqual(rules.user_problem("robin", {"root"}), "")
        for wrong in ("", "root", "Robin", "-x", "a b", "a:b", "x" * 32, "robin\n"):
            self.assertTrue(rules.user_problem(wrong, {"root"}), repr(wrong))

    def test_passwords(self):
        self.assertEqual(rules.password_problem("Kestrel-flies-42", "robin"), "")
        for wrong in ("short", "robin-robin-1", "valcon2026!", "aaaabbbb!", "x-12345-y", "zz-98765-y", "tab\tinside-it"):
            self.assertTrue(rules.password_problem(wrong, "robin"), wrong)
        self.assertEqual(rules.password_problem("Пароль-длинный"), "")
        self.assertTrue(rules.disk_password_problem("Пароль-длинный"))

    def test_disk_passwords(self):
        for good in ("Kestrel-flies-42", "blue-tiger-lamp-42", "correct horse battery"):
            self.assertEqual(rules.disk_password_problem(good, "robin"), "", good)
        for wrong in ("Summer2026", "liverpool2026", "P@ssw0rd2026", "MyDogRex2019!", "Kestrel-42", "robin-1234-x"):
            self.assertTrue(rules.disk_password_problem(wrong, "robin"), wrong)


if __name__ == "__main__":
    unittest.main()
