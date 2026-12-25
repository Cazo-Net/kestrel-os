#!/usr/bin/env python3
"""Check the rules of the first-start setup and its languages. Needs X11's keyboard files, no Valcon."""
import pathlib
import re
import sys
import tempfile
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

    def test_every_language_is_made(self):
        """Debian lists some, such as Hindi, without ".UTF-8"."""
        text = (HERE / "apply").read_text()
        code = text[text.index("def save_region"):text.index('    run("update-locale"')]
        with tempfile.TemporaryDirectory() as folder:
            listed = pathlib.Path(folder, "locale.gen")
            made = []
            names = {"re": re, "Path": lambda _name: listed, "run": lambda *command: made.append(command)}
            exec(code, names)
            for locale, line in (("hi_IN", "hi_IN UTF-8"), ("ar_EG", "ar_EG.UTF-8 UTF-8")):
                listed.write_text(f"# en_US.UTF-8 UTF-8\n# {locale} ISO-8859-6\n# {line}  \n# zu_ZA UTF-8\n")
                names["save_region"]({"language": locale, "zone": ""})
                self.assertIn(line, listed.read_text().splitlines())
                self.assertIn("# zu_ZA UTF-8", listed.read_text().splitlines())
            self.assertEqual(made, [("locale-gen",)] * 2)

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

    def test_any_password(self):
        for good in ("1", "short", "valcon", "aaaa", "12345", " a:b ", "Kestrel-flies-42"):
            self.assertEqual(rules.password_problem(good), "", good)
            self.assertEqual(rules.disk_password_problem(good), "", good)
        for wrong in ("", "tab\tinside", "two\nlines", "x" * 501):
            self.assertTrue(rules.password_problem(wrong), repr(wrong))
            self.assertTrue(rules.disk_password_problem(wrong), repr(wrong))
        # The boot screen may not be able to type these.
        self.assertEqual(rules.password_problem("Пароль"), "")
        self.assertTrue(rules.disk_password_problem("Пароль"))


if __name__ == "__main__":
    unittest.main()
