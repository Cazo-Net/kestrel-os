#!/usr/bin/env python3
"""known-holes.py on a small made-up system with made-up holes. Needs python3-apt and Go, no network."""
import contextlib
import io
import json
import pathlib
import runpy
import tempfile
import unittest
import zipfile
from unittest import mock

PROGRAM = runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1] / "known-holes.py"))
STATUS = """Package: linux-image-new
Status: install ok installed
Source: linux
Version: 7.3.4-1~bpo13+1

Package: libssl3t64
Status: install ok installed
Source: openssl (3.5.1-1)
Version: 3.5.1-1+b1

Package: gone
Status: deinstall ok config-files
Version: 1
"""


def hole(number, kind, name, *events):
    return {"id": number, "affected": [{"package": {"ecosystem": kind, "name": name}, "ranges": [{"type": "ECOSYSTEM", "events": list(events)}]}]}


class Holes(unittest.TestCase):
    def test_versions(self):
        def repair(version, *events):
            return PROGRAM["repair"](version, hole("X", "Go", "x", *events)["affected"][0])
        both = {"introduced": "0"}, {"fixed": "1.2.0"}, {"introduced": "2.0"}, {"fixed": "2.0.5"}
        self.assertEqual(repair("v1.1.9", *both), "1.2.0")
        self.assertEqual(repair("1.2.0-rc1", *both), "1.2.0")
        self.assertIsNone(repair("1.2", *both))
        self.assertEqual(repair("2.0.0.Final", *both), "2.0.5")
        self.assertIsNone(repair("2.0.10", *both))
        self.assertIsNone(repair("0.60.0", {"introduced": "0"}, {"fixed": "0.0.0-20180925071336-cf3bd585ca2a"}))
        self.assertEqual(repair("1.0", {"introduced": "0"}), "")
        self.assertEqual(repair("1.0", {"introduced": "0"}, {"last_affected": "1.0"}), "")
        self.assertIsNone(repair("1.1", {"introduced": "0"}, {"last_affected": "1.0"}))

    def test_a_system(self):
        start = {"introduced": "0"}
        lists = {
            "Debian": [hole("OLD", "Debian:14", "linux", start, {"fixed": "7.3.4-1"}), hole("KERNEL", "Debian:14", "linux", start, {"fixed": "7.3.9-1"}),
                       hole("SSL", "Debian:13", "openssl", start, {"fixed": "3.5.2-1"}), hole("GONE", "Debian:13", "gone", start, {"fixed": "2"})],
            "Maven": [hole("JAVA", "Maven", "a:b", start, {"fixed": "1.1"})],
            "Go": [], "PyPI": [], "RubyGems": []}
        with tempfile.TemporaryDirectory() as folder:
            system, known = pathlib.Path(folder, "system"), pathlib.Path(folder, "known")
            for part in ("var/lib/dpkg/info", "opt/tool", "usr/share/java"):
                (system / part).mkdir(parents=True)
            known.mkdir()
            (system / "var/lib/dpkg/status").write_text(STATUS)
            (system / "var/lib/dpkg/info/libdebian-java.list").write_text("/usr/share/java/debian.jar\n")
            for jar in "opt/tool/own.jar", "usr/share/java/debian.jar":     # Debian repairs the second one itself
                with zipfile.ZipFile(system / jar, "w") as file:
                    file.writestr("META-INF/maven/a/b/pom.properties", "groupId=a\nartifactId=b\nversion=1.0\n")
            for kind, entries in lists.items():
                with zipfile.ZipFile(known / f"{kind}.zip", "w") as file:
                    for entry in entries:
                        file.writestr(entry["id"] + ".json", json.dumps(entry))
            with mock.patch("sys.argv", ["known-holes.py", str(system), str(known)]), contextlib.redirect_stdout(io.StringIO()) as out:
                PROGRAM["main"]()
        said = out.getvalue()
        for line in ("linux 7.3.4-1~bpo13+1\n    1 closed by 7.3.9-1: KERNEL", "openssl 3.5.1-1\n    1 closed by 3.5.2-1: SSL",
                     "a:b 1.0 in own.jar\n    1 closed by 1.1: JAVA"):
            self.assertIn(line, said)
        self.assertNotIn("GONE", said)


if __name__ == "__main__":
    unittest.main()
