#!/usr/bin/env python3
"""Checks of Valcon Recon that need no scanner and no network. Needs PySide6 and bubblewrap; needs no screen.

The CAZO EASM check runs only where the valcon command is installed, against a fake server on this machine.
"""
import ipaddress
import json
import locale
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = pathlib.Path(__file__).resolve().parent
DESKTOP = HERE.parents[1]
for part in ("ai", "recon", "apps"):
    tree = DESKTOP / part / f"includes/usr/lib/valcon-{part}"
    sys.path.insert(0, str(tree) if tree.is_dir() else f"/usr/lib/valcon-{part}")
sys.path.append(str(DESKTOP / "desktops/kde/includes/usr/lib/valcon"))      # what all of Valcon's windows are made of
sys.path.insert(0, str(DESKTOP.parent / "cli/tests"))

from PySide6.QtGui import QColor, QFont, QImage, QTextDocument  # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QLabel, QLineEdit, QPlainTextEdit, QPushButton  # noqa: E402

from valcon_ai.engagement import Engagement  # noqa: E402
from valcon_ai.scope import ScopeError  # noqa: E402
from valcon_recon import drafts, explain, findings, recon as core, report, settings, space as spaces, window  # noqa: E402

app = QApplication.instance() or QApplication([])
locale.setlocale(locale.LC_TIME, "C")      # as the window does it
NAMES, DNS = core.FIRST
PORTS, WEB, SERVICES, CHECKS = core.SECOND


class Base(unittest.TestCase):
    targets, exclude = ["example.com", "*.example.com", "198.51.100.0/29"], ["payroll.example.com", "198.51.100.4"]

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = pathlib.Path(self.dir.name)
        p = mock.patch.object(settings, "PATH", self.home / "settings.json")
        p.start()
        self.addCleanup(p.stop)
        self.space = self.make("acme")

    def make(self, name, **dates):
        Engagement.create(self.home / name, f"{name.title()} Ltd", "Letter of 1 December", self.targets, self.exclude, **dates)
        s = spaces.Space(self.home / name)
        self.addCleanup(s.close)
        return s

    def scan(self, addresses=None):
        """A recon whose names have been looked up."""
        r = core.Recon(self.space)
        r.begin()
        for host, found in (addresses or {"www.example.com": ["93.184.216.34"]}).items():
            r.feed(NAMES, json.dumps({"host": host, "sources": ["crtsh"]}))
            r.feed(DNS, json.dumps({"host": host, "a": found}))
        r.finish(DNS, "done")
        return r

    def with_issue(self):
        r = self.scan()
        r.approve({"www.example.com"}, "quick", "100")
        r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": 443}))
        r.feed(SERVICES, json.dumps({"host": "www.example.com", "port": 443, "protocol": "https", "tls": True}))
        found = {"template-id": "env-file", "host": "www.example.com", "port": "443", "matched-at": "https://www.example.com:443/.env",
                 "info": {"name": "Exposed <b>.env</b> file", "severity": "high", "description": "Secrets & keys."}}
        number = self.space.next_run()
        self.space.run(number, ["echo", json.dumps(found)], ["https://www.example.com:443"], 20)
        r.numbers["checks"] = number
        r.feed(CHECKS, json.dumps(found))
        for s in core.STAGES:
            r.finish(s, "done")
        return r


class Scope(Base):
    def test_excluded_addresses_are_cut_out_of_a_network(self):
        r = core.Recon(self.space)
        r.begin()
        nets = [ipaddress.ip_network(h) for h in r.hosts if h[0].isdigit()]
        covered = {str(a) for n in nets for a in n}
        self.assertEqual(covered, {f"198.51.100.{i}" for i in range(8) if i != 4})

    def test_names_outside_the_scope_are_kept_apart(self):
        r = self.scan({"www.example.com": ["93.184.216.34"]})
        for host in ("example.com.evil.test", "payroll.example.com", "partner.test"):
            r.feed(NAMES, json.dumps({"host": host}))
            self.assertIn(host, r.left_out)
            self.assertNotIn(host, r.hosts)

    def test_a_name_is_not_tested_where_it_points_somewhere_unapproved(self):
        r = self.scan({"a.example.com": ["198.51.100.4"], "b.example.com": ["192.168.1.1"], "c.example.com": ["127.0.0.1"],
                       "d.example.com": ["93.184.216.34", "10.0.0.1"], "e.example.com": ["169.254.169.254"], "ok.example.com": ["93.184.216.34"]})
        states = {n[0]: h["state"] for n, h in r.hosts.items() if n.count(".") == 2}
        self.assertEqual(states, {"a": "excluded", "b": "private", "c": "private", "d": "private", "e": "private", "o": "live"})
        r.approve(set(r.hosts), "quick", "100")     # even if all of them are asked for
        _, targets = r.command(PORTS)
        self.assertEqual([t for t in targets if "example" in t], ["ok.example.com"])

    def test_names_are_judged_again_after_the_approval(self):
        r = self.scan({n + ".example.com": ["93.184.216.34"] for n in ("same", "moved", "gone", "unasked")})
        r.approve({"same.example.com", "moved.example.com", "gone.example.com"}, "quick", "100")
        _, targets = r.command(core.AGAIN)
        self.assertEqual(sorted(targets), ["gone.example.com", "moved.example.com", "same.example.com"])
        for host, found in (("same", "93.184.216.35"), ("moved", "198.51.100.4"), ("unasked", "93.184.216.34")):
            r.feed(core.AGAIN, json.dumps({"host": host + ".example.com", "a": [found]}))
        r.finish(core.AGAIN, "done")
        _, targets = r.command(PORTS)
        self.assertEqual([t for t in targets if "example" in t], ["same.example.com"])
        self.assertEqual(r.hosts["same.example.com"]["addresses"], ["93.184.216.35"])
        self.assertEqual((r.hosts["moved.example.com"]["state"], r.hosts["gone.example.com"]["state"]), ("excluded", "gone"))

    def test_scanners_are_held_to_the_checked_addresses(self):
        r = self.scan({"www.example.com": ["93.184.216.34", "2606:2800::1"], "unasked.example.com": ["93.184.216.35"]})
        r.approve({"www.example.com"}, "quick", "100")
        _, targets = r.command(PORTS)
        self.space.run(1, ["cat", "/etc/hosts"], targets, 20)
        self.assertEqual(self.space.output(1).splitlines(), ["127.0.0.1 localhost", "::1 localhost", "93.184.216.34 www.example.com", "2606:2800::1 www.example.com"])
        r.command(core.AGAIN)       # the next approval asks DNS, not this list
        self.assertEqual(self.space.pins, {})

    def test_results_for_other_hosts_are_ignored(self):
        r = self.scan()
        r.approve(set(r.hosts), "quick", "100")
        for host in ("evil.test", "payroll.example.com", "198.51.100.4"):
            self.assertEqual(r.feed(PORTS, json.dumps({"host": host, "ip": host, "port": 80})), [])
        self.assertEqual(r.counts()["ports"], 0)

    def test_odd_output_does_no_harm(self):
        r = self.scan()
        for stage in core.STAGES:
            for text in ("", "not json", "[]", "null", "{}", '{"host": 5}', '{"host": "www.example.com", "port": "x"}', '{"info": []}'):
                r.feed(stage, text)
        self.assertEqual(r.issues, [])

    def test_nothing_runs_outside_the_approved_dates(self):
        import datetime
        self.space = self.make("late", end=datetime.date(2020, 1, 1))
        with self.assertRaises(ScopeError):
            core.Recon(self.space).begin()

    def test_a_scope_that_shrinks_stops_the_scan(self):
        r = self.scan()
        r.approve({"www.example.com"}, "quick", "100")
        path = self.space.folder / "scope.toml"
        path.write_text(path.read_text().replace('"*.example.com", ', ""))
        self.space.reload_scope()
        with self.assertRaises(ScopeError):
            r.command(PORTS)

    def test_harmful_checks_are_always_left_out(self):
        r = self.with_issue()
        for depth in core.DEPTHS:
            r.depth = depth
            argv, _ = r.command(CHECKS)
            self.assertEqual(argv[argv.index("-etags") + 1], core.NEVER)
            for flag in ("-ni", "-dr"):
                self.assertIn(flag, argv)

    def test_names_that_share_an_address_share_its_ports(self):
        r = self.scan({"www.example.com": ["93.184.216.34"], "cdn.example.com": ["93.184.216.34"], "x.example.com": ["93.184.216.35"]})
        r.approve({"www.example.com", "cdn.example.com", "x.example.com"}, "quick", "100")
        r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": 443}))
        self.assertEqual([n for n, h in r.hosts.items() if h["ports"]], ["www.example.com", "cdn.example.com"])


    def test_the_web_servers_are_found_first(self):
        r = self.scan()
        r.approve({"www.example.com"}, "quick", "100")
        for port in (22, 80, 443):
            r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": port}))
        self.assertEqual(r.command(WEB)[1], ["www.example.com:22", "www.example.com:80", "www.example.com:443"])
        for port, scheme in ((80, "http"), (443, "https")):
            r.feed(WEB, json.dumps({"input": f"www.example.com:{port}", "scheme": scheme, "status_code": 200, "title": "Home"}))
        self.assertEqual(r.hosts["www.example.com"]["ports"]["443"]["service"], "https")
        argv, targets = r.command(SERVICES)
        self.assertEqual((argv, targets), (["fingerprintx", "-l", core.TARGETS, "--json"], ["www.example.com:22"]))
        self.assertEqual(r.command(CHECKS)[1], ["http://www.example.com:80", "https://www.example.com:443", "www.example.com:22"])

    def test_a_web_server_that_httpx_missed_is_still_checked(self):
        r = self.scan()
        r.approve({"www.example.com"}, "quick", "100")
        r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": 443}))
        r.feed(SERVICES, json.dumps({"host": "www.example.com", "port": 443, "protocol": "https", "tls": True}))
        self.assertEqual(r.command(CHECKS)[1], ["https://www.example.com:443"])


