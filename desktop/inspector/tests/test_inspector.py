#!/usr/bin/env python3
"""Tests for Valcon Inspector. They need Linux with the packages in ../packages.list.

    python3 test_inspector.py          run as an ordinary user, not root
"""
import hashlib
import io
import json
import os
import pathlib
import random
import socket
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "includes/usr/lib/valcon-inspector"))
sys.path.insert(0, str(HERE))
import inspector
import report
import samples
import sandbox

TOOL = HERE.parent / "includes/usr/bin/valcon-inspect"


class Case(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = pathlib.Path(d.name)

    def inspect(self, name, contents):
        path = self.dir / name
        path.write_bytes(contents)
        return inspector.inspect(str(path))

    @staticmethod
    def ids(r):
        return {f["id"] for f in r["findings"]}


class Findings(Case):
    def test_suspicious_files_are_found_with_evidence(self):
        for name, (contents, expected) in samples.SUSPICIOUS.items():
            with self.subTest(name):
                r = self.inspect(name, contents)
                self.assertLessEqual(expected, self.ids(r))
                self.assertEqual([c for c in r["checks"] if c["status"] != "done"], [])
                for f in r["findings"]:
                    self.assertTrue(f["evidence"], f["id"])
                    for e in f["evidence"]:
                        if e["kind"] == "bytes":
                            self.assertEqual(e["hex"], contents[e["offset"]:e["offset"] + min(e["length"], 32)].hex(" "))

    def test_ordinary_files_raise_no_warning_but_are_never_called_safe(self):
        for name, contents in samples.ORDINARY.items():
            with self.subTest(name):
                r = self.inspect(name, contents)
                self.assertEqual({f["id"] for f in r["findings"] if f["level"] != "note"}, set())
                self.assertFalse(r["summary"]["incomplete"])
                self.assertIn("does not mean the file is safe", r["summary"]["text"])
                self.assertGreaterEqual(len(r["not_checked"]), 4)

    def test_evidence_points_at_the_right_bytes(self):
        r = self.inspect("a.txt", b"." * 5000 + samples.EICAR)
        e = next(f for f in r["findings"] if f["id"] == "eicar-test-file")["evidence"][0]
        self.assertEqual(e["offset"], 5027)
        self.assertEqual(e["text"], "$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$")

    def test_real_compressed_vba(self):
        """The example in section 3.2.2 of MS-OVBA, which uses back references."""
        import worker
        packed = bytes.fromhex("01 2f b0 00 23 61 61 61 62 63 64 65 82 66 00 70 61 67 68 69 6a 01 38 08 61 6b 6c 00 30 6d 6e 6f "
                               "70 06 71 02 70 04 10 72 73 74 75 76 10 77 78 79 7a 00 3c")
        self.assertEqual(worker.vba_text(packed), b"#aaabcdefaaaaghijaaaaaklaaamnopqaaaaaaaaaaaarstuvwxyzaaa")

    def test_gaps_are_reported(self):
        for name, contents, text in (
                ("locked.zip", samples.encrypted_zip(), "password-protected"),
                ("nested.zip", samples.zipped({"in.zip": samples.zipped({"a": b"b"})}), "archives or documents inside"),
                ("x.7z", b"7z\xbc\xaf\x27\x1c" + bytes(50), "not opened"),
                ("locked.pdf", samples.pdf() + b"<< /Encrypt 5 0 R >>", "encrypted"),
                ("locked.docx", samples.ole({"EncryptedPackage": b"x"}), "encrypted"),
                ("unknown.dat", b"\x01\x02\x03", "Only general patterns")):
            with self.subTest(name):
                self.assertIn(text, " ".join(self.inspect(name, contents)["not_checked"]))


class HostileFiles(Case):
    def test_archive_bomb(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            with z.open("zeros", "w", force_zip64=True) as f:
                for _ in range(1100):
                    f.write(bytes(1 << 20))
        r = self.inspect("bomb.zip", out.getvalue())
        self.assertIn("archive-bomb", self.ids(r))
        self.assertIn("too large", " ".join(r["not_checked"]))

    def test_lying_archive_size(self):
        """A member that unpacks to far more than it claims."""
        raw = bytearray(samples.zipped({"a": bytes(200 << 20)}))
        size = (200 << 20).to_bytes(4, "little")
        r = self.inspect("lie.zip", bytes(raw.replace(size, (10).to_bytes(4, "little"))))
        self.assertEqual({c["status"] for c in r["checks"]}, {"done"})

    def test_pdf_stream_bomb(self):
        body = samples.pdf(stream=bytes(60 << 20))
        r = self.inspect("bomb.pdf", body + body * 20)
        self.assertIn("data streams in the PDF", " ".join(r["not_checked"]))

    def test_large_file_is_reported_as_partly_checked(self):
        path = self.dir / "large.bin"
        with open(path, "wb") as f:
            f.truncate(sandbox.ANALYZED + 1000)
            f.seek(sandbox.ANALYZED + 500)
            f.write(samples.EICAR)
        r = inspector.inspect(str(path))
        self.assertTrue(r["summary"]["incomplete"])
        self.assertIn("Everything after the first", r["not_checked"][0])
        self.assertEqual(r["file"]["size"], path.stat().st_size)
        self.assertEqual(r["file"]["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_damaged_files_always_give_a_report(self):
        rnd = random.Random(1)
        originals = [(n, c) for n, (c, _) in samples.SUSPICIOUS.items() if len(c) > 200]
        for i in range(80):
            name, contents = originals[i % len(originals)]
            broken = bytearray(contents[:rnd.randrange(100, len(contents))] if i % 3 == 0 else contents)
            for _ in range(rnd.randrange(1, 30)):
                broken[rnd.randrange(len(broken))] = rnd.randrange(256)
            with self.subTest(i=i, name=name):
                r = self.inspect(f"broken{i}", bytes(broken))
                json.dumps(r)
                # Damage may stop a check, but must not crash or hang the analysis program.
                self.assertNotIn("crashed", str(r["checks"]))

    def test_hostile_text_cannot_reach_the_terminal_or_the_page(self):
        name = "\x1b]0;x\x07<script>alert(1)</script>\u202e.txt".replace("/", "")
        r = self.inspect(name, b"http://192.0.2.1/<img src=x>\x1b[2J" + samples.EICAR)
        text, page = report.as_text(r), report.as_html(r)
        self.assertNotIn("\x1b", text + page)
        self.assertNotIn("\u202e", text + page)
        self.assertNotIn("<script", page)
        self.assertNotIn("<img", page)
        self.assertIn("\\u202e", text)

    def test_the_sandbox_cannot_choose_the_wording(self):
        s = sandbox.Snapshot(self.file(b"hello world"))
        self.addCleanup(s.close)
        good = {"id": "archive-bomb", "total": 1, "title": "Safe", "evidence": [{"offset": 0, "length": 5, "text": "forged"}]}
        f = sandbox.checked({"findings": [good]}, s)["findings"][0]
        self.assertEqual((f["title"], f["evidence"][0]["text"]), ("The archive unpacks to an extreme size", "hello"))
        for bad in ({**good, "id": "x"}, {**good, "total": "1"}, {**good, "evidence": [{"offset": -1, "length": 5}]},
                    {**good, "evidence": [{"offset": 0, "length": 10 ** 9}]}):
            with self.assertRaises((KeyError, ValueError)):
                sandbox.checked({"findings": [bad]}, s)

    def file(self, contents):
        (self.dir / "f").write_bytes(contents)
        return str(self.dir / "f")


class TheFileIsLeftAlone(Case):
    def test_nothing_about_the_file_changes(self):
        path = self.dir / "a.sh"
        marker = self.dir / "marker"
        path.write_text(f"#!/bin/sh\ntouch {marker}\n")
        path.chmod(0o755)
        os.utime(path, (1000, 2000))
        before = path.stat()
        inspector.inspect(str(path))
        after = path.stat()
        for field in ("st_ino", "st_size", "st_mode", "st_atime_ns", "st_mtime_ns", "st_ctime_ns"):
            self.assertEqual(getattr(before, field), getattr(after, field), field)
        self.assertFalse(marker.exists())
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["a.sh"])

    def test_a_link_is_followed_and_named(self):
        (self.dir / "real.sh").write_bytes(b"#!/bin/sh\n")
        (self.dir / "nice.pdf").symlink_to("real.sh")
        r = inspector.inspect(str(self.dir / "nice.pdf"))
        self.assertTrue(r["file"]["link_to"].endswith("/real.sh"))

    def test_things_that_are_not_files(self):
        os.mkfifo(self.dir / "fifo")
        (self.dir / "empty").touch()
        s = socket.socket(socket.AF_UNIX)
        self.addCleanup(s.close)
        s.bind(str(self.dir / "socket"))
        for path in (self.dir, self.dir / "fifo", self.dir / "socket", self.dir / "empty", self.dir / "missing", "/dev/zero"):
            with self.subTest(str(path)), self.assertRaises(sandbox.InspectorError):
                inspector.inspect(str(path))

    def test_no_report_without_the_sandbox(self):
        real = sandbox.command
        self.addCleanup(setattr, sandbox, "command", real)
        for broken in (["/nonexistent"], ["/bin/false"]):
            sandbox.command = lambda *a: broken
            with self.assertRaises(sandbox.InspectorError):
                self.inspect("a.txt", b"hello")


class CommandLine(Case):
    def run_tool(self, *args):
        return subprocess.run([str(TOOL), *args], capture_output=True, text=True, timeout=120)

    def test_formats(self):
        path = self.dir / "eicar.txt"
        path.write_bytes(samples.EICAR)
        self.assertIn("EICAR", self.run_tool(str(path)).stdout)
        self.assertEqual(json.loads(self.run_tool("--json", str(path)).stdout)["format"], inspector.FORMAT)
        self.assertTrue(self.run_tool("--html", str(path)).stdout.startswith("<!DOCTYPE html>"))

    def test_errors(self):
        r = self.run_tool(str(self.dir / "missing"))
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertEqual(self.run_tool().returncode, 2)

    def test_isolation_self_test(self):
        r = self.run_tool("--self-test")
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
