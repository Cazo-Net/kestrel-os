#!/usr/bin/env python3
"""known-holes.py on a small made-up system with made-up holes. Needs python3-apt, no network."""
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

Package: sqlmap
Status: install ok installed
Maintainer: CAZO NET <https://github.com/Cazo-Net/valcon-os>
Version: 1.10.12-2

Package: gitleaks
Status: install ok installed
Maintainer: Debian Go Packaging Team <team+pkg-go@tracker.debian.org>
Version: 8.16.0-1+b12

Package: valcon-tools
Status: install ok installed
Version: 0.2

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
                       hole("SSL", "Debian:13", "openssl", start, {"fixed": "3.5.2-1"}), hole("GONE", "Debian:13", "gone", start, {"fixed": "2"}),
                       # Debian's list is about Debian's package: it says nothing about a tool that Valcon built under the same name.
                       hole("THEIRS", "Debian:13", "sqlmap", start, {"fixed": "1.10.13-1"}), hole("LEAK", "Debian:13", "gitleaks", start, {"fixed": "8.17.0-1"})],
            "Maven": [hole("JAVA", "Maven", "a:b", start, {"fixed": "1.1"}), hole("TOOL", "Maven", "c:d", start, {"fixed": "2.1"})],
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
            # A tool that Valcon built has its makers' name, and Debian's package of another tool looks the same by its name.
            for package, jar in ("sqlmap", "ours.jar"), ("gitleaks:amd64", "theirs.jar"), ("valcon-tools", "helper.jar"):
                (system / f"var/lib/dpkg/info/{package}.list").write_text(f"/usr/share/java/{jar}\n")
                with zipfile.ZipFile(system / "usr/share/java" / jar, "w") as file:
                    file.writestr("META-INF/maven/c/d/pom.properties", "groupId=c\nartifactId=d\nversion=2.0\n")
            for kind, entries in lists.items():
                with zipfile.ZipFile(known / f"{kind}.zip", "w") as file:
                    for entry in entries:
                        file.writestr(entry["id"] + ".json", json.dumps(entry))
            with mock.patch("sys.argv", ["known-holes.py", str(system), str(known)]), contextlib.redirect_stdout(io.StringIO()) as out:
                PROGRAM["main"]()
        said = out.getvalue()
        for line in ("linux 7.3.4-1~bpo13+1\n    1 closed by 7.3.9-1: KERNEL", "openssl 3.5.1-1\n    1 closed by 3.5.2-1: SSL",
                     "a:b 1.0 in own.jar\n    1 closed by 1.1: JAVA", "gitleaks 8.16.0-1+b12\n    1 closed by 8.17.0-1: LEAK",
                     "c:d 2.0 in helper.jar, ours.jar\n    1 closed by 2.1: TOOL"):
            self.assertIn(line, said)
        self.assertNotIn("GONE", said)
        self.assertNotIn("THEIRS", said)
        self.assertNotIn("theirs.jar", said)


if __name__ == "__main__":
    unittest.main()
