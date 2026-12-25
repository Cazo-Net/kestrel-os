#!/usr/bin/env python3
"""Checks of Valcon Recon that need no scanner and no network. Needs PySide6 and bubblewrap; needs no screen.

The CAZO EASM check runs only where the valcon command is installed, against a fake server on this machine.
"""
import ipaddress
import json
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

from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPlainTextEdit, QPushButton  # noqa: E402

from valcon_ai.engagement import Engagement  # noqa: E402
from valcon_ai.scope import ScopeError  # noqa: E402
from valcon_recon import explain, recon as core, report, settings, space as spaces, window  # noqa: E402

app = QApplication.instance() or QApplication([])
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


    @unittest.skipUnless(shutil.which("pdftotext"), "needs poppler-utils")
    def test_every_section_and_finding_is_whole_wherever_the_pages_end(self):
        r = self.with_issue()
        issue = r.issues[0]
        for n in range(12):
            r.to_report(issue, f"Finding number {n}", "high", f"Impact {n}. " * (3 + n * 5), f"Fix {n} ends here")
            path = report.make(self.space, r, "word " * (n * 23), settings.DEFAULTS)
            pages = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=True).stdout.split("\f")
            for part in ("Summary", "What to fix first", "Scope", "Findings", "Hosts", "What was run", "Limits"):
                self.assertEqual(sum(re.search(rf"^\s*{part}\s*$", p, re.M) is not None for p in pages), 1, (n, part))
            for i in range(n + 1):
                first = [k for k, p in enumerate(pages) if re.search(rf"\d\. Finding number {i}\b", p)]
                last = [k for k, p in enumerate(pages) if f"Fix {i} ends here" in p]
                self.assertEqual((len(first), first), (1, last), (n, i))

    def test_the_drafted_summary_has_only_what_the_records_hold(self):
        r = self.with_issue()
        self.assertIn("We did not confirm any findings.", report.draft(self.space, r))
        r.to_report(r.issues[0], "Secrets are public.", "high", "", "")
        r.add_issue({**r.issues[0], "title": "Unconfirmed thing", "at": "x"})
        words = report.draft(self.space, r)
        for part in ("Acme Ltd", "We tested 1 host for", "We confirmed 1 finding: 1 high.", "Secrets are public (www.example.com:443)."):
            self.assertIn(part, words)
        self.assertNotIn("Unconfirmed", words)
        del r.done["checks"]
        self.assertIn("Checks: not run", report.body(self.space, r, "", settings.DEFAULTS))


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


class Screen(Base):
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
        app.processEvents()
        return w

    def button(self, w, text):
        app.processEvents()
        return next(b for b in w.side.findChildren(QPushButton) if b.text() == text and b.isVisible())

    def texts(self, w, kind=QLabel):
        app.processEvents()
        return " | ".join(x.text() for x in w.side.findChildren(kind) if x.isVisible())


class Window(Screen):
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
            w.report_button.click()         # one click, with nothing typed
            opened.assert_called_once_with(w.space.folder / "report-1.pdf")
            self.assertTrue((w.space.folder / "report-1.pdf").read_bytes().startswith(b"%PDF"))
            self.assertIn("report-1.pdf is ready", self.texts(w))
            self.button(w, "Create it again").click()
            self.assertEqual((w.space.folder / "summary.txt").read_text(), "")      # the draft still follows the findings
            w.side.findChildren(QPlainTextEdit)[-1].setPlainText("My own words.")
            self.button(w, "Create it again").click()
        self.assertEqual(w.summary(), "My own words.")
        self.assertTrue((w.space.folder / "report-3.pdf").exists())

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


class Counted(list):
    looks = 0       # how often somebody went through all of it

    def __iter__(self):
        self.looks += 1
        return super().__iter__()


