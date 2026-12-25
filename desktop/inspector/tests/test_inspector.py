#!/usr/bin/env python3
"""Tests for Valcon Inspector. They need Linux with the packages in ../packages.list.

    python3 test_inspector.py          run as an ordinary user, not root
"""
import datetime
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
import unittest.mock
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "includes/usr/lib/valcon-inspector"))
sys.path.insert(0, str(HERE))
import inspector
import malware
import report
import samples
import sandbox

TOOL = HERE.parent / "includes/usr/bin/valcon-inspect"


class Case(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = pathlib.Path(d.name) / "files"
        self.dir.mkdir()
        # Never the database of the person who runs the tests.
        self.data = pathlib.Path(d.name) / "data"
        environment = unittest.mock.patch.dict(os.environ, XDG_DATA_HOME=str(self.data))
        environment.start()
        self.addCleanup(environment.stop)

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

    def test_evidence_after_the_end_does_not_hide_the_rest(self):
        """A large signed program has its signature after the analyzed part, and a hostile file can point anywhere."""
        program = bytearray(samples.SUSPICIOUS["writable.exe"][0])
        header = int.from_bytes(program[60:64], "little")
        table = header + 24 + (112 if program[header + 24:header + 26] == b"\x0b\x02" else 96) + 4 * 8
        program[table:table + 8] = (200 << 20).to_bytes(4, "little") + (5000).to_bytes(4, "little")
        r = self.inspect("setup.exe", bytes(program))
        self.assertEqual([c for c in r["checks"] if c["status"] != "done"], [])
        self.assertLessEqual({"pe-writable-code", "pe-signature-present"}, self.ids(r))
        archive = bytearray(samples.zipped({"tool.exe": b"MZ"}))
        place = archive.find(b"PK\1\2") + 42
        archive[place:place + 4] = (0x7ffffff0).to_bytes(4, "little")
        r = self.inspect("far.zip", bytes(archive))
        self.assertEqual([c for c in r["checks"] if c["status"] != "done"], [])
        self.assertIn("archive-program", self.ids(r))

    def test_a_damaged_member_does_not_hide_the_next(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr("a.bin", b"abc" * 2000, compress_type=zipfile.ZIP_LZMA)
            z.writestr("invoice.pdf.exe", b"MZ")
        archive = bytearray(out.getvalue())
        archive[47:75] = b"\xff" * 28     # after the header, the name and the settings of LZMA
        r = self.inspect("damaged.zip", bytes(archive))
        self.assertIn("archive-disguised", self.ids(r))
        self.assertIn("too many or damaged", " ".join(r["not_checked"]))

    def test_a_date_that_no_calendar_has(self):
        path = self.dir / "a.txt"
        path.write_bytes(b"hello")
        for seconds in (999_999_999_999, -99_999_999_999):
            self.assertEqual(inspector.date_text(seconds), "unknown")
            os.utime(path, (1, seconds))    # ext4 keeps the nearest date that it can, other file systems this one
            r = inspector.inspect(str(path))
            self.assertEqual(r["file"]["modified"], inspector.date_text(path.stat().st_mtime))
            report.as_html(r)

    def test_a_copy_that_is_stopped_leaves_nothing_open(self):
        def stop(*_):
            raise sandbox.InspectorError("Stopped.")
        path = self.file(b"hello")
        before = len(os.listdir("/proc/self/fd"))
        with self.assertRaises(sandbox.InspectorError):
            sandbox.Snapshot(path, stop)
        self.assertEqual(len(os.listdir("/proc/self/fd")), before)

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


class KnownMalware(Case):
    """Uses a tiny database made here. Real ones are signed and are not in the repository."""

    STATE = {"date": "2026-12-20T08:00:00+00:00", "age_days": 2, "old": False, "version": 1, "signatures": 3}

    def setUp(self):
        super().setUp()
        folder = pathlib.Path(malware.folder())
        folder.mkdir(parents=True)
        (folder / "test.hdb").write_text(f"{hashlib.md5(samples.EICAR).hexdigest()}:{len(samples.EICAR)}:Win.Test.EICAR_HDB-1\n")
        (folder / "test.ndb").write_text(f"Win.Test.Marker-1:0:*:{b'VALCON-MARKER'.hex()}\nPUA.Test.Marker-2:0:*:{b'VALCON-UNWANTED'.hex()}\n")
        self.folder = folder

    def scan(self, name, contents, **state):
        with unittest.mock.patch.object(malware, "status", return_value={**self.STATE, **state}):
            return self.inspect(name, contents)

    def names(self, r, finding):
        return [e["text"] for f in r["findings"] if f["id"] == finding for e in f["evidence"] if e["kind"] == "signature"]

    def test_known_malware_is_named_also_inside_archives(self):
        deep = samples.zipped({"b.zip": samples.zipped({"a.txt": b"xx VALCON-MARKER xx"})})
        for name, contents in (("a.txt", b"xx VALCON-MARKER xx"), ("deep.zip", deep),
                               ("a.tar.gz", samples.tarred({"a.txt": b"xx VALCON-MARKER xx"}, mode="w:gz"))):
            with self.subTest(name):
                r = self.scan(name, contents)
                self.assertEqual(self.names(r, "known-malware"), ["Win.Test.Marker-1.UNOFFICIAL"])
                self.assertEqual((r["summary"]["level"], r["findings"][0]["id"]), ("high", "known-malware"))
                self.assertIn("Win.Test.Marker-1", report.as_text(r))
                self.assertIn("Win.Test.Marker-1", report.as_html(r))

    def test_packed_databases_load(self):
        # Real databases are packed like this one, which is the unsigned kind.
        rule = f"Win.Test.Packed-1:0:*:{b'VALCON-PACKED'.hex()}\n".encode()
        start, end = "ClamAV-VDB:22 Dec 2026 08-00 +0000:1:1:90:", ":x:test:1798000000"
        info = f"{start}X{end}\npacked.ndb:{len(rule)}:{hashlib.sha256(rule).hexdigest()}\n".encode()
        body = samples.tarred({"COPYING": b"x", "packed.info": info, "packed.ndb": rule}, mode="w:gz")
        (self.folder / "packed.cud").write_bytes(f"{start}{hashlib.md5(body).hexdigest()}{end}".encode().ljust(512) + body)
        r = self.scan("a.txt", b"xx VALCON-PACKED xx")
        self.assertEqual(self.names(r, "known-malware"), ["Win.Test.Packed-1.UNOFFICIAL"])

    def test_eicar_is_called_a_test(self):
        r = self.scan("eicar.txt", samples.EICAR)
        self.assertEqual(self.names(r, "eicar-test-file"), ["Win.Test.EICAR_HDB-1.UNOFFICIAL"])
        self.assertNotIn("known-malware", self.ids(r))

    def test_unwanted_programs_are_not_called_malware(self):
        r = self.scan("a.txt", b"VALCON-UNWANTED")
        self.assertEqual(r["summary"]["level"], "medium")
        self.assertIn("suspected-malware", self.ids(r))

    def test_no_match_is_never_called_safe(self):
        r = self.scan("a.txt", b"hello")
        self.assertEqual(r["findings"], [])
        self.assertIn("does not mean the file is safe", r["summary"]["text"])
        self.assertIn("Malware that is not in the database, which is from 20 December 2026, 2 days old.", r["not_checked"])
        self.assertIn("20 December 2026", str(r["facts"]))
        self.assertIn({"id": "malware", "title": "Known malware", "status": "done", "detail": ""}, r["checks"])
        self.assertIn("Update it", " ".join(self.scan("a.txt", b"hello", age_days=30, old=True)["not_checked"]))

    def test_encrypted_parts_are_a_gap(self):
        r = self.scan("locked.zip", samples.encrypted_zip())
        self.assertIn("Known malware inside password-protected parts.", r["not_checked"])

    def test_a_failed_scan_makes_the_report_incomplete(self):
        (self.folder / "daily.cvd").write_bytes(b"ClamAV-VDB:damaged" + bytes(600))
        r = self.scan("a.txt", b"hello")
        self.assertTrue(r["summary"]["incomplete"])
        self.assertIn("Known malware, at least in part.", " ".join(r["not_checked"]))

    def test_too_little_memory(self):
        with unittest.mock.patch.object(malware, "MEMORY_PER_SIGNATURE", 1 << 50):
            r = self.scan("a.txt", b"hello")
        self.assertTrue(r["summary"]["incomplete"])
        self.assertIn("not have enough free memory", " ".join(r["not_checked"]))

    def test_hostile_output(self):
        r = malware.result("/file: \x1b[2J FOUND\n/file: A B FOUND\n/file: Good-1 FOUND\nother: X FOUND\n/file: OK\n", self.STATE)
        self.assertEqual([[e["text"] for e in f["evidence"]] for f in r["findings"]], [["Good-1"]])

    def test_without_a_database(self):
        self.assertIsNone(malware.status())
        r = self.inspect("a.txt", b"hello")
        self.assertIsNone(r["malware_database"])
        self.assertIn("has not been downloaded", " ".join(r["not_checked"]))

    def test_age(self):
        for name, stamp in (("main.cvd", 1_700_000_000), ("daily.cld", 1_797_900_000)):
            head = f"ClamAV-VDB:01 Jan 2026 00-00 +0000:27:1000:90:{'0' * 32}:sig:builder:{stamp}"
            (self.folder / name).write_bytes(head.encode().ljust(512) + b"data")
        now = datetime.datetime.fromtimestamp(1_797_900_000, datetime.timezone.utc)
        state = malware.status(now + datetime.timedelta(days=3, hours=1))
        self.assertEqual((state["age_days"], state["old"], state["signatures"]), (3, False, 2000))
        self.assertTrue(malware.status(now + datetime.timedelta(days=8))["old"])

    def test_a_damaged_date_is_not_a_database(self):
        for name in ("main.cvd", "daily.cvd"):
            head = f"ClamAV-VDB:01 Jan 2026 00-00 +0000:27:1000:90:{'0' * 32}:sig:builder:{10 ** 20}"
            (self.folder / name).write_bytes(head.encode().ljust(512))
        self.assertIsNone(self.inspect("a.txt", b"hello")["malware_database"])

    def test_a_scan_that_cannot_start_leaves_the_other_checks(self):
        self.folder.chmod(0o500)    # it can't make its lock
        self.addCleanup(self.folder.chmod, 0o700)
        r = self.scan("a.txt", samples.EICAR)
        self.assertIn("eicar-test-file", self.ids(r))
        self.assertIn("could not start", " ".join(r["not_checked"]))

    def test_an_update_without_a_place_says_why(self):
        self.data.chmod(0o500)
        self.addCleanup(self.data.chmod, 0o700)
        with unittest.mock.patch.object(malware, "folder", lambda: str(self.data / "new/database")), \
                self.assertRaisesRegex(sandbox.InspectorError, "could not be updated: Permission denied"):
            malware.update()

    def test_nothing_is_downloaded_during_an_inspection(self):
        with unittest.mock.patch.object(malware, "update_command", side_effect=AssertionError):
            self.scan("a.txt", b"hello")
            self.inspect("b.txt", b"hello")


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
            sandbox.command = lambda *a, broken=broken: broken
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
