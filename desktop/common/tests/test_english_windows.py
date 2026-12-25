"""The words in our windows are English, so an Arabic or Hebrew desktop must not turn the windows around."""
import re
import subprocess
import unittest
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[2]


class EnglishWindows(unittest.TestCase):
    def test_every_window_stays_left_to_right(self):
        files = subprocess.run(["grep", "-rlIE", r"= QApplication\(", "--exclude-dir=tests", DESKTOP], capture_output=True, text=True).stdout.split()
        files = [f for f in files if "/includes/" in f]
        self.assertGreater(len(files), 10)
        for f in files:
            text = Path(f).read_text()
            with self.subTest(f):
                self.assertRegex(text, r"\.setLayoutDirection\(Qt\.LayoutDirection\.LeftToRight\)")
                self.assertRegex(text, re.compile(r"^\s*from PySide6\.QtCore import .*\bQt\b", re.M))


if __name__ == "__main__":
    unittest.main()