class Large(Screen):
    """A company with thousands of hosts. These count the work, because how long it takes differs between computers."""

    def company(self, count=1500, issues=0):
        """A finished scan of that many hosts, each with an address of its own and one web server."""
        r = self.scan({f"h{i}.example.com": [f"9.0.{i // 250}.{i % 250 + 1}"] for i in range(count)})
        r.approve(set(r.hosts), "quick", "100")
        for i in range(count):
            r.feed(PORTS, json.dumps({"host": f"h{i}.example.com", "ip": f"9.0.{i // 250}.{i % 250 + 1}", "port": 443}))
        for i in range(issues):
            r.feed(CHECKS, self.issue(i))
        for s in core.STAGES:
            r.finish(s, "done")
        return r

    def issue(self, i):
        return json.dumps({"template-id": "t", "host": f"h{i}.example.com", "port": "443", "matched-at": f"https://h{i}.example.com/",
                           "info": {"name": "Something", "severity": "low"}})

    def output(self, w, lines):
        """Let the window believe that a tool runs and has printed this."""
        w.runner, w.stage = mock.Mock(), CHECKS
        w.source, w.rest, w.offset = self.space.runs_dir / "009-nuclei.txt", b"", 0
        w.source.write_text("\n".join(lines))
        self.addCleanup(setattr, w, "runner", None)

    def test_scanners_are_held_to_thousands_of_addresses(self):
        # naabu, httpx and nuclei read 4096 lines of the hosts file. They would ask DNS for the names after them, and go wherever it says.
        count = 5000
        r = core.Recon(self.space)
        r.begin()
        for i in range(count):
            r.add_host(f"h{i}.example.com").update(state="live", chosen=True, addresses=[f"9.0.{i // 250}.{i % 250 + 1}", f"2606:2800::{i + 1:x}"])
        _, targets = r.command(PORTS)
        record = self.space.run(1, ["cat", "/etc/hosts", spaces.TARGETS], targets, 60)
        self.assertEqual((record["result"], record["targets"]), ("exit 0", targets))
        seen, tested = {}, []
        for part in self.space.output(1).split("127.0.0.1 localhost\n")[1:]:
            lines = part.splitlines()
            pins = [text.split() for text in lines if " " in text]
            self.assertLess(len(pins) + 1, 4096)
            seen |= {name: [a for a, n in pins if n == name] for name in {n for _, n in pins[:3]}}
            here = [text for text in lines if " " not in text]
            self.assertLessEqual({t for t in here if t.startswith("h")}, {n for _, n in pins})
            tested += here
        self.assertEqual(sorted(tested), sorted(targets))
        self.assertTrue(all(found == r.hosts[name]["addresses"] for name, found in seen.items() if name != "localhost"))

    def test_a_part_that_fails_makes_the_run_fail(self):
        self.space.pins = {f"h{i}.example.com": [f"9.0.{i // 250}.{i % 250 + 1}"] for i in range(5000)}
        code = f"import sys; first = 'h0.example.com' in open({spaces.TARGETS!r}).read().split(); print(first); sys.exit(3 * first)"
        self.assertEqual(self.space.run(1, ["python3", "-c", code], list(self.space.pins), 60)["result"], "exit 3")
        self.assertEqual(self.space.output(1).split(), ["True", "False"])

    def test_the_scope_is_not_read_again_for_each_name(self):
        scope = self.space.scope
        with mock.patch.object(ipaddress, "ip_network", wraps=ipaddress.ip_network) as read:
            for i in range(500):
                scope.check(f"new{i}.example.com")
        self.assertLess(read.call_count, 600)       # once for each name, and at most once for each entry

    def test_a_port_does_not_go_through_all_hosts(self):
        r = self.company(50)

        class Hosts(dict):
            looks = 0

            def items(self):
                Hosts.looks += 1
                return super().items()
        r.hosts = Hosts(r.hosts)
        for i in range(50):
            self.assertEqual(r.feed(PORTS, json.dumps({"host": f"h{i}.example.com", "ip": f"9.0.0.{i + 1}", "port": 80})), [f"h{i}.example.com"])
        self.assertLess(Hosts.looks, 3)
        r.feed(DNS, json.dumps({"host": "h1.example.com", "a": ["9.0.0.1"]}))       # an address that changes is noticed
        self.assertEqual(r.feed(PORTS, json.dumps({"host": "h0.example.com", "ip": "9.0.0.1", "port": 8080})), ["h0.example.com", "h1.example.com"])

    def test_a_host_does_not_go_through_all_issues(self):
        r = self.company(200, issues=100)
        r.issues = Counted(r.issues)
        for i in range(200):
            r.feed(CHECKS, self.issue(i))
            self.assertEqual(r.severity(f"h{i}.example.com"), "low")
        self.assertEqual(len(r.issues), 200)
        self.assertLess(r.issues.looks, 5)

    def test_the_scan_before_is_read_once(self):
        r = self.company(20)
        r.started = "2026-12-01T10:00:00+01:00"
        r.save()
        r.begin()
        r.done["dns"] = "done"
        with mock.patch.object(core.json, "loads", wraps=json.loads) as read:
            for _ in range(5):
                self.assertEqual(r.news()[1], "2026-12-01")
        self.assertEqual(read.call_count, 1)

    def test_long_output_is_read_in_parts(self):
        self.company()
        w = self.open(None)
        self.output(w, [self.issue(i) for i in range(1500)])
        w.advance = mock.Mock()
        with mock.patch.object(window, "PART", 5000), mock.patch.object(window, "MOMENT", 0):
            self.assertFalse(w.read())
            self.assertLess(len(w.recon.issues), 100)       # the window can look after the user now
            w.on_ended({"result": "exit 0"})
            w.advance.assert_not_called()
            self.spin(lambda: w.advance.called)
        self.assertEqual((len(w.recon.issues), w.recon.done["checks"]), (1500, "done"))

    def test_a_slow_refresh_leaves_time_for_the_user(self):
        self.company(20)
        w = self.open(None)
        self.output(w, [self.issue(1), ""])
        with mock.patch.object(w, "refresh", side_effect=lambda *_: time.sleep(.1)) as shown:
            w.read()
            with open(w.source, "a") as f:
                f.write(self.issue(2) + "\n")
            w.read()
            self.assertEqual(shown.call_count, 1)
            w.again = 0     # later, without anything new
            w.read()
            self.assertEqual(shown.call_count, 2)

    def test_the_reason_of_a_failure_is_at_the_end_of_a_long_output(self):
        self.company(1)
        w = self.open(None)
        self.output(w, [self.issue(1)] * 20000 + ["[FTL] it broke", self.issue(2)])
        with mock.patch.object(window, "clean", wraps=window.clean) as cleaned:
            self.assertEqual(w.reason(), "[FTL] it broke")
        self.assertLessEqual(len(cleaned.call_args_list[0].args[0]), 1 << 20)

    def test_tables_work_out_only_what_is_on_screen(self):
        self.company(issues=500)
        w = self.open(None)
        w.views.choose(1)
        rows = w.hosts.model()
        with mock.patch.object(rows, "texts", wraps=rows.texts) as made:
            w.refresh()
            self.assertFalse(w.grab().isNull())
        self.assertLess(len({call.args[0][0] for call in made.call_args_list}), 200)
        self.assertEqual(rows.rowCount(), len(w.recon.hosts))
        w.hosts.selectRow(1400)
        self.assertEqual(w.picked, ("host", rows.index(1400, 0).data()))
        w.issues.selectRow(300)
        self.assertEqual(w.picked[0], "issue")
        w.recon.clear()     # a scan that starts again, before the table is filled anew
        self.assertEqual(rows.index(0, 1).data(), "Can be tested")

    def test_the_map_draws_only_what_can_be_seen(self):
        self.company(issues=50)
        w = self.open(None)
        w.map.redraw()
        with mock.patch.object(w.map, "draw_host", wraps=w.map.draw_host) as host, mock.patch.object(w.map, "draw_link") as link:
            w.grab()
            self.assertEqual((host.call_count, link.call_count), (0, 0))        # each is smaller than a pixel
            self.assertGreaterEqual(len(w.map.dots), 1500)
            w.map.zoom, w.map.shift = 1., window.QPointF(0, -w.map.reach)
            w.map.redraw()
            w.grab()
            self.assertTrue(0 < host.call_count < 100, host.call_count)
        w.map.refresh([n for n in w.recon.hosts])
        self.assertLessEqual(len(w.map.busy), 400)
        self.assertEqual(w.map.now, w.map.places)       # and none of them glide

    def test_a_map_of_many_single_addresses_draws(self):
        r = self.scan()
        for i in range(500):
            r.hosts[f"9.0.{i // 250}.{i % 250 + 1}"] = {"state": "live", "addresses": [], "ports": {}, "chosen": True}
        r.save()
        self.assertFalse(self.open(None).grab().isNull())


if __name__ == "__main__":
    unittest.main()
