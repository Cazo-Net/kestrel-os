#!/usr/bin/env python3
"""Tests of the default programs in Settings: python3 test_apps_page.py. Needs python3-pyside6.qtwidgets."""
import os
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
os.environ["QT_QPA_PLATFORM"] = "offscreen"
home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
os.environ.pop("XDG_DATA_HOME", None)
USR = pathlib.Path(__file__).resolve().parents[1] / "includes/usr"
USR = USR if USR.is_dir() else pathlib.Path("/usr")
sys.path[:0] = [str(USR / "lib/valcon-settings"), str(USR.parents[2] / "desktops/kde/includes/usr/lib/valcon"), "/usr/lib/valcon"]

from pages import apps

MAIL = "[Desktop Entry]\nType=Application\nName={}\nCategories=Network;Email;\nNoDisplay={}\n"
KIND = next(k for k in apps.KINDS if k[0] == "Email")


class Programs(unittest.TestCase):
    def test_apps_from_flathub_and_websites(self):
        """An app from the store can be chosen by its name, and so can a website for email."""
        for name, words, hidden in ((".local/share/flatpak/exports/share/applications/org.mozilla.thunderbird.desktop", "Thunderbird", "false"),
                                    (".local/share/applications/valcon-webmail-gmail.desktop", "Gmail, in the browser", "true"),
                                    (".local/share/applications/helper.desktop", "Helper", "true")):
            path = pathlib.Path(home.name) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(MAIL.format(words, hidden))
        installed = apps.programs()
        self.assertEqual(installed["org.mozilla.thunderbird.desktop"]["Name"], "Thunderbird")
        found = {name for name, d in installed.items() if apps.fits(name, d, *KIND[1:])}
        self.assertLessEqual({"org.mozilla.thunderbird.desktop", "valcon-webmail-gmail.desktop"}, found)
        self.assertNotIn("helper.desktop", found)
        self.assertFalse(apps.fits("valcon-webmail-gmail.desktop", installed["valcon-webmail-gmail.desktop"], ("text/html",), "WebBrowser"))


if __name__ == "__main__":
    unittest.main()
