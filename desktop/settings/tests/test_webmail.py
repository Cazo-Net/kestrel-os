#!/usr/bin/env python3
"""Tests of the websites that can write emails: python3 test_webmail.py"""
import importlib.machinery
import importlib.util
import pathlib
import subprocess
import sys
import unittest

sys.dont_write_bytecode = True
USR = pathlib.Path(__file__).resolve().parents[1] / "includes/usr"
USR = USR if USR.is_dir() else pathlib.Path("/usr")
loader = importlib.machinery.SourceFileLoader("webmail", str(USR / "lib/valcon-settings/webmail"))
webmail = importlib.util.module_from_spec(importlib.util.spec_from_loader("webmail", loader))
loader.exec_module(webmail)


class Webmail(unittest.TestCase):
    def test_a_link_stays_whole(self):
        self.assertEqual(webmail.address("gmail", "mailto:a@b.org?subject=x y&body=1%262#z"),
                         "https://mail.google.com/mail/?extsrc=mailto&url=mailto%3Aa%40b.org%3Fsubject%3Dx%20y%26body%3D1%25262%23z")

    def test_nothing_but_mail(self):
        for link in ("", "https://example.org", "javascript:alert(1)", "--help"):
            self.assertEqual(webmail.address("outlook", link), "https://outlook.live.com/mail/0/")

    def test_entries(self):
        """Every site is a choice in Settings, and none of them is used before someone chose it."""
        entries = sorted((USR / "share/applications").glob("valcon-webmail-*.desktop"))
        self.assertEqual({e.stem.removeprefix("valcon-webmail-") for e in entries}, set(webmail.SITES))
        for e in entries:
            text = e.read_text()
            self.assertIn(f"\nExec=/usr/lib/valcon-settings/webmail {e.stem.removeprefix('valcon-webmail-')} %u\n", text)
            self.assertNotIn("\nMimeType=", text)
            self.assertEqual(subprocess.run(["desktop-file-validate", e], capture_output=True, text=True).stdout, "")


if __name__ == "__main__":
    unittest.main()
