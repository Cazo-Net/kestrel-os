#!/usr/bin/env python3
"""Choosing a language, and what is installed for it. Then a second keyboard layout, which brings its shortcut."""
import os
import pathlib
import runpy
import sys
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
SHARED = HERE.parents[2] / "desktops/kde/includes/usr/lib/valcon"
SETUP = HERE.parents[2] / "setup/includes/usr/lib/valcon-setup"
sys.path[:0] = [str(PROGRAM), str(SHARED)]
sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pages import keyboard, region  # noqa: E402
from system import Cancelled, Failed  # noqa: E402

ADMIN = runpy.run_path(str(PROGRAM / "admin"))


class Packages(unittest.TestCase):
    known = {"firefox-esr-l10n-ar", "firefox-esr-l10n-es-ar", "firefox-esr-l10n-es-es", "firefox-esr-l10n-pt-br", "firefox-esr-l10n-pt-pt",
             "hunspell-ar", "hunspell-es", "hunspell-pt-br", "libreoffice-l10n-ar"}

    def test_the_packages_of_a_language(self):
        words = ADMIN["words_for"]
        self.assertEqual(words("ar_EG", self.known, False), ["firefox-esr-l10n-ar", "hunspell-ar"])
        self.assertEqual(words("ar_SA", self.known, True), ["firefox-esr-l10n-ar", "hunspell-ar", "libreoffice-l10n-ar"])
        self.assertEqual(words("es_ES", self.known, False), ["firefox-esr-l10n-es-es", "hunspell-es"])
        self.assertEqual(words("pt_BR", self.known, False), ["firefox-esr-l10n-pt-br", "hunspell-pt-br"])
        self.assertEqual(words("ja_JP", self.known, False), [])

    @unittest.skipUnless(ADMIN["LOCALES"].exists(), "needs Debian's list of locales")
    def test_every_language_of_the_setup_can_be_made(self):
        known = ADMIN["locales"]()
        self.assertEqual(known["hi_IN"], "hi_IN UTF-8")
        self.assertEqual(known["ar_EG"], "ar_EG.UTF-8 UTF-8")
        with mock.patch.object(region, "LANGUAGES", SETUP / "languages.tsv"):
            listed = region.languages()
        self.assertIn(("de_DE", "Deutsch"), listed)
        self.assertEqual([code for code, _name in listed if code not in known], [])


class Language(unittest.TestCase):
    def choose(self, code, answer=None, made=""):
        with mock.patch.object(region, "as_admin", side_effect=answer), mock.patch.object(region, "write") as write, \
                mock.patch.object(region, "run", return_value=made):
            try:
                region.set_language(code)
            except Failed as error:
                self.said = str(error)
            return [call.args[-1] for call in write.call_args_list]

    def test_it_is_written_for_the_next_login(self):
        self.assertEqual(self.choose("ar_EG"), ["ar_EG.UTF-8", "ar"])

    def test_without_the_password_nothing_changes(self):
        self.assertEqual(self.choose("ar_EG", Cancelled("no")), [])

    def test_without_the_internet_the_desktop_changes_all_the_same(self):
        self.assertEqual(self.choose("ar_EG", Failed("No internet."), "C\nar_EG.utf8\n"), ["ar_EG.UTF-8", "ar"])
        self.assertIn("No internet.", self.said)
        self.assertEqual(self.choose("ar_EG", Failed("No room."), "C\n"), [])


class Layouts(unittest.TestCase):
    def add(self, chosen, options):
        with mock.patch.object(keyboard, "options", return_value=options), mock.patch.object(keyboard, "set_option") as shortcut, \
                mock.patch.object(keyboard, "set_layouts") as layouts:
            keyboard.add_layout(chosen, ("ara", ""))
        layouts.assert_called_once_with([*chosen, ("ara", "")])
        return shortcut.called

    def test_the_second_layout_brings_a_shortcut(self):
        self.assertTrue(self.add([("us", "")], []))
        self.assertTrue(self.add([("us", "")], ["caps:escape"]))
        self.assertFalse(self.add([("us", "")], ["grp:toggle"]))
        self.assertFalse(self.add([("us", ""), ("de", "")], []))     # the person chose to have none


if __name__ == "__main__":
    unittest.main()
