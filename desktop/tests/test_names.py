#!/usr/bin/env python3
"""The names of Valcon's own apps come from one file, and every place that shows one agrees with it: python3 test_names.py

Fails when an entry, a menu, a message or a page still has a name that names.json no longer has. scripts/app-names.py
puts that right.
"""
import importlib.util
import pathlib
import subprocess
import sys
import unittest

TOP = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = TOP / "scripts/app-names.py"
sys.path.insert(0, str(TOP / "desktop/desktops/kde/includes/usr/lib/valcon"))
import valcon_names  # noqa: E402

spec = importlib.util.spec_from_file_location("app_names", SCRIPT)
app_names = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app_names)


class Names(unittest.TestCase):
    def test_every_place_has_the_names_of_the_one_file(self):
        done = subprocess.run([sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_only_the_system_is_called_valcon(self):
        for key, app in valcon_names.ALL.items():
            self.assertNotIn("Valcon", app["name"], key)
            self.assertTrue(app["old"], key)

    def test_a_made_up_name_has_a_plain_word_beside_it(self):
        self.assertEqual(valcon_names.name("files"), valcon_names.ALL["files"]["name"])
        for key, app in valcon_names.ALL.items():
            self.assertEqual(valcon_names.both(key), f"{app['name']} ({app['word']})" if app["word"] else app["name"])

    def test_no_name_is_also_an_old_name(self):
        """Or the script would rename what is right, and two apps could not be told apart."""
        now = [app["name"] for app in valcon_names.ALL.values()]
        old = [name for app in valcon_names.ALL.values() for name in app["old"]]
        self.assertEqual(len(set(now)), len(now))
        self.assertEqual(set(now) & set(old), set())

    def test_every_app_has_its_entry(self):
        self.assertEqual(set(app_names.ENTRIES), set(valcon_names.ALL))
        for key, paths in app_names.ENTRIES.items():
            for path in paths:
                text = (TOP / path).read_text()
                self.assertIn(f"\nName={valcon_names.name(key)}\n", text, path)
                if valcon_names.word(key):
                    self.assertIn(f"\nGenericName={valcon_names.word(key)}\n", text, path)
                if "\nKeywords=" in text:      # so that the old name and the plain word still find it
                    words = text.split("\nKeywords=")[1].split("\n")[0].split(";")
                    for word in [valcon_names.word(key), *valcon_names.ALL[key]["old"]]:
                        self.assertIn(word.lower(), [*words, ""], path)

    def test_an_old_name_in_a_text_is_seen(self):
        pattern, now = app_names.old_names(valcon_names.ALL)
        self.assertEqual(app_names.renamed('say("Open Valcon Files.\\nValcon Store has more")', pattern, now), 'say("Open Darjon.\\nMatjon has more")')
        self.assertEqual(app_names.renamed('FOLDER = "Valcon Backup"', pattern, now), 'FOLDER = "Valcon Backup"')


if __name__ == "__main__":
    unittest.main()
