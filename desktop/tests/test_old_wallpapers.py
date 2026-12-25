#!/usr/bin/env python3
"""Who still has a wallpaper from before must see a new one, not a black screen. Needs no desktop."""
import importlib.machinery
import importlib.util
import pathlib
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

sys.dont_write_bytecode = True
KDE = pathlib.Path(__file__).resolve().parents[1] / "desktops/kde"
SCRIPT = KDE / "includes/usr/lib/valcon/old-wallpapers"
OLD = dict(line.split() for line in SCRIPT.read_text().partition("<<END\n")[2].partition("END\n")[0].splitlines())
NEW = re.findall(r'"([A-Z][a-z]+)":', re.search(r"^PICTURES = \{.*?\}", (KDE / "wallpapers/generate.py").read_text(), re.M | re.S)[0])
# All pictures that Valcon had on 24 December 2026
BEFORE = {"Dark", "Light", "Arctic", "Crimson", "Forest", "Violet", "Sunset", "Daylight", "Frost", "Ember", "Morning", "Dusk",
          "Radar", "Aurora", "Dunes", "Neon", "Trail", "Eclipse", "Network", "Paper", "Silk"}

loader = importlib.machinery.SourceFileLoader("valcon_desktop", str(KDE / "includes/usr/bin/valcon-desktop"))
desktop = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_desktop", loader))
loader.exec_module(desktop)


class TestOldWallpapers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.all = pathlib.Path(folder.name).resolve()
        for name in NEW:
            self.make(f"Valcon{name}")
        patch = mock.patch.object(desktop, "WALLPAPERS", self.all)
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, name):
        (self.all / name / "contents/images").mkdir(parents=True)
        (self.all / name / "metadata.json").write_text(name)

    def change(self):
        return subprocess.run(["sh", SCRIPT, self.all], check=True, capture_output=True, text=True).stderr

    def test_every_old_picture_leads_to_a_new_one(self):
        self.assertEqual(set(OLD), BEFORE)
        self.assertLessEqual(set(OLD.values()), set(NEW))
        for name in OLD:
            self.make(f"Valcon{name}")
        for _ in range(2):      # a second update changes nothing
            self.assertEqual(self.change(), "")
            for old, new in OLD.items():
                self.assertEqual((self.all / f"Valcon{old}/metadata.json").read_text(), f"Valcon{new}")
        self.assertEqual({p.name for p in self.all.iterdir()}, {f"Valcon{n}" for n in (*OLD, *NEW)})

    def test_other_pictures_stay(self):
        for name in ("Next", "Holiday", "ValconMine"):
            self.make(name)
        self.change()
        for name in ("Next", "Holiday", "ValconMine"):
            self.assertEqual((self.all / name / "metadata.json").read_text(), name)

    def test_an_old_picture_stays_without_its_new_one(self):
        self.make("ValconRadar")
        for file in sorted((self.all / "ValconBlades").rglob("*"), reverse=True):
            file.rmdir() if file.is_dir() else file.unlink()
        (self.all / "ValconBlades").rmdir()
        self.assertIn("ValconBlades is missing", self.change())
        self.assertEqual((self.all / "ValconRadar/metadata.json").read_text(), "ValconRadar")

    def test_every_theme_has_a_picture(self):
        for path in (KDE / "themes").glob("*.toml"):
            self.assertIn(tomllib.loads(path.read_text())["wallpaper"]["name"], NEW, path.name)

    def test_the_list_has_each_picture_once(self):
        self.change()
        with mock.patch.object(desktop, "themes", return_value={"plume": {"wallpaper": "ValconFeathers"}}):
            self.assertEqual(sorted(desktop.wallpapers()), sorted(n.lower() for n in NEW))
            self.assertEqual(desktop.picture("radar"), self.all / "ValconBlades")
            for shown, name in (("ValconPaper", "snow"), ("ValconFeathers", "theme"), ("ValconBasalt", "basalt")):
                with mock.patch.object(desktop, "plasma", return_value=f"file://{self.all}/{shown}/"), \
                        mock.patch.object(desktop, "current_theme", return_value="plume"):
                    self.assertEqual(desktop.wallpaper(), name)


if __name__ == "__main__":
    unittest.main()
