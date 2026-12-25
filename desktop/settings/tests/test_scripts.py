#!/usr/bin/env python3
"""The list that Settings writes for Fcitx, which types Chinese, Japanese, Korean and Vietnamese."""
import pathlib
import runpy
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path.insert(0, str(PROGRAM))
sys.dont_write_bytecode = True
import scripts  # noqa: E402


class Scripts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.said = []
        for name, value in (("FOLDER", self.root / "fcitx5"), ("FOR_X11", self.root / "env/typing.sh"), ("FOR_MOUSE", self.root / "env/keyboard.sh"), ("run", lambda *_a, **_k: ""),
                            ("write", lambda *words: self.said.append(words[-1]))):
            patch = mock.patch.object(scripts, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def names(self):
        found = scripts.ini(scripts.FOLDER / "profile")
        return [found[part]["Name"] for part in found.sections() if "/Items/" in part]

    def test_on_and_off(self):
        scripts.choose("pinyin", "us")
        self.assertEqual(self.said, ["", scripts.STARTER])
        self.assertEqual(self.names(), ["keyboard-us", "pinyin"])
        self.assertEqual(scripts.current(str(scripts.STARTER)), "pinyin")
        self.assertIn("0=cloudpinyin", (scripts.FOLDER / "config").read_text())
        self.assertTrue(scripts.FOR_X11.exists())
        scripts.choose("", "us")
        self.assertEqual(self.said[-1], "")
        self.assertFalse(scripts.FOR_X11.exists())
        self.assertEqual(scripts.current(""), "")

    def test_the_keyboard_on_the_screen_and_fcitx_take_turns(self):
        scripts.choose("pinyin", "us")
        scripts.show_keyboard(True)
        self.assertEqual(self.said[-1], scripts.SCREEN_KEYBOARD)
        self.assertEqual(scripts.current(str(scripts.SCREEN_KEYBOARD)), "")
        self.assertFalse(scripts.FOR_X11.exists())
        self.assertIn("KWIN_IM_SHOW_ALWAYS=1", scripts.FOR_MOUSE.read_text())
        scripts.choose("pinyin", "us")
        self.assertFalse(scripts.FOR_MOUSE.exists())
        scripts.show_keyboard(True)
        scripts.show_keyboard(False)
        self.assertEqual(self.said[-1], "")
        self.assertFalse(scripts.FOR_MOUSE.exists())

    def test_what_the_user_added_stays(self):
        scripts.choose("pinyin", "us")
        profile = scripts.FOLDER / "profile"
        profile.write_text(profile.read_text() + "\n[Groups/0/Items/2]\nName=m17n_ar_kbd\nLayout=\n")
        (scripts.FOLDER / "config").write_text("mine\n")
        scripts.choose("mozc", "de-neo")
        self.assertEqual(self.names(), ["keyboard-de-neo", "mozc", "m17n_ar_kbd"])
        self.assertEqual((scripts.FOLDER / "config").read_text(), "mine\n")

    def test_each_has_its_package(self):
        self.assertEqual(set(runpy.run_path(str(PROGRAM / "admin"))["TYPING"]), set(scripts.KINDS))


if __name__ == "__main__":
    unittest.main()