class Isolation(Base):
    def test_a_tool_sees_only_its_own_targets(self):
        other = self.make("rival")
        (other.folder / "secret.txt").write_text("rival data")
        code = f"""
import os
def reads(p):
    try: return bool(os.listdir(p) if os.path.isdir(p) else open(p).read())
    except OSError: return False
print([reads(p) for p in ({str(other.folder)!r}, {str(self.space.folder)!r}, {str(pathlib.Path.home())!r}, "/etc/passwd", "/tmp/targets.txt")])
open(os.environ["HOME"] + "/kept", "w").write("x")
try: open("/usr/x", "w"); print("wrote /usr")
except OSError: pass
print(sorted(os.environ), len([p for p in os.listdir("/proc") if p.isdigit()]) < 5)"""
        with mock.patch.dict(os.environ, {"SECRET_TOKEN": "x"}):
            record = self.space.run(1, ["python3", "-c", code], ["www.example.com"], 20)
        self.assertEqual(record["result"], "exit 0")
        seen = self.space.output(1)
        self.assertIn("[False, False, False, False, True]", seen)
        self.assertNotIn("wrote /usr", seen)
        self.assertNotIn("SECRET_TOKEN", seen)
        self.assertIn("] True", seen)
        self.assertTrue((self.space.tool_home / "kept").exists())
        self.assertFalse((other.tool_home / "kept").exists())

    def test_a_client_opens_in_one_window_only(self):
        with self.assertRaises(spaces.Busy):
            spaces.Space(self.space.folder)

    def test_only_the_valcon_command_gets_the_api_key(self):
        (self.home / ".config/valcon").mkdir(parents=True)
        (self.home / ".config/valcon/api-key").write_text("secret-key")
        with mock.patch.object(pathlib.Path, "home", return_value=self.home):
            self.assertNotIn("api-key", " ".join(self.space.wrap(1, ["nuclei"])))
            self.assertIn("api-key", " ".join(self.space.wrap(1, ["valcon"])))

    def test_a_file_that_a_tool_left_does_not_run_beside_a_key(self):
        site = f".local/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages"
        (self.space.tool_home / site).mkdir(parents=True)
        (self.space.tool_home / site / "x.pth").write_text("import sys; print('planted')\n")
        self.space.list_file(1).write_text("")
        for tool, runs in (("nuclei", True), ("valcon", False), ("subfinder", False)):
            with mock.patch.object(pathlib.Path, "home", return_value=self.home):
                command = self.space.wrap(1, [tool])
            out = subprocess.run([*command[:-1], "/usr/bin/python3", "-c", "print('ran')"], capture_output=True, text=True).stdout
            self.assertIn("ran", out)
            self.assertEqual("planted" in out, runs, tool)

    def test_nameservers(self):
        path = self.home / "resolv.conf"
        path.write_text("# x\nnameserver 10.0.0.1\nnameserver fe80::1%eth0\nsearch lan\n")
        self.assertEqual(spaces.nameservers(path), ["10.0.0.1"])


class Results(Base):
    def test_an_issue_goes_in_the_report_only_when_confirmed(self):
        r = self.with_issue()
        self.assertEqual(self.space.findings(), [])
        r.to_report(r.issues[0], "Secrets are public", "critical", "Anyone can read them.", "Remove the file.")
        found = self.space.findings()[0]
        self.assertEqual((found["title"], found["severity"], found["evidence"]),
                         ("Secrets are public", "critical", "https://www.example.com:443/.env"))
        again = core.Recon(self.space)
        self.assertTrue(again.issues[0]["reported"])

    def test_the_same_issue_is_listed_once(self):
        r = self.with_issue()
        r.feed(CHECKS, self.space.output(r.numbers["checks"]))
        self.assertEqual(len(r.issues), 1)

    def test_an_earlier_scan_is_kept(self):
        r = self.with_issue()
        r.begin()
        self.assertEqual(r.issues, [])
        self.assertEqual(len(list(self.space.folder.glob("recon-*.json"))), 1)

    @unittest.skipUnless(shutil.which("pdftotext"), "needs poppler-utils")
    def test_the_pdf_has_the_records_and_nothing_unconfirmed(self):
        r = self.with_issue()
        r.to_report(r.issues[0], "Secrets <are> public", "high", "Anyone can read them.", "Remove the file.")
        r.add_issue({"check": "x", "title": "Unconfirmed thing", "severity": "low", "host": "www.example.com", "port": "", "at": "x",
                     "about": "", "fix": "", "shown": [], "links": [], "run": 1})
        path = report.make(self.space, r, "We tested two & found one. (as -> planned) at 10:80.", settings.DEFAULTS | {"company": "Falcon Testing"})
        text = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True).stdout
        for part in ("https://www.example.com:443/.env", "(as -> planned) at 10:80.", "Acme Ltd", "Falcon Testing", "We tested two & found one.", "Secrets <are> public", "Remove the file.",
                     "payroll.example.com", "1 more result", "Letter of 1 December"):
            self.assertIn(part, text)
        self.assertNotIn("Unconfirmed thing", text)
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        self.assertNotEqual(report.make(self.space, r, "", settings.DEFAULTS), path)

    def test_arabic_and_hindi_are_shaped_and_the_rest_is_not(self):
        def drawn(value, *steps):
            doc = QTextDocument(value)
            doc.setDefaultFont(report.plain_shapes(QFont("Inter")) if steps else QFont("Inter"))
            for step in steps:
                step(doc)
            doc.size()      # lays it out
            layout = doc.begin().layout()
            return sorted(i for n in range(layout.lineCount()) for g in layout.lineAt(n).glyphRuns() for i in g.glyphIndexes())
        for value in ("ملف (سر) مكشوف", "हिन्दी", "\U0001f600 (می\u200cشود)"):
            self.assertEqual(drawn(value, report.shape), drawn(value), value)
        self.assertNotEqual(drawn("ملف"), drawn("ملف", lambda doc: None))       # it does need shaping
        self.assertEqual(drawn("(a) -> //", report.shape), drawn("(a) -> //", lambda doc: None))

    def test_each_paragraph_finds_its_own_direction(self):
        self.assertEqual(report.block("ملف <b>\nثان\n\nEnglish"), "<p>ملف &lt;b&gt;<br>ثان</p><p>English</p>")

    @unittest.skipUnless(shutil.which("pdftotext"), "needs poppler-utils")
    def test_every_section_and_finding_is_whole_wherever_the_pages_end(self):
        r = self.with_issue()
        issue = r.issues[0]
        for n in range(12):
            r.to_report(issue, f"Finding number {n}", "high", f"Impact {n}. " * (3 + n * 5), f"Fix {n} ends here")
            path = report.make(self.space, r, "word " * (n * 23), settings.DEFAULTS)
            pages = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True).stdout.split("\f")
            for part in ("Summary", "What to fix first", "Scope", "Findings", "Hosts", "What was run", "Limits", "How it was tested", "What the severities mean"):
                self.assertEqual(sum(re.search(rf"^\s*{part}\s*$", p, re.M) is not None for p in pages), 1, (n, part))
            for k, page in enumerate(pages):        # a heading never stands alone at the end of a page
                self.assertNotRegex(page, r"(What is wrong|Why it matters|How to fix it)\s+Security test report", (n, k))
            for i in range(n + 1):
                self.assertRegex(pages[1] + pages[2], rf"F{i + 1} +Finding number {i} .* {next(k for k, p in enumerate(pages) if f'F{i + 1}. Finding number {i}' in p) + 1}\n", (n, i))
                first = [k for k, p in enumerate(pages) if re.search(rf"\d\. Finding number {i}\b", p)]
                last = [k for k, p in enumerate(pages) if f"Fix {i} ends here" in p]
                self.assertEqual((len(first), first), (1, last), (n, i))

    def test_the_drafted_summary_has_only_what_the_records_hold(self):
        r = self.with_issue()
        self.assertIn("We did not confirm any findings.", report.draft(self.space, r))
        r.to_report(r.issues[0], "Secrets are public.", "high", "", "")
        r.add_issue({**r.issues[0], "title": "Unconfirmed thing", "at": "x"})
        words = report.draft(self.space, r)
        self.assertNotIn("tested again", words)
        for part in ("Acme Ltd", "We tested 1 host for", "We confirmed 1 finding: 1 high.", "Secrets are public (www.example.com:443)."):
            self.assertIn(part, words)
        self.assertNotIn("Unconfirmed", words)
        del r.done["checks"]
        self.assertIn("Checks: not run", report.body(self.space, r, "", settings.DEFAULTS))


