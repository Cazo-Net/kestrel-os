#!/usr/bin/python3
"""Which font shows which language. Needs the image's fonts, so it is skipped where they are missing."""
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

OURS = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/share/valcon/fonts.conf"
DEBIAN = pathlib.Path("/etc/fonts")
NEEDED = "Vazirmatn", "Noto Sans Hebrew", "Cascadia Mono", "JetBrains Mono", "Noto Color Emoji", "Noto Sans Symbols2"


def there(family):
    return bool(subprocess.run(["fc-list", family], capture_output=True, text=True).stdout)


@unittest.skipUnless(shutil.which("fc-match") and all(map(there, NEEDED)), "the image's fonts are not here")
class Fonts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        parts = pathlib.Path(folder.name, "conf.d")
        shutil.copytree(DEBIAN / "conf.d", parts)
        (parts / "59-valcon.conf").unlink(missing_ok=True)
        shutil.copy(OURS, parts / "59-valcon.conf")
        main = pathlib.Path(folder.name, "fonts.conf")
        main.write_text((DEBIAN / "fonts.conf").read_text().replace(">conf.d<", f">{parts}<"))
        cls.env = {**os.environ, "FONTCONFIG_FILE": str(main)}

    def fonts(self, wanted):
        done = subprocess.run(["fc-match", "-s", "-f", "%{family[0]}\n", wanted], env=self.env, capture_output=True, text=True, check=True)
        self.assertEqual(done.stderr, "")
        return done.stdout.splitlines()

    def test_each_language_has_its_own_font(self):
        for wanted, font in (("sans-serif:lang=ar", "Vazirmatn"), ("sans-serif:lang=fa", "Vazirmatn"), ("sans-serif:lang=ur", "Vazirmatn"),
                             ("sans-serif:lang=he", "Noto Sans Hebrew"), ("serif:lang=ar", "Noto Naskh Arabic"),
                             ("serif:lang=ur", "Noto Nastaliq Urdu"), ("monospace:lang=ar", "Cascadia Mono")):
            self.assertEqual(self.fonts(wanted)[0], font, wanted)

    def test_latin_letters_stay_as_they_were(self):
        for wanted, font in (("sans-serif", "Noto Sans"), ("serif", "Noto Serif"), ("monospace", "Noto Mono"), ("Inter", "Inter")):
            self.assertEqual(self.fonts(wanted + ":lang=en")[0], font, wanted)

    def test_a_terminal_takes_arabic_letters_of_one_width(self):
        fonts = self.fonts("JetBrains Mono:lang=ar")
        self.assertLess(fonts.index("Cascadia Mono"), fonts.index("Vazirmatn"))

    def test_emoji_are_not_at_the_end(self):
        self.assertLess(self.fonts("JetBrains Mono").index("Noto Color Emoji"), 5)


if __name__ == "__main__":
    unittest.main()
