#!/usr/bin/env python3
"""Checks of the bookmarks that Valcon gives Firefox. Needs firefox-esr with Valcon's files in place; needs no screen."""
import contextlib
import importlib.util
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True
DESKTOP = pathlib.Path(__file__).resolve().parents[1]
INSTALLED = pathlib.Path("/usr/share/firefox-esr/distribution/distribution.ini")
SITE = "https://valcon.cazonet.org"
BAR = [("Valcon", f"{SITE}/"), ("Documentation", f"{SITE}/docs/"), ("Tools", f"{SITE}/docs/tools/"), ("Apps", f"{SITE}/apps/")]
QUERY = """SELECT b.title, p.url FROM moz_bookmarks b JOIN moz_places p ON p.id = b.fk
           JOIN moz_bookmarks bar ON bar.id = b.parent WHERE bar.guid = 'toolbar_____' ORDER BY b.position"""


def preferences():
    """The private browser's own settings."""
    file = DESKTOP / "privacy/includes/usr/lib/valcon-privacy/browse.py"
    spec = importlib.util.spec_from_file_location("browse", file)
    browse = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(browse)
    return browse.PREFERENCES


@unittest.skipUnless(INSTALLED.exists(), "Firefox with Valcon's files is not installed")
class Bookmarks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = pathlib.Path(folder.name)

    def start(self, done='distribution.valcon.bookmarksProcessed", true'):
        """Start Firefox until it has written down that it is done, then close it."""
        firefox = subprocess.Popen(["firefox-esr", "--headless", "--no-remote", "--profile", str(self.profile), "about:blank"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end, prefs = time.monotonic() + 120, self.profile / "prefs.js"
            while not (prefs.exists() and done in prefs.read_text()):
                self.assertLess(time.monotonic(), end, "Firefox did not get ready")
                time.sleep(0.5)
            time.sleep(5)
        finally:
            firefox.terminate()
            firefox.wait(60)

    def bar(self, change=None):
        with contextlib.closing(sqlite3.connect(self.profile / "places.sqlite")) as places, places:
            if change:
                places.execute(change)
            return places.execute(QUERY).fetchall()

    def test_new_profile_and_removed_bookmark(self):
        self.start()
        self.assertEqual(self.bar(), BAR)
        with contextlib.closing(sqlite3.connect(self.profile / "favicons.sqlite")) as icons:
            pages = icons.execute("SELECT page_url FROM moz_pages_w_icons WHERE page_url LIKE ?", (f"{SITE}/%",))
            self.assertCountEqual([url for url, in pages], [url for _, url in BAR])
        self.bar("DELETE FROM moz_bookmarks WHERE title = 'Apps'")
        self.start()
        self.assertEqual(self.bar(), BAR[:3])

    def test_private_browser_has_none(self):
        text = "".join(f'user_pref("{k}", {str(v).lower() if isinstance(v, (bool, int)) else chr(34) + v + chr(34)});\n'
                       for k, v in preferences().items())
        (self.profile / "user.js").write_text(text)
        self.start(done="browser.migration.version")
        self.assertEqual(self.bar(), [])


if __name__ == "__main__":
    unittest.main()