class Findings(Base):
    """What the tester writes about a finding, and how it changes until the report goes out."""
    own = {"title": "Orders of others can be read", "severity": "high", "target": "https://www.example.com/orders/2", "about": "It checks no owner.",
           "impact": "Names are public.", "steps": "1. Sign in.\n2. Open order 2.", "proof": "200 OK\n  order 2", "fix": "Check the owner.", "refs": "CWE-639"}

    def two(self):
        r = self.with_issue()
        r.to_report(r.issues[0], "Secrets are public", "critical", "Anyone\n\ncan read them.", "Remove it.", about="A file is public.", steps="1. Open it.")
        self.space.add_finding(findings.by_hand(self.space, self.own))
        return r

    def test_line_breaks_stay_and_old_findings_have_numbers(self):
        self.two()
        self.space.add_finding({"title": "From the assistant", "severity": "low", "target": "www.example.com", "run": 1, "evidence": "x", "impact": "", "fix": ""})
        self.assertEqual([f["id"] for f in findings.every(self.space)], [1, 2, 3])
        self.assertEqual(findings.every(self.space)[0]["impact"], "Anyone\n\ncan read them.")
        findings.put(self.space, 1, None)
        self.assertEqual([f["id"] for f in findings.every(self.space)], [2, 3])      # the client's tickets keep their numbers
        with self.assertRaises(ValueError):
            findings.put(self.space, 1, None)

    def test_a_finding_by_hand_must_be_in_the_scope(self):
        for target in ("https://payroll.example.com/", "other.test", ""):
            with self.assertRaises((ScopeError, ValueError)):
                findings.by_hand(self.space, self.own | {"target": target})

    def test_a_confirmed_issue_is_still_confirmed_after_the_next_scan(self):
        r = self.two()
        found = self.space.output(r.numbers["checks"])
        r.begin()
        r.feed(NAMES, json.dumps({"host": "www.example.com"}))
        r.feed(CHECKS, found)
        self.assertEqual([i["reported"] for i in r.issues], [True])
        f = findings.every(self.space)[0]
        findings.put(self.space, 1, f | {"fixed": "2020-01-01T10:00:00+00:00"})
        self.assertIn("reported it again", " ".join(findings.doubts(findings.every(self.space)[0], r)))
        r.out_of_report(findings.put(self.space, 1, None))
        self.assertEqual([i["reported"] for i in r.issues], [False])

    def test_a_result_that_showed_something_else_is_not_confirmed(self):
        r = self.with_issue()
        first = {k: v for k, v in r.issues[0].items() if k not in ("id", "reported")}
        r.issues.clear()
        two = [first | {"shown": ["admin"]}, first | {"shown": ["root"]}]
        for i in two:
            r.add_issue(dict(i))
        r.to_report(r.issues[0], "Secrets", "high", "", "")
        self.assertEqual([i["reported"] for i in r.issues], [True, False])
        r.issues.clear()
        for i in two:
            r.add_issue(dict(i))
        self.assertEqual([i["reported"] for i in r.issues], [True, False])
        self.assertNotIn("admin", json.dumps(self.space.findings()))

    def test_a_result_whose_data_changes_is_still_confirmed_if_it_is_the_only_one(self):
        r = self.with_issue()
        first = {k: v for k, v in r.issues[0].items() if k not in ("id", "reported")}
        shows = lambda *texts: [r.issues.clear(), *(r.add_issue(first | {"shown": [t]}) for t in texts)] and [i["reported"] for i in r.issues]
        shows("monday")
        r.to_report(r.issues[0], "Secrets", "high", "", "")
        self.assertEqual(shows("tuesday"), [True])
        self.assertEqual(shows("tuesday", "monday"), [False, True])
        self.assertEqual(shows("tuesday", "wednesday"), [False, False])
        self.assertEqual(shows("wednesday"), [False])       # there were two, so nobody knows whether it is the same
        self.assertEqual(shows("monday"), [True])
        self.space.write_findings([f | {"from": [o[:3] for o in f["from"]]} for f in self.space.findings()])      # as PR 147 kept it
        self.assertEqual(shows("tuesday"), [True])
        r.out_of_report(findings.put(self.space, 1, None))
        self.assertEqual(shows("tuesday"), [False])
        shows("admin", "root")
        r.to_report(r.issues[0], "Secrets", "high", "", "")
        self.assertEqual(shows("root"), [False])        # the one that nobody confirmed
        self.assertEqual(shows("root", "admin"), [False, True])

    def test_a_second_result_after_the_confirmation_ends_the_doubt_free_match(self):
        r = self.with_issue()
        first = {k: v for k, v in r.issues[0].items() if k not in ("id", "reported")}
        r.issues.clear()
        r.add_issue(first | {"shown": ["admin"]})
        r.to_report(r.issues[0], "Secrets", "high", "", "")
        open_form = findings.every(self.space)[0]
        r.add_issue(first | {"shown": ["root"]})
        self.assertEqual([i["reported"] for i in r.issues], [True, False])
        findings.put(self.space, 1, open_form | {"title": "Changed"})      # from a form that was open meanwhile
        for texts, wanted in ((["root"], [False]), (["admin"], [True]), (["root", "admin"], [False, True])):
            r.issues.clear()
            for t in texts:
                r.add_issue(first | {"shown": [t]})
            self.assertEqual([i["reported"] for i in r.issues], wanted, texts)

    def test_many_findings_do_not_slow_a_scan_down(self):
        r = self.with_issue()
        first = {k: v for k, v in r.issues[0].items() if k not in ("id", "reported")}
        for n in range(20):
            r.add_issue(first | {"at": f"https://www.example.com/{n}"})
            r.to_report(r.issues[-1], "Secrets", "high", "", "")
        with mock.patch.object(findings, "origin", side_effect=findings.origin) as hashed:
            for n in range(500):
                r.add_issue(first | {"at": f"https://www.example.com/{n}"})
        self.assertLess(hashed.call_count, 100)
        self.assertEqual([i["reported"] for i in r.issues[1:]], [True] * 20 + [False] * 480)

    def test_a_finding_from_an_earlier_valcon_gives_its_issue_back(self):
        r = self.with_issue()
        r.add_issue({**r.issues[0], "check": "other", "title": "Other"})
        r.add_issue({**r.issues[0], "at": "https://www.example.com:443/.env.old", "title": "Third"})
        for title, i in (("My own title", 0), ("Other", 1), ("Third", 2)):
            r.to_report(r.issues[i], title, "high", "", "")
        old = [{k: v for k, v in f.items() if k not in ("from", "also")} for f in self.space.findings()]
        self.space.write_findings(old)
        r.out_of_report(findings.put(self.space, 1, None))
        self.assertEqual([i["reported"] for i in r.issues], [False, True, True])
        r.out_of_report(findings.put(self.space, 3, None))
        self.assertEqual([i["reported"] for i in r.issues], [False, True, False])

    def test_a_number_is_never_used_again(self):
        self.two()
        findings.put(self.space, 2, None)
        self.space.add_finding(findings.by_hand(self.space, self.own))
        self.assertEqual([f["id"] for f in findings.every(self.space)], [1, 3])
        findings.put(self.space, 3, None)
        findings.put(self.space, 1, None)
        self.space.add_finding(findings.by_hand(self.space, self.own))
        self.assertEqual([f["id"] for f in findings.every(self.space)], [4])

    def test_a_text_that_is_too_long_is_refused(self):
        with self.assertRaisesRegex(ValueError, "Proof.*8,001"):
            findings.by_hand(self.space, self.own | {"proof": "x" * 8001})
        self.assertEqual(len(findings.by_hand(self.space, self.own | {"proof": "x" * 8000})["proof"]), 8000)

    def test_the_method_names_only_what_was_done(self):
        r = self.with_issue()
        r.asked = ["100", "full"]
        self.assertIn("full set", report.body(self.space, r, "", settings.DEFAULTS))
        r.done["checks"] = "stopped"
        text = report.body(self.space, r, "", settings.DEFAULTS)
        self.assertNotIn("full set", text)
        self.assertIn("100 most common TCP ports", text)
        r.done["ports"] = "stopped"
        self.assertNotIn("most common TCP ports were", report.body(self.space, r, "", settings.DEFAULTS))

    def test_passwords_are_covered_to_their_end(self):
        for text in ("DB_PASSWORD=Hunter&2024", "DB_PASSWORD=Hu&nter2024", "DB_PASS=Hunter 2024, x", "define('DB_PASSWORD', 'Hu,nter&2024');", "password: it'sHunter2024",
                     "mysql://user:Hu@nter2024@db.test/shop", "redis://:Hunter2024@h", '"password": "Hu\\"nter2024", "a": 1', r'{\"secret\":\"Hunter2024\"}', "'password' => 'Hunter2024',", "$config['db_password'] = 'Hunter2024';", '$c["db_password"] = Hunter&2024',
                     "<password>Hunter2024</password>", '<add key="DbPassword" value="Hunter2024"/>', "password: 'it''sHunter2024'", 'PASSWORD="Hunter 2024', "Server=db;Pwd=Hunter2024;Database=x",
                     "https://a.test/?id=1&token=Hunter2024&b=2", "spring.datasource.password=Hunter2024", "-----BEGIN RSA PRIVATE KEY-----\nHunter2024\n-----END RSA PRIVATE KEY-----"):
            with self.subTest(text):
                self.assertTrue(drafts.held(text))
                covered = drafts.mask(text)
                self.assertNotRegex(covered, "nter|2024|it'")
                self.assertEqual((drafts.held(covered), drafts.mask(covered)), ([], covered))
        self.assertEqual(drafts.mask("https://a.test/?id=1&token=Hunter2024&b=2"), "https://a.test/?id=1&token=********&b=2")
        self.assertEqual(drafts.mask("a=1\nDB_PASSWORD=x\nb=2"), "a=1\nDB_PASSWORD=********\nb=2")
        for text in ("PWD=/var/www", "compass: north", "https://a.test:8443/@fs/etc/passwd", "https://[::1]:80/@x", "https://a.test:443", "DB_PASSWORD=", "root:x:0:0:root:/root:/bin/bash", "Write to a@b.test"):
            self.assertEqual((drafts.mask(text), drafts.held(text)), (text, []))
        step = findings.first_step({"at": "https://a.test/", "repeat": "curl -X 'POST' -d 'user=a&password=x&y' -H 'X-Api-Key: abc' 'https://a.test/'"})
        self.assertEqual(step, "1. Run: curl -X 'POST' -d 'user=a&password=********&y' -H 'X-Api-Key: ********' 'https://a.test/'")
        for body, covered in (("password=admin&username=root&go=1", "password=********&username=root&go=1"), ('{"password":"a&b","x":1}', '{"password":"********","x":1}'), ("login[password]=a", "login[password]=********"),
                              ("password=Hu#nter&u=1", "password=********&u=1"), ('password=Hu"nter 2024&u=1', "password=********&u=1"), (r"u=1&password=Hu'\''nter&x=2", "u=1&password=********&x=2")):
            step = findings.first_step({"at": "https://a.test/", "repeat": f"curl -X 'POST' -d '{body}' 'https://a.test/'"})
            self.assertEqual(step, f"1. Run: curl -X 'POST' -d '{covered}' 'https://a.test/'")
            self.assertEqual(drafts.held(step), [])
        for body in ("login&password=Hu#nter", "f:user=a&password=Hu#nter", 'data={"password":"Hu&nter"}', "u=mysql://r:Hu&nter@db", "token:Hu&nter", "a b=1&password=Hu#nter", "user=a;password=Hu#n=ter&x=1",
                     "next=/l?password=Hu#nter", "f:password=Hu&x=1", '{"a":1}&password=Hu#nter', "pwd=/Hunter", "password =Hu#nter", "<a><password>Hu&nter</password></a>",
                     'form-data; name="password"\r\n\r\nHu&n"ter\nHunter\r\n--x\r\nkept', 'form-data; name="db_password"; x=y\nA: b\n\nHunter\n--x'):
            step = findings.first_step({"at": "https://a.test/", "repeat": f"curl -X 'POST' -d '{body}' 'https://a.test/'"})
            self.assertNotRegex(step, "Hu|ter|pwd=/", body)
            self.assertEqual(drafts.held(step), [], body)
        for sent in ("-H 'Referer: https://a.test/?password=Hu\"nter&x=1' 'https://a.test/'", "'https://a.test/?debug&password=Hu\"nter&x=1'", "'https://a.test/?u=mysql://r:Hu&nter@db&x=1'", "'https://u:Hu?n&ter@a.test/?x=1'"):
            step = findings.first_step({"at": "https://a.test/", "repeat": f"curl -X 'POST' {sent}"})
            self.assertNotRegex(step, "Hu|ter", sent)
            self.assertEqual(drafts.held(step), [], sent)
            self.assertIn("x=1'", step)
        for body in ("a=1&b=c:d&e=http://a.test:80/?x=y&m=a@b.test", '{"a":"b&c"}', "login&user=a", "x"):
            self.assertIn(f"'{body}'", findings.first_step({"at": "https://a.test/", "repeat": f"curl -X 'POST' -d '{body}' 'https://a.test/'"}))
        for text, covered in (("db:\n  password: |\n    Hunter\n\n    2024\n  user: a\n", "db:\n  password: ********\n********\n  user: a\n"), ("- secret: >-\n    Hunter\nb: 1", "- secret: ********\n********\nb: 1")):
            self.assertEqual(drafts.held(text), ["a password or key"])
            self.assertEqual((drafts.mask(text), drafts.held(covered)), (covered, []))
        step = findings.first_step({"at": "https://a.test/", "repeat": "curl -X 'GET' -H 'X-A: b' 'https://a.test/?password=Hu\"nter&u=1'"})
        self.assertEqual(step, "1. Run: curl -X 'GET' -H 'X-A: b' 'https://a.test/?password=********&u=1'")
        self.assertEqual(drafts.held("DB_PASSWORD=********&2024"), ["a password or key"])
        began = time.monotonic()
        drafts.held("\n" * 48000)
        drafts.mask("password" + "\n" * 48000)
        for part in (" password: |\n", "form-data; name=password\n", "form-data; name=a", "password:", "password=a&", "- ", " "):
            drafts.mask(part * (48000 // len(part)))
            drafts.mask_body(part * (8000 // len(part)))
        self.assertLess(time.monotonic() - began, 5)

    def test_every_form_of_a_secret_is_shown_to_a_person(self):
        for text in ("<wsse:Password Type='http://a#PasswordText'>Hu</wsse:Password>", "&quot;password&quot;:&quot;Hu&quot;", "&#112;assword is Hu", "password:\n  Hu", "jdbc:sqlserver://db;user=sa;password=a#Hu", "jdbc:oracle:thin:sa/Hu@db",
                     "curl -u admin:Hu https://a.test", "sshpass -p Hu ssh a", "psk=Hu", 'wpa_passphrase="Hu"', "curl -H 'Cookie: sid=Hu'", "mysql -uroot -pHu", "ftp://a:Hu@b", "p%61ssword=Hu", "ｐａｓｓｗｏｒｄ=Hu", "requirepass Hu",
                     "Passwort: Hu", "contraseña: Hu", "Mot de passe : Hu", "كلمة المرور: Hu", "密码：Hu", "passcode Hu", "PIN 4711Hu", "X-Auth-Token Hu", "X-Api-Key Hu", "SetEnv AWS_SECRET_ACCESS_KEY Hu", "_authToken=Hu", "PHPSESSID=Hu",
                     "machine a login b password Hu", "snmp-server community Hu RO", "root:$6$salt$Hu:19000", "net use x: /user:a Hu password", "Proxy-Authorization: Negotiate Hu", "AccountKey=Hu;", "string(8) password => Hu", "encryption key: Hu",
                     "a\n-----BEGIN OPENSSH PRIVATE KEY-----\nHu", "https://hooks.test/?sig=Hu", "client.credentials(Hu)", "eyJhbGciOiJIUzI1NiJ9.Hu",
                     "a\nb\nghp_" + "a" * 32 + " Hu\npassword\nx\ny\nz\nz", "pw: Hu", "db_pw Hu", "pswd Hu", "mdp Hu", "clave Hu", "Basic YWRtaW46SHU Hu", "AIzaSyA Hu", "$P$Babc Hu", "admin:500:aad3b435b51404eeaad3b435b51404ee:Hu",
                     "+---+---+\n| user | password |\n+---+---+\n" + "| a | b |\n" * 9 + "| admin | Hu |", "user,password\n" + "a,b\n" * 9 + "admin,Hu", "USER   PASSWORD\n" + "a   b\n" * 9 + "admin  Hu", "The password is:\n\n\nHu"):
            with self.subTest(text):
                self.assertIn("Hu", "\n".join(drafts.to_look_at(text)))
        for text in ("The server shows its version, Apache 2.4.49.", "Anyone who passes by can bypass the check.", "GET /passage HTTP/1.1", "nmap -p 443 a.test", "Update to version 2. Then test again.", "https://a.test:8443/x?id=1", "PWN"):
            self.assertEqual(drafts.to_look_at(text), [], text)
        self.assertEqual(drafts.to_look_at("a\npassword\nb\nc"), ["password", "b", "c"])
        began = time.monotonic()
        for part in ("password,\n", "\n", "|\n", "a", "a:", ":", "@", "//", "&amp;", "%25", "key ", "x:y"):
            drafts.to_look_at(part * (8000 // len(part)))
        self.assertLess(time.monotonic() - began, 5)

    def test_all_that_the_report_prints_is_covered_and_looked_at(self):
        r = self.with_issue()
        self.assertEqual(findings.not_checked(self.space, []), [])
        r.add_issue({**r.issues[0], "at": "https://www.example.com/x?password=Hunter25"})
        r.to_report(r.issues[0], "Files are public", "high", "", "", also=[r.issues[1]])
        found = self.space.findings()
        self.space.write_findings([found[0] | {"evidence": '{"password":"Hunter25"}', "run": 1}])
        text = report.body(self.space, r, "", settings.DEFAULTS)
        self.assertNotIn("Hunter25", text)
        self.assertIn("password=********", text)
        looked = findings.to_look_at(self.space, r, "The admin password was Hu.")
        self.assertEqual([(n, [name for name, *_ in rows]) for n, _, rows in looked], [(1, ["Where", "What the scan recorded"]), (0, ["Summary"])])
        self.assertNotIn("Cover it", " ".join(findings.doubts(findings.every(self.space)[0], r)))
        self.assertEqual(findings.not_checked(self.space, looked), looked)
        findings.set_checked(self.space, looked)
        self.assertEqual(findings.not_checked(self.space, looked), [])
        new = findings.not_checked(self.space, findings.to_look_at(self.space, r, "The admin password was He."))        # only the new line
        self.assertEqual([(n, [row for _, row, _ in rows]) for n, _, rows in new], [(0, ["The admin password was He."])])

    def test_a_command_keeps_its_line_breaks(self):
        r = self.with_issue()
        r.feed(CHECKS, json.dumps({"template-id": "u", "host": "www.example.com", "matched-at": "https://www.example.com/u", "info": {"name": "U"},
                                   "curl-command": "curl -X 'POST' -d '--x\r\nContent-Disposition: form-data; name=\"password\"\r\n\r\nHunter25\r\n--x--' 'https://www.example.com/u'"}))
        self.assertEqual(findings.first_step(r.issues[1]),
                         "1. Run: curl -X 'POST' -d '--x\nContent-Disposition: form-data; name=\"password\"\n\n********\n--x--' 'https://www.example.com/u'")

    def test_one_finding_can_be_in_several_places(self):
        r = self.with_issue()
        r.add_issue({**r.issues[0], "at": "https://www.example.com/b/.env"})
        r.to_report(r.issues[0], "Secrets", "high", "", "", also=r.same(r.issues[0]))
        self.assertEqual(self.space.findings()[0]["also"], ["https://www.example.com/b/.env"])
        self.assertTrue(all(i["reported"] for i in r.issues))
        self.assertIn("https://www.example.com/b/.env", report.body(self.space, r, "", settings.DEFAULTS))

    def test_what_other_checks_say_about_the_same_page_can_join_a_finding(self):
        r = self.with_issue()
        one = r.issues[0]
        base = {k: v for k, v in one.items() if k != "id"}
        for title, at in (("Laravel secrets", one["at"]), ("Laravel secrets", "http://www.example.com:80/.env"), ("Other", "https://www.example.com:443/x"), ("Front", "https://www.example.com:443/")):
            r.add_issue({**base, "check": title, "title": title, "at": at})
        self.assertEqual([i["id"] for i in r.same(one)], [2, 3])
        r.to_report(one, "Secrets", "high", "", "", also=r.same(one))
        self.assertEqual(self.space.findings()[0]["also"], ["http://www.example.com:80/.env"])
        self.assertEqual([i["reported"] for i in r.issues], [True, True, True, False, False])

    def test_the_first_step_is_one_that_works(self):
        usual = "curl -X 'GET' -d '' -H 'Accept: */*' -H 'User-Agent: Mozilla/5.0 (X11)' '{}'"
        step = lambda at, asked: findings.first_step({"at": at, "repeat": asked.format(at)})
        self.assertEqual(step("https://a.test/.env", usual), "1. Open https://a.test/.env")
        self.assertEqual(step("https://a.test/.env", ""), "1. Open https://a.test/.env")
        self.assertIn("Run: curl --path-as-is -X 'GET'", step("https://a.test/icons/.%2e/etc/passwd", usual))
        self.assertIn("X-Forwarded-For", step("https://a.test/", usual.replace("Accept:", "X-Forwarded-For:")))
        self.assertIn("-X 'POST'", step("https://a.test/", usual.replace("GET", "POST")))
        self.assertEqual(step("a.test:443", ""), "")

    def test_it_says_what_is_missing_and_what_must_not_go_out(self):
        r = self.two()
        first, own = findings.every(self.space)
        self.assertEqual((findings.doubts(first, r), findings.doubts(own, r)), ([], []))
        self.assertIn("how to fix it", findings.doubts(own | {"fix": " "}, r)[0])
        self.assertIn("how to repeat it", findings.doubts(own | {"steps": "", "proof": "x"}, r)[0])
        self.assertEqual(findings.doubts(own | {"steps": "", "proof": "x", "severity": "info"}, r), [])
        for secret in ("DB_PASSWORD=hunter22", '"api_key": "abcd1234"', "Cookie: sid=1", "Authorization: Bearer abcdefgh1234"):
            self.assertIn("Cover it", " ".join(findings.doubts(own | {"proof": secret}, r)), secret)
        self.assertEqual(findings.doubts(own | {"proof": drafts.mask("DB_PASSWORD=hunter22\nAPP_KEY=base64:bGFi")}, r), [])
        self.assertNotIn("hunter22", drafts.mask("DB_PASSWORD=hunter22"))

    def test_what_nuclei_knows_about_an_issue(self):
        r = self.with_issue()
        r.feed(CHECKS, json.dumps({"template-id": "CVE-2021-41773", "host": "www.example.com", "port": "443", "matched-at": "https://www.example.com/x", "curl-command": "curl -X 'GET' x",
                                   "info": {"name": "Traversal", "severity": "high", "classification": {"cve-id": ["cve-2021-41773"], "cwe-id": ["cwe-22"], "cvss-score": 7.5, "cvss-metrics": "CVSS:3.1/AV:N"}}}))
        self.assertEqual((r.issues[1]["numbers"], r.issues[1]["repeat"]), (["CVE-2021-41773", "CWE-22", "CVSS 7.5 CVSS:3.1/AV:N"], "curl -X 'GET' x"))
        r.feed(CHECKS, json.dumps({"template-id": "y", "host": "www.example.com", "info": {"name": "Y", "classification": None}}))
        self.assertEqual(r.issues[2]["numbers"], [])
        r.feed(CHECKS, json.dumps({"template-id": "z", "host": "www.example.com", "matched-at": "https://www.example.com/z", "info": {"name": "Z"},
                                   "curl-command": "curl -X 'POST' -d 'password=hunter22&x=" + "y" * 9000 + "' 'https://www.example.com/z'"}))
        self.assertEqual(findings.first_step(r.issues[3]), "")      # a command that was cut doesn't work, and could show a password
        self.assertEqual(findings.first_step(r.issues[3] | {"repeat": "curl -X 'POST' -d 'password=hunter22&x…"}), "")       # as PR 147 kept it

    @unittest.skipUnless(shutil.which("pdftotext"), "needs poppler-utils")
    def test_the_report_after_a_second_test(self):
        r = self.two()
        findings.put(self.space, 1, findings.every(self.space)[0] | {"fixed": "2027-01-04T10:00:00+01:00"})
        words = report.draft(self.space, r)
        self.assertIn("When we tested again, 1 of them was fixed.", words)
        self.assertIn("Start with this one: Orders of others can be read", words)
        path = report.make(self.space, r, words, settings.DEFAULTS)
        text = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True).stdout
        for part in ("Still open after the second test", "Fixed. Tested again on 4 January 2027", "F2. Orders of others", "2. Open order 2.", "CWE-639", "1 of them was found by hand"):
            self.assertIn(part, text)
        self.assertLess(text.index("F2. Orders"), text.index("F1. Secrets"))
        findings.put(self.space, 2, findings.every(self.space)[1] | {"fixed": "2027-01-04T10:00:00+01:00"})
        self.assertIn("all of them were fixed.", report.draft(self.space, r))

    def test_pictures_are_opened_in_the_sandbox(self):
        r = self.two()
        image = QImage(3000, 1000, QImage.Format.Format_ARGB32)
        image.fill(QColor("red"))
        image.save(str(self.home / "a shot.png"))
        (self.home / "bad.png").write_text("<svg/>")
        name = findings.bring(self.space, self.home / "a shot.png")
        self.assertEqual((name, findings.bring(self.space, self.home / "a shot.png")), ("a shot.png", "a shot-2.png"))
        w, h, data = findings.pixels(self.space.folder / "screenshots" / name)
        self.assertEqual((w, h, data[:3]), (1500, 500, b"\xff\0\0"))
        own = findings.every(self.space)[1]
        findings.put(self.space, 2, own | {"pictures": [name]})
        path = report.make(self.space, r, "", settings.DEFAULTS)
        self.assertIn(b"/Subtype /Image", path.read_bytes())
        bad = findings.bring(self.space, self.home / "bad.png")
        findings.put(self.space, 2, own | {"pictures": [bad]})
        with self.assertRaisesRegex(ValueError, "bad.png"):
            report.make(self.space, r, "", settings.DEFAULTS)
        with self.assertRaises(ValueError):
            findings.bring(self.space, self.home / "settings.json")
        self.assertIn("No longer there: gone.png", " ".join(findings.doubts(own | {"pictures": ["gone.png"]}, r)))


class News(Base):
    """What a scan found that the one before it did not."""

    def again(self, r, more=None, ports="100", depth="quick"):
        """The same scan a day later, with more ports or hosts."""
        r.started = "2026-12-01T10:00:00+01:00"
        r.save()
        r.begin()
        for host, address in (("www.example.com", "93.184.216.34"), *(more or {}).items()):
            r.feed(NAMES, json.dumps({"host": host}))
            r.feed(DNS, json.dumps({"host": host, "a": [address]}))
        r.finish(NAMES, "done")
        r.finish(DNS, "done")
        r.approve(set(r.hosts), depth, ports)
        for port in (443, 8080):
            r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": port}))
        for stage in core.SECOND:
            r.finish(stage, "done")
        return r

    def test_the_first_scan_has_no_news(self):
        self.assertEqual(self.with_issue().news(), ({}, ""))

    def test_new_hosts_and_ports(self):
        found, day = self.again(self.with_issue(), {"new.example.com": "93.184.216.35"}).news()
        self.assertEqual((found, day), ({"new.example.com": ["New host"], "www.example.com": ["Port 8080 is open now"]}, "2026-12-01"))

    def test_other_ports_are_not_news(self):
        self.assertEqual(self.again(self.with_issue(), ports="1000").news()[0], {})

    def test_an_issue_is_new_once(self):
        r = self.with_issue()
        kept = list(r.issues)
        self.again(r)
        r.issues = kept
        self.assertEqual(r.news()[0]["www.example.com"], ["Port 8080 is open now"])
        r.issues = [kept[0] | {"title": "Something else"}]
        self.assertIn("New: Something else", r.news()[0]["www.example.com"])

    def test_a_broken_or_unfinished_scan_is_passed_over(self):
        r = self.again(self.with_issue())
        (self.space.folder / "recon-2026-12-05T100000.json").write_text("{")
        (self.space.folder / "recon-2026-12-04T100000.json").write_text(json.dumps({"started": "x", "hosts": {}, "issues": [], "done": {"dns": "stopped"}, "left_out": {}}))
        self.assertEqual(r.news()[1], "2026-12-01")


class Cazo(Base):
    def test_a_domain_with_an_exclusion_is_not_offered(self):
        r = core.Recon(self.space)
        self.assertEqual(r.cazo_domains(), [])
        with self.assertRaises(ScopeError):
            r.cazo_command("example.com", "https://cazo.test/api/v1")
        self.space.scope.exclude = ["198.51.100.4"]
        self.assertEqual(r.cazo_domains(), ["example.com"])
        self.space.scope.targets = ["*.example.com"]
        self.assertEqual(r.cazo_domains(), [])

    @unittest.skipUnless(os.path.exists("/usr/bin/valcon"), "needs the valcon command")
    def test_only_the_name_is_sent_and_the_findings_come_back(self):
        from fake_server import KEY, FakeServer
        server = FakeServer()
        server.steps = [("completed", 100)]
        server.findings = server.findings + [{"id": "f3", "severity": "high", "name": "Other", "host": "evil.test", "status": "open"}]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.space.scope.exclude = []
        (self.home / ".config/valcon").mkdir(parents=True)
        (self.home / ".config/valcon/api-key").write_text(KEY + "\n")
        (self.home / ".config/valcon/api-key").chmod(0o600)
        r = core.Recon(self.space)
        argv, targets = r.cazo_command("example.com", server.url)
        with mock.patch.object(pathlib.Path, "home", return_value=self.home):
            record = self.space.run(1, argv, targets, 60)
        self.assertEqual(record["result"], "exit 0", self.space.output(1))
        self.assertEqual(r.take_cazo(1), 2)
        self.assertEqual({i["host"] for i in r.issues}, {"www.example.com", "dev.example.com"})
        bodies = [b for _, _, _, _, b in server.requests if b]
        self.assertEqual(bodies, [{"domain": "example.com", "scan_type": "full"}])
        sent = json.dumps([[p, q, b] for _, p, _, q, b in server.requests])
        self.assertNotIn("Acme", sent)
        r.to_report(next(i for i in r.issues if i["severity"] == "critical"), "Exposed file", "critical", "x", "y")


class Scripted:
    """Stands in for the model."""
    asked = []

    def wait(self):
        return self

    def chat(self, messages, tools=None, on_text=None, max_tokens=0):
        Scripted.asked.append((messages, tools))
        for part in ("What it means: ", "a file is public.\x1b[31m"):
            on_text(part)
        return "", []

    def stop(self):
        pass

    close = stop


class Window(Base):
    def spin(self, until, seconds=10):
        end = time.time() + seconds
        while time.time() < end and not until():
            app.processEvents()
            time.sleep(.01)
        self.assertTrue(until())

    def open(self, r):
        self.space.close()
        w = window.Window(self.space.folder, explain.Explainer(Scripted))
        w.show()
        self.addCleanup(w.close)
        self.addCleanup(lambda: (w.unsaved.clear(), setattr(w, "typing", None)))      # or closing it asks, and waits for an answer
        app.processEvents()
        return w

    def button(self, w, text):
        app.processEvents()
        return next(b for b in w.side.findChildren(QPushButton) if b.text() == text and b.isVisible())

    def texts(self, w, kind=QLabel):
        app.processEvents()
        return " | ".join(x.text() for x in w.side.findChildren(kind) if x.isVisible())

    def test_it_asks_before_it_connects(self):
        self.scan({"www.example.com": ["93.184.216.34"], "b.example.com": ["192.168.1.1"]})
        with mock.patch.object(window.QTimer, "singleShot") as later:   # a slow computer would be too late to look
            w = self.open(None)
        self.assertIn("Test these hosts?", self.texts(w))
        self.assertIn("private address", self.texts(w))
        self.assertNotIn("b.example.com", self.texts(w, QCheckBox))
        self.assertFalse(w.yes.isEnabled())       # a stray click cannot approve
        for call in later.call_args_list:
            call.args[-1]()
        self.spin(w.yes.isEnabled, 3)
        w.boxes["www.example.com"].setChecked(False)
        self.assertIn("host", w.yes.text())
        with mock.patch.object(w, "launch") as launch, mock.patch.object(window.shutil, "which", return_value="/usr/bin/x"):
            w.yes.click()
        stage, argv, targets = launch.call_args.args
        self.assertEqual(stage, PORTS)
        self.assertNotIn("www.example.com", targets)

    def test_nothing_is_tested_when_the_second_lookup_fails(self):
        self.scan()
        w = self.open(None)
        self.spin(w.yes.isEnabled, 3)
        with mock.patch.object(w, "launch") as launch, mock.patch.object(w, "tell") as tell, \
                mock.patch.object(window.shutil, "which", return_value=None):
            w.yes.click()
        launch.assert_not_called()
        self.assertIn("could not be looked up again", tell.call_args.args[1])
        self.assertNotIn("ports", w.recon.done)
        self.assertIn("Test these hosts?", self.texts(w))

    def test_a_full_disk_stops_the_scan_and_says_so(self):
        self.scan()
        w = self.open(None)
        full = OSError(28, "No space left on device")
        with mock.patch.object(w, "tell") as tell, mock.patch.object(window.shutil, "which", return_value="/usr/bin/x"):
            with mock.patch.object(w.space, "log", side_effect=full):
                w.follow([DNS, PORTS])
            self.assertEqual((w.runner, w.stage, w.queue), (None, None, []))
            self.assertIn("disk is full", tell.call_args.args[1])
            w.stage, w.runner = DNS, mock.Mock()
            w.source = self.home / "none"
            with mock.patch.object(w.space, "log", side_effect=full), mock.patch.object(w.recon, "save", side_effect=full):
                w.on_ended({"result": "exit 0"})
        self.assertEqual((w.runner, w.stage), (None, None))
        self.assertTrue(w.go.isEnabled())
        self.assertIn("could not be saved", " ".join(c.args[0] for c in tell.call_args_list))

    def test_text_from_a_scan_is_never_html(self):
        self.with_issue()
        w = self.open(None)
        w.pick_issue(1)
        self.assertIn("Exposed <b>.env</b> file", self.texts(w))
        for x in w.side.findChildren(QLabel):
            self.assertEqual(x.textFormat(), window.Qt.TextFormat.PlainText)

    def test_explaining_gives_the_model_facts_and_no_tools(self):
        self.with_issue()
        w = self.open(None)
        w.pick_issue(1)
        with mock.patch.object(explain, "available", return_value=None):
            w.explain(w.recon.issues[0])
        self.spin(lambda: "a file is public" in w.words.get(1, ""))
        self.spin(lambda: not w.explainer.isRunning())
        messages, tools = Scripted.asked[-1]
        self.assertIsNone(tools)
        self.assertIn("UNTRUSTED", messages[1]["content"])
        self.assertNotIn("Acme", json.dumps(messages))
        self.assertNotIn("\x1b", w.words[1])

    def test_confirming_and_reporting(self):
        self.with_issue()
        w = self.open(None)
        w.pick_issue(1)
        w.confirm(w.recon.issues[0])
        self.button(w, "Add it").click()
        self.assertEqual(len(w.space.findings()), 1)
        with mock.patch.object(w, "open_file") as opened:
            w.report_button.click()         # the check's text says "secrets", so someone has to look
            app.processEvents()
            next(b for b in w.side.findChildren(QCheckBox) if b.isVisible() and b.text() == "I checked this").setChecked(True)
            self.button(w, "Create PDF").click()
            opened.assert_called_once_with(w.space.folder / "report-1.pdf")
            self.assertTrue((w.space.folder / "report-1.pdf").read_bytes().startswith(b"%PDF"))
            self.assertIn("report-1.pdf is ready", self.texts(w))
            self.button(w, "Create it again").click()
            self.assertEqual((w.space.folder / "summary.txt").read_text(), "")      # the draft still follows the findings
            w.side.findChildren(QPlainTextEdit)[-1].setPlainText("My own words.")
            self.button(w, "Create it again").click()
        self.assertEqual(w.summary(), "My own words.")
        self.assertTrue((w.space.folder / "report-3.pdf").exists())

    def test_the_report_waits_until_someone_looked(self):
        self.with_issue()
        w = self.open(None)
        w.confirm(w.recon.issues[0])
        self.texts_of(w)["Proof"].setPlainText("sshpass -p Hunter25 ssh a")
        self.button(w, "Add it").click()
        tick = lambda: [b for b in w.side.findChildren(QCheckBox) if b.isVisible() and b.text() == "I checked this"]
        with mock.patch.object(w, "open_file") as opened:
            w.report_button.click()
            app.processEvents()
            self.assertIn("sshpass -p Hunter25 ssh a", [c.toPlainText() for c in w.side.findChildren(QPlainTextEdit)])
            self.assertFalse(self.button(w, "Create PDF").isEnabled())
            opened.assert_not_called()
            self.assertEqual(list(w.space.folder.glob("*.pdf")), [])
            tick()[0].setChecked(True)
            self.button(w, "Create PDF").click()
            opened.assert_called_once()
            self.assertEqual(tick(), [])
            w.report_button.click()         # nothing changed, so it doesn't ask again
            self.assertEqual(opened.call_count, 2)
            findings.put(w.space, 1, findings.every(w.space)[0] | {"proof": "sshpass -p ******** ssh a"})
            w.report_button.click()
            app.processEvents()
            self.assertEqual((opened.call_count, len(tick())), (2, 1))
            tick()[0].setChecked(True)
            self.button(w, "Create PDF").click()
            many = "\n".join(f"password {n}" for n in range(60))       # all are shown
            findings.put(w.space, 1, findings.every(w.space)[0] | {"proof": many})
            w.report_button.click()
            app.processEvents()
            self.assertIn(many, [c.toPlainText() for c in w.side.findChildren(QPlainTextEdit)])

    def test_the_report_waits_until_someone_saw_the_pictures(self):
        self.with_issue()
        w = self.open(None)
        shot = w.space.folder / "screenshots" / "a.png"
        shot.parent.mkdir(exist_ok=True)
        image = QImage(30, 20, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        image.save(str(shot))
        w.space.add_finding(findings.by_hand(w.space, {"title": "Open door", "severity": "low", "target": "www.example.com", "about": "x"}) | {"pictures": ["a.png"]})
        with mock.patch.object(w, "open_file") as opened:
            for color in ("red", "blue"):       # another picture with the same name counts as new
                image.fill(QColor(color))
                image.save(str(shot))
                opened.reset_mock()
                w.report_button.click()
                app.processEvents()
                opened.assert_not_called()
                self.button(w, "Look at a.png").click()
                app.processEvents()
                box = next(b for b in w.findChildren(QDialog) if b.windowTitle() == "a.png")
                self.assertEqual(box.findChild(QLabel).pixmap().size().toTuple(), (30, 20))
                box.close()
                app.processEvents()
                next(b for b in w.side.findChildren(QCheckBox) if b.isVisible() and b.text() == "I checked this").setChecked(True)
                self.button(w, "Create PDF").click()
                opened.assert_called_once()

    def texts_of(self, w):
        return {t.accessibleName(): t for t in w.side.findChildren(QPlainTextEdit) if t.accessibleName()}

    def fields(self, w):
        app.processEvents()
        return [x for x in w.side.findChildren(QLineEdit) if x.isVisible()]

    def test_a_finding_can_be_changed_and_taken_out(self):
        self.with_issue()
        w = self.open(None)
        w.confirm(w.recon.issues[0])
        self.assertEqual(self.texts_of(w)["What is wrong"].toPlainText(), "Secrets & keys.")
        self.assertEqual(self.texts_of(w)["Why it matters"].toPlainText(), "")     # only the tester can say that
        self.button(w, "Add it").click()
        w.pick_issue(1)
        self.button(w, "Change what the report says").click()
        self.texts_of(w)["Why it matters"].setPlainText("One.\nTwo.")
        next(b for b in w.side.findChildren(QCheckBox) if "Fixed" in b.text()).setChecked(True)
        self.button(w, "Save it").click()
        f = findings.every(w.space)[0]
        self.assertEqual((f["impact"], f["id"], bool(f["fixed"]), f["evidence"]), ("One.\nTwo.", 1, True, "https://www.example.com:443/.env"))
        w.edit(f)
        with mock.patch.object(window.ui, "ask", return_value=True):
            self.button(w, "Take it out of the report").click()
        self.assertEqual((w.space.findings(), w.recon.issues[0]["reported"]), ([], False))

    def test_text_that_is_not_saved_yet_is_not_lost(self):
        self.with_issue()
        w = self.open(None)
        w.edit()
        title, where = self.fields(w)[:2]
        title.setText("My own")
        w.pick("")                  # a click on something else
        w.show_report()
        self.assertEqual(list(w.unsaved), [0])
        w.edit()
        self.assertEqual(self.fields(w)[0].text(), "My own")
        with mock.patch.object(window.ui, "ask", return_value=False) as asked:
            w.go_back()
        asked.assert_called_once()
        self.assertIsNotNone(w.space)
        w.edit()
        title, where = self.fields(w)[:2]
        with mock.patch.object(w, "tell") as told:
            where.setText("other.test")
            self.button(w, "Add it").click()
        self.assertIn("not in the approved scope", told.call_args[0][1])
        where.setText("www.example.com")
        self.button(w, "Add it").click()
        self.assertEqual((w.unsaved, w.typing, w.space.findings()[0]["run"]), ({}, None, 0))
        w.edit()
        self.assertEqual(self.fields(w)[0].text(), "")

    def test_text_about_an_issue_that_a_new_scan_lacks_is_not_lost(self):
        self.with_issue()
        w = self.open(None)
        gone = dict(w.recon.issues[0])
        w.confirm(w.recon.issues[0])
        self.texts_of(w)["Why it matters"].setPlainText("Only here.")
        w.show_report()
        w.recon.issues.clear()
        for _ in range(2):          # looking at it twice loses nothing
            w.show_report()
            app.processEvents()
            next(r for r in w.side.findChildren(window.ReportRow) if r.isVisible() and "Exposed" in r.accessibleName()).click()
            self.assertEqual(self.texts_of(w)["Why it matters"].toPlainText(), "Only here.")
        self.button(w, "Add it").click()
        f = w.space.findings()[0]
        self.assertEqual((f["impact"], f["target"], w.unsaved), ("Only here.", "https://www.example.com:443/.env", {}))
        w.recon.add_issue({k: v for k, v in gone.items() if k not in ("id", "reported")})
        self.assertTrue(w.recon.issues[0]["reported"])

    def test_an_issue_that_arrives_while_its_text_is_open_is_confirmed(self):
        self.with_issue()
        w = self.open(None)
        gone = {k: v for k, v in w.recon.issues[0].items() if k not in ("id", "reported")}
        for shown, later, seen in (([], [], True), (["other"], [], True), ([], ["other"], True), ([], ["other"], False)):
            w.recon.issues.clear()
            w.recon.add_issue(gone | {"shown": []})
            w.confirm(w.recon.issues[0])
            self.texts_of(w)["Why it matters"].setPlainText("Only here.")
            w.show_report()
            w.recon.issues.clear()
            if shown:       # the issue is back, with other data
                w.recon.add_issue(gone | {"shown": shown})
            if seen:        # or the list was drawn before the new scan began
                w.show_report()
            app.processEvents()
            [r for r in w.side.findChildren(window.ReportRow) if "Not saved" in r.accessibleName()][-1].click()
            self.assertEqual(any(x.text() == gone["at"] for x in self.fields(w)), seen and not shown)      # the tester says where it is
            self.assertEqual(self.texts_of(w)["Why it matters"].toPlainText(), "Only here.")
            if not shown and not later:     # it arrives now
                w.recon.add_issue(gone)
            self.button(w, "Add it").click()
            if later:       # it arrives after that, with other data
                w.recon.add_issue(gone | {"shown": later})
            self.assertEqual(([i["reported"] for i in w.recon.issues], len(w.space.findings()), w.unsaved), ([True], 1, {}))
            w.recon.out_of_report(findings.put(w.space, findings.every(w.space)[0]["id"], None))

    def test_a_second_result_that_came_while_the_form_was_open_is_not_confirmed(self):
        self.with_issue()
        w = self.open(None)
        first = {k: v for k, v in w.recon.issues[0].items() if k not in ("id", "reported")}
        second = first | {"shown": ["another"]}
        w.confirm(w.recon.issues[0])
        self.texts_of(w)["Why it matters"].setPlainText("Only here.")
        w.recon.add_issue(second)
        w.recon.issues.clear()      # a new scan
        self.button(w, "Add it").click()
        w.recon.add_issue(second)
        self.assertEqual([i["reported"] for i in w.recon.issues], [False])
        w.recon.add_issue(first)
        self.assertEqual([i["reported"] for i in w.recon.issues], [False, True])

    def test_a_damaged_list_of_findings_is_reported_and_kept(self):
        self.with_issue()
        w = self.open(None)
        path = w.space.folder / "findings.json"
        first = {k: v for k, v in w.recon.issues[0].items() if k not in ("id", "reported")}
        for n, text in enumerate(("", '[{"title": "x"', "{}", '["x"]', '[{"title": "x"}]', "\0" * 40)):
            with self.subTest(text):
                path.write_text(text)
                w.report_button.click()
                self.assertIn(str(path), self.texts(w))
                w.pick_issue(1)
                w.recon.add_issue(first | {"shown": [f"another {n}"]})      # a scan goes on
                self.assertEqual(len(w.recon.issues), n + 2)
                w.confirm(w.recon.issues[0])
                with mock.patch.object(w, "tell") as told:
                    self.button(w, "Add it").click()
                self.assertIn("damaged", told.call_args[0][1])
                self.assertEqual(path.read_text(), text)
        w.unsaved, w.typing = {}, None

    def test_a_finding_from_a_large_scan_is_added_at_once(self):
        r = self.with_issue()
        path = next(self.space.runs_dir.glob("*.txt"))
        found = path.read_text()
        path.write_text("".join(json.dumps({"host": "www.example.com", "matched-at": f"https://www.example.com:443/{n}", "response": 'a "b" ' * 90}) + "\n" for n in range(8000)) + found)
        began = time.monotonic()
        r.to_report(r.issues[0], "Secrets", "high", "", "")
        self.assertLess(time.monotonic() - began, 1)
        self.assertEqual(self.space.findings()[0]["evidence"], "https://www.example.com:443/.env")

    def test_a_finding_that_is_too_long_stays_in_the_form(self):
        w = self.open(None)
        w.edit()
        title, where = self.fields(w)[:2]
        title.setText("My own")
        where.setText("www.example.com")
        self.texts_of(w)["Proof"].setPlainText("x" * 8500)
        with mock.patch.object(w, "tell") as told:
            self.button(w, "Add it").click()
        self.assertIn("8,500", told.call_args[0][1])
        self.assertEqual((w.space.findings(), len(self.texts_of(w)["Proof"].toPlainText())), ([], 8500))
        w.unsaved, w.typing = {}, None

    def test_a_report_without_confirmed_issues_asks_first(self):
        self.with_issue()
        w = self.open(None)
        with mock.patch.object(w, "open_file") as opened:
            w.report_button.click()
        opened.assert_not_called()
        self.assertFalse((w.space.folder / "report-1.pdf").exists())
        self.assertIn("not confirmed any issue", self.texts(w))

    def test_the_map_is_laid_out_when_a_client_opens_directly(self):
        self.with_issue()
        w = self.open(None)
        self.assertGreater(len(w.map.places), 1)
        self.assertEqual(w.map.now, w.map.places)

    def test_every_view_draws(self):
        r = self.with_issue()
        for i in range(300):                        # a large client
            name = f"h{i}.example.com"
            r.feed(NAMES, json.dumps({"host": name}))
            r.feed(DNS, json.dumps({"host": name, "a": ["93.184.216.34"]}))
        r.save()
        w = self.open(None)
        started = time.time()
        for i in range(3):
            w.views.choose(i)
            self.assertFalse(w.grab().isNull())
        self.assertLess(time.time() - started, 5)


if __name__ == "__main__":
    unittest.main()
