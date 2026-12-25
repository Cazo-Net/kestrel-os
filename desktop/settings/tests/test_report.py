#!/usr/bin/env python3
"""What the problem report tells, and what it must not tell. Needs PySide6, and no screen."""
import importlib.machinery
import importlib.util
import os
import pathlib
import re
import stat
import sys
import tempfile
import unittest
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path.insert(0, str(PROGRAM))
sys.path.insert(1, "/usr/lib/valcon")   # the shared look
sys.path.append(str(HERE.parents[2] / "installer/includes/usr/share/valcon"))   # the check of the hardware
sys.dont_write_bytecode = True
import report  # noqa: E402

loader = importlib.machinery.SourceFileLoader("trouble", str(PROGRAM / "trouble"))
trouble = importlib.util.module_from_spec(importlib.util.spec_from_loader("trouble", loader))
loader.exec_module(trouble)


class Reader(unittest.TestCase):
    def test_crashes(self):
        lines = ["gimp[4211]: segfault at 0 ip 00007f1 sp 00007ff error 4 in libgegl.so[1000,7f1+5000] likely on CPU 2",
                 "traps: Xwayland[77] trap invalid opcode ip:7f sp:7f error:0 in x[1+2]",
                 "app-firefox\\x2desr@1f.service: Main process exited, code=dumped, status=6/ABRT",
                 "nice.service: Main process exited, code=exited, status=1/FAILURE", "nice.service: Failed with result 'exit-code'.",
                 "Out of memory: Killed process 812 (java) total-vm:1kB", "app-konsole@2.service: Main process exited, code=killed, status=15/TERM"]
        found = trouble.crashes((i, line, {}) for i, line in enumerate(lines))
        self.assertEqual([(c["who"], c["text"]) for c in reversed(found)], [
            ("gimp", "crashed in libgegl.so"), ("Xwayland", "crashed (invalid opcode)"), ("app-firefox\\x2desr@1f.service", "crashed (ABRT)"),
            ("nice.service", "failed (exit-code)"), ("java", "was ended because the memory was full")])

    def test_only_known_programs_are_quoted(self):
        kernel, bars = {"_TRANSPORT": "kernel"}, {"_COMM": "plasmashell"}
        quoted, others = trouble.errors([
            (1, "nvme0: I/O error 12", kernel), (2, "nvme0: I/O error 99", kernel), (3, 'audit: type=1400 name="/home/ana/client.pdf"', kernel),
            (4, "file:///usr/share/x.qml:5: TypeError", bars), (5, "Mail from the boss", bars),
            (6, "scan of secret.example failed", {"_COMM": "nuclei", "SYSLOG_IDENTIFIER": "kernel"})])
        self.assertEqual([(q["text"], q["times"]) for q in quoted], [("file:///usr/share/x.qml:5: TypeError", 1), ("nvme0: I/O error 99", 2)])
        self.assertEqual(others, {"AppArmor": 1, "nuclei": 1, })


class Report(unittest.TestCase):
    def test_private_things_go(self):
        clean = report.cleaner({"ana", "acme", "acme-bank", "falcon7", "Hotel Wi-Fi (5 GHz)"})
        for text, left in (
                ("ana@mail.example.com wrote", "[mail address] wrote"), ("at https://shop.acme.example/login?x=1 now", "at [web address] now"),
                ("wlan0: auth with aa:bb:cc:dd:ee:ff failed", "wlan0: auth with [hardware address] failed"),
                ("from 192.168.4.20:443 and fe80::1ff:fe23:4567:890a or 2001:db8:1:2:3:4:5:6", "from [address]:443 and [address] or [address]"),
                ("cannot open /home/ana/acme/new plan.pdf", "cannot open /home/[removed]"), ("UUID 0f3c1a2b-1111-2222-3333-444455556666", "UUID [id]"),
                ("usb 1-2: SerialNumber: 4C530001", "usb 1-2: SerialNumber: [removed]"), ("ACME-bank and Acme on falcon7", "[name] and [name] on [name]"),
                ("joined Hotel Wi-Fi (5 GHz)", "joined [name]"), ("a\x1b[31mb\u202ec", "a[31mbc")):
            self.assertEqual(clean(text), left, text)

    def test_facts_stay(self):
        clean = report.cleaner({"ana"})
        for text in ("Linux 7.3.4+deb13-amd64", "Analog sound at 0000:00:1f.3", "kwin 4:6.3.6-1+deb13u1", "NVIDIA 580.95.05", "KWin::Window at 12:30:59",
                     "serial console on ttyS0", "banana 24.04.1"):
            self.assertEqual(clean(text), text)

    def test_names_of_this_computer(self):
        with tempfile.TemporaryDirectory() as folder:
            (pathlib.Path(folder) / "globex").mkdir()
            person = mock.Mock(pw_uid=1000, pw_name="robin", pw_gecos="Robin Moon,,,")
            with mock.patch.object(report, "CLIENTS", pathlib.Path(folder)), mock.patch.object(report.pwd, "getpwall", return_value=[person]), \
                    mock.patch.object(report, "has", return_value=True), mock.patch.object(report, "run", return_value="Cafe\\: guests\nlo"):
                self.assertLessEqual({"globex", "robin", "Robin", "Moon", "Cafe: guests"}, report.private_words())

    def test_whole_file(self):
        found = '{"crashes": [{"time": 5, "who": "gimp", "text": "crashed for robin", "times": 3}], "errors": [], "others": {"nuclei": 4}}'
        parts = "", [("Other devices", "unsure", "No driver is in use for: robin's phone.")]
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(report, "private_words", return_value={"robin"}), \
                mock.patch.object(report, "works", return_value=parts), \
                mock.patch.object(report, "may_read", return_value=True), mock.patch.object(report, "as_root", return_value=found), \
                mock.patch.object(report.QStandardPaths, "writableLocation", return_value=folder):
            path = report.write()
            text = path.read_text()
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertIn("gimp: crashed for [name] (3 times)", text)
        self.assertIn("nuclei: 4", text)
        self.assertIn("Can't tell: Other devices. No driver is in use for: [name]'s phone.", text)
        self.assertRegex(text, r"Processor: \S+")
        self.assertIsNone(re.search(r"robin", text))

    def test_without_rights(self):
        with mock.patch.object(report, "may_read", return_value=False):
            self.assertIn("only an administrator may read them", report.text())


if __name__ == "__main__":
    unittest.main()
