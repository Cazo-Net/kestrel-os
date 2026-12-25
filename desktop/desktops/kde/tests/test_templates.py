#!/usr/bin/env python3
"""Checks of the blank documents in the menu "New" of the file manager."""
import configparser
import pathlib
import unittest
import xml.etree.ElementTree as ElementTree
import zipfile

SHARE = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/share"


class Templates(unittest.TestCase):
    def test_entries(self):
        files = set()
        for entry in (SHARE / "templates").glob("*.desktop"):
            text = configparser.ConfigParser(interpolation=None)
            text.read(entry, "utf-8")
            text = text["Desktop Entry"]
            self.assertEqual(text["Type"], "Link")
            self.assertTrue(text["Name"].endswith("..."), "the file's name is this one without three dots, and with a … it keeps them")
            files.add(text["URL"].removeprefix("/usr/share/"))
        self.assertEqual(files, {f"valcon/templates/{file.name}" for file in (SHARE / "valcon/templates").iterdir()})
        self.assertEqual(len(files), 3)

    def test_documents(self):
        """Whole files, that don't name whoever made them."""
        for file in (SHARE / "valcon/templates").iterdir():
            with zipfile.ZipFile(file) as archive:
                self.assertIsNone(archive.testzip())
                self.assertFalse([name for name in archive.namelist() if name.startswith("docProps/")], file.name)
                for name in archive.namelist():
                    if name.endswith((".xml", ".rels")):
                        ElementTree.fromstring(archive.read(name))


if __name__ == "__main__":
    unittest.main()
