#!/usr/bin/python3
"""Tests of valcon-other-file: which address a .url file may open, and that every kind of file it is asked about has words."""
import importlib.machinery
import importlib.util
import os
import pathlib
import tempfile
import unittest
from xml.etree import ElementTree

INCLUDES = pathlib.Path(__file__).resolve().parents[1] / "includes"
loader = importlib.machinery.SourceFileLoader("other_file", str(INCLUDES / "usr/bin/valcon-other-file"))
other = importlib.util.module_from_spec(importlib.util.spec_from_loader("other_file", loader))
loader.exec_module(other)


class OtherFile(unittest.TestCase):
    def address(self, data):
        with tempfile.TemporaryDirectory() as folder:
            path = pathlib.Path(folder, "a.url")
            path.write_bytes(data)
            return other.website(path)

    def test_websites(self):
        good = "https://example.com/a?b=c=d&e=%20"
        self.assertEqual(self.address(f"[InternetShortcut]\r\nURL={good}\r\nIconIndex=0\r\n".encode()), good)
        self.assertEqual(self.address(f"\ufeff[InternetShortcut]\r\nurl = {good}\r\n".encode()), good)
        self.assertEqual(self.address(f"[InternetShortcut]\r\nURL={good}\r\n".encode("utf-16")), good)
        self.assertEqual(self.address(f"[DEFAULT]\r\nBASEURL=http://other.example/\r\nURL=http://no.example\r\n[InternetShortcut]\r\nURL={good}\r\n".encode()), good)

    def test_nothing_but_websites(self):
        for bad in ("file:///etc/passwd", "file://server/share/a.exe", "smb://server/share", "javascript:alert(1)", "steam://run/1", "http:///x", "https://a b", "http://[", "--help", ""):
            self.assertIsNone(self.address(f"[InternetShortcut]\nURL={bad}\n".encode()), bad)
        for data in (b"", b"\0" * 99999, b"URL=https://example.com", b"\xff\xfe\x00"):
            self.assertIsNone(self.address(data), data[:30])
        with tempfile.TemporaryDirectory() as folder:
            os.mkfifo(f"{folder}/a.url")
            self.assertIsNone(other.website(f"{folder}/a.url"))     # and doesn't wait for it

    def test_every_kind_has_words(self):
        entry = (INCLUDES / "usr/share/applications/valcon-other-file.desktop").read_text()
        kinds = next(line for line in entry.splitlines() if line.startswith("MimeType=")).partition("=")[2].strip(";").split(";")
        named = {kind.get("type"): [g.get("pattern") for g in kind.findall("{*}glob")]
                 for kind in ElementTree.parse(INCLUDES / "usr/share/mime/packages/valcon-office.xml").getroot()}
        for pattern in [p for kind in kinds for p in named.get(kind, [])] + ["*.lnk", "winmail.dat", "*.tnef"]:
            self.assertIn(os.path.splitext(pattern)[1], other.WORDS)
        self.assertEqual(other.say("/a/B.ACCDB"), other.WORDS[".mdb"])

    def test_keys_of_servers_leave_pgp_alone(self):
        starts = [match.get("value") for kind in ElementTree.parse(INCLUDES / "usr/share/mime/packages/valcon-office.xml").getroot()
                  if kind.get("type") == "application/x-pem-key" for match in kind.iterfind(".//{*}match")]
        for line, is_key in {"-----BEGIN PRIVATE KEY-----": True, "-----BEGIN RSA PRIVATE KEY-----": True, "-----BEGIN PGP MESSAGE-----": False,
                             "-----BEGIN PGP SIGNATURE-----": False, "-----BEGIN PGP PRIVATE KEY BLOCK-----": False}.items():
            self.assertEqual(any(line.startswith(start) for start in starts), is_key, line)


if __name__ == "__main__":
    unittest.main()
