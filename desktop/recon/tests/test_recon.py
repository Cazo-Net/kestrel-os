#!/usr/bin/env python3
"""Checks of Nazron that need no scanner and no network. Needs PySide6 and bubblewrap; needs no screen.

The CAZO EASM check runs only where the valcon command is installed, against a fake server on this machine.
"""
import ipaddress
import datetime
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

from valcon_ai import program  # noqa: E402
from valcon_ai.engagement import Engagement  # noqa: E402
from valcon_ai.scope import ScopeError  # noqa: E402
from valcon_recon import drafts, explain, findings, look, recon as core, report, settings, space as spaces, window  # noqa: E402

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
        r.feed(core.AGAIN, json.dumps({"host": "gone.example.com", "status_code": "NXDOMAIN"}))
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

    def test_issues_of_an_ipv6_address_are_kept(self):
        self.targets = ["2001:db8::/126", "198.51.100.1"]
        self.space = self.make("six")
        r = self.scan({})
        r.approve(set(r.hosts), "quick", "100")
        for address in ("2001:db8::1", "198.51.100.1"):
            r.feed(PORTS, json.dumps({"ip": address, "port": 80}))
        for host in ("2001:db8::1", "[2001:db8::1]:80", "http://[2001:db8::1]:80", "198.51.100.1", "198.51.100.1:80", "2001:db9::1"):     # nuclei writes the first
            r.feed(CHECKS, json.dumps({"template-id": "env-file", "host": host, "port": "80", "matched-at": f"{host} .env", "info": {"name": "Exposed file", "severity": "high"}}))
        self.assertEqual([i["host"] for i in r.issues], ["2001:db8::1"] * 3 + ["198.51.100.1"] * 2)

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
            with mock.patch.object(core, "elsewhere", lambda: ["-eid", "others"]):
                argv, _ = r.command(CHECKS)
            for tag in ("dos", "intrusive", "instrusive", "default-login", "bruteforce"):
                self.assertIn(tag, argv[argv.index("-etags") + 1].split(","))
            self.assertIn(program.LEFT_OUT, argv)                          # checks that change something
            for flag in ("-ni", "-dr"):
                self.assertIn(flag, argv)
            self.assertIn("others", argv)       # checks that contact another company

    def test_quick_checks_look_for_services_without_a_login(self):
        r = self.with_issue()
        r.depth = "quick"
        argv, _ = r.command(CHECKS)
        chosen = argv[argv.index("-tc") + 1]
        for check in ("elasticsearch", "memcached-stats", "unauth-mqtt-broker", "jenkins-script"):
            self.assertIn(f"'{check}'", chosen)
        self.assertFalse({"-severity", "-tags", "-id"} & set(argv))      # nuclei wants all of them to fit at once
        self.assertEqual(argv[argv.index("-etags") + 1], program.NEVER)

    def test_a_service_that_the_scan_can_not_name_gets_a_hint(self):
        self.assertEqual(core.usual("9042", {}), "Cassandra")
        self.assertEqual(core.usual("9200", {"service": "http", "status": 200, "title": "", "product": "", "tech": []}), "Elasticsearch")
        for known in ({"service": "ssh"}, {"service": "http", "title": "Shop"}, {"service": "http", "product": "nginx"}):
            self.assertIsNone(core.usual("9200", known))
        self.assertIsNone(core.usual("12345", {}))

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
        self.assertIn("-pr http2", " ".join(r.command(WEB)[0]))      # or a server that speaks only that is not found
        for port, scheme in ((80, "http"), (443, "https")):
            r.feed(WEB, json.dumps({"input": f"www.example.com:{port}", "scheme": scheme, "status_code": 200, "title": "Home"}))
        self.assertEqual(r.hosts["www.example.com"]["ports"]["443"]["service"], "https")
        argv, targets = r.command(SERVICES)
        self.assertEqual((argv, targets), (["fingerprintx", "-l", core.TARGETS, "--json"], ["www.example.com:22"]))
        self.assertEqual(r.command(CHECKS)[1], ["http://www.example.com:80", "https://www.example.com:443", "www.example.com:22"])

    def test_the_answer_of_another_port_is_not_taken_for_this_one(self):
        r = self.scan()
        r.approve({"www.example.com"}, "quick", "100")
        for port in (80, 443):
            r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": port}))
            r.feed(WEB, json.dumps({"input": f"www.example.com:{port}", "port": "80", "url": "http://www.example.com:80", "scheme": "http", "status_code": 200, "title": "Home"}))
        self.assertEqual(r.command(SERVICES)[1], ["www.example.com:443"])      # httpx asks port 80 when 443 speaks no TLS, such as SSH
        self.assertEqual(r.command(CHECKS)[1], ["http://www.example.com:80", "www.example.com:443"])

    def led(self, *locations, front="http://www.example.com:80"):
        """What is asked for when a front page leads to these places, one after the other."""
        r = self.scan({"www.example.com": ["93.184.216.34"], "sso.example.com": ["93.184.216.35"], "moved.example.com": ["198.51.100.4"]})
        r.approve({"www.example.com", "sso.example.com"}, "quick", "100")
        for name, ip in (("www.example.com", "93.184.216.34"), ("sso.example.com", "93.184.216.35")):
            for port, scheme in ((80, "http"), (443, "https")):
                r.feed(PORTS, json.dumps({"host": name, "ip": ip, "port": port}))
                where = f"{scheme}://{name}:{port}"
                r.feed(WEB, json.dumps({"input": f"{name}:{port}", "scheme": scheme, "status_code": 302 if where == front else 200,
                                        **({"location": locations[0]} if where == front else {})}))
        r.finish(WEB, "done")
        asked = []
        for location in (*locations[1:], ""):
            argv, targets = r.command(core.BEHIND)
            self.assertFalse({"-fr", "-fhr", "-follow-redirects"} & set(argv))
            asked += targets
            for page in targets:
                r.feed(core.BEHIND, json.dumps({"input": page, "scheme": "http", "status_code": 200, "title": "Login", **({"location": location} if location else {})}))
            r.finish(core.BEHIND, "done" if targets else "nothing to do")
        return r, asked

    def test_a_page_behind_a_redirect_is_checked(self):
        for locations, pages in ((["/login"], ["http://www.example.com:80/login"]), (["login?next=/#top"], ["http://www.example.com:80/login?next=/"]),
                                 (["/app", "/app/"], ["http://www.example.com:80/app", "http://www.example.com:80/app/"]),
                                 (["https://sso.example.com/start"], ["https://sso.example.com:443/start"])):
            with self.subTest(locations):
                r, asked = self.led(*locations)
                self.assertEqual(asked, pages)
                with mock.patch.object(core, "looks_behind", lambda: ["panel"]):
                    argv, targets = r.command(core.PAGES)
                self.assertEqual((argv[argv.index("-id") + 1], targets), ("panel", pages[-1:]))
                self.assertIn("-dr", argv)
                r.feed(core.PAGES, json.dumps({"template-id": "panel", "host": "www.example.com", "port": "80", "matched-at": pages[-1], "info": {"name": "Panel", "severity": "medium"}}))
                self.assertEqual([i["at"] for i in r.issues], pages[-1:])

    def test_a_redirect_never_leads_out_of_what_was_checked(self):
        """Not to another company, an excluded address, a port that the scan did not find, or the other kind of web server on a port."""
        for location in ("https://evil.test/login", "//evil.test/login", "http://www.example.com@evil.test/login", "http://198.51.100.4/login", "http://moved.example.com/login",
                         "http://payroll.example.com/", "http://unseen.example.com/login", "http://www.example.com:8080/login", "https://www.example.com:80/login",
                         "/", "", "javascript:alert(1)", "http://[/login", "/a b", "http://www.example.com:99999/x"):
            with self.subTest(location):
                r, asked = self.led(location)
                self.assertEqual(asked, [])
                self.assertEqual(r.command(core.PAGES)[1], [])
        r, asked = self.led("/a", "https://evil.test/b", "/c")      # nor in a second step
        self.assertEqual(asked, ["http://www.example.com:80/a"])

    def test_a_host_that_is_excluded_after_a_redirect_is_left_out(self):
        r, _ = self.led("https://sso.example.com/start")
        path = self.space.folder / "scope.toml"
        path.write_text(path.read_text().replace("exclude = [", 'exclude = ["93.184.216.35", '))
        self.space.reload_scope()
        self.assertEqual(r.command(core.PAGES)[1], [])

    def test_services_on_an_ipv6_address_are_named(self):
        """fingerprintx passes over such an address without a word, so it gets a name that only the scan's hosts file knows."""
        self.exclude, self.targets = [], ["2001:db8::/126"]
        self.space = self.make("six")
        r = self.scan({})
        r.approve(set(r.hosts), "quick", "100")
        r.feed(PORTS, json.dumps({"ip": "2001:db8::1", "port": 22}))
        _, targets = r.command(SERVICES)
        name = "2001-0db8-0000-0000-0000-0000-0000-0001.ipv6.invalid"
        self.assertEqual((targets, self.space.pins[name]), ([f"{name}:22"], ["2001:db8::1"]))
        r.feed(SERVICES, json.dumps({"host": name, "ip": "2001:db8::1", "port": 22, "protocol": "ssh"}))
        self.assertEqual(r.hosts["2001:db8::1"]["ports"]["22"]["service"], "ssh")
        self.assertEqual(r.command(CHECKS)[1], ["[2001:db8::1]:22"])

    def two_kinds(self):
        """A name with an IPv4 and an IPv6 address: port 22 is open at both, 5432 only at the first and 6379 only at the second."""
        r = self.scan({})
        r.feed(NAMES, json.dumps({"host": "www.example.com", "sources": ["crtsh"]}))
        r.feed(DNS, json.dumps({"host": "www.example.com", "a": ["93.184.216.34"], "aaaa": ["2606:2800:220:1::34"]}))
        r.approve({"www.example.com"}, "quick", "100")
        for address, port in (("93.184.216.34", 22), ("2606:2800:220:1::34", 22), ("93.184.216.34", 5432), ("2606:2800:220:1::34", 6379)):
            r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": address, "port": port}))
        return r, "93-184-216-34.ipv4.invalid", "2606-2800-0220-0001-0000-0000-0000-0034.ipv6.invalid"

    def test_a_service_is_asked_at_the_address_where_its_port_is_open(self):
        """fingerprintx tries one address of a name, and says nothing if the port is closed there. Which one depends on the tester's network."""
        r, four, six = self.two_kinds()
        _, targets = r.command(SERVICES)
        self.assertEqual(targets, ["www.example.com:22", f"{four}:5432", f"{six}:6379"])
        self.assertEqual((self.space.pins[four], self.space.pins[six]), (["93.184.216.34"], ["2606:2800:220:1::34"]))
        r.feed(SERVICES, json.dumps({"host": six, "ip": "2606:2800:220:1::34", "port": 6379, "protocol": "redis"}))
        r.feed(SERVICES, json.dumps({"host": four, "ip": "93.184.216.34", "port": 5432, "protocol": "postgres"}))
        r.feed(SERVICES, f"gave up on {six}:6379")
        ports = r.hosts["www.example.com"]["ports"]
        self.assertEqual((ports["6379"]["service"], ports["5432"]["service"], r.slow), ("redis", "postgres", ["www.example.com:6379"]))
        self.assertEqual(r.command(CHECKS)[1], ["www.example.com:22", "www.example.com:5432", "www.example.com:6379"])

    def test_a_service_is_not_asked_at_an_address_that_the_name_lost_or_that_is_excluded(self):
        r, four, six = self.two_kinds()
        r.feed(DNS, json.dumps({"host": "www.example.com", "a": ["93.184.216.34"]}))
        r.approve({"www.example.com"}, "quick", "100")
        self.assertEqual(r.command(SERVICES)[1], ["www.example.com:22", "www.example.com:5432", "www.example.com:6379"])
        self.assertEqual(list(self.space.pins), ["www.example.com"])
        r, four, six = self.two_kinds()
        path = self.space.folder / "scope.toml"
        path.write_text(path.read_text().replace("exclude = [", 'exclude = ["2606:2800:220:1::34", '))
        self.space.reload_scope()
        self.assertEqual((r.command(SERVICES)[1], self.space.pins), ([], {}))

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

    def test_every_part_of_a_check_that_matched_is_kept(self):
        r = self.with_issue()
        found = {"template-id": "headers", "host": "www.example.com", "port": "443", "matched-at": "https://www.example.com", "info": {"name": "Missing headers", "severity": "info"}}
        for name in ("x-frame-options", "content-security-policy", "x-frame-options"):
            r.feed(CHECKS, json.dumps(found | {"matcher-name": name}))
        self.assertEqual([i["check"] for i in r.issues], ["env-file", "headers"])       # one weakness, not one for each header
        self.assertEqual(r.issues[1]["matched"], ["x-frame-options", "content-security-policy"])
        self.assertEqual(r.issues[1]["shown"], [])      # this tells it apart in the next scan, so it stays
        self.assertEqual(drafts.from_issue(r.issues[1]).evidence, "x-frame-options\ncontent-security-policy")
        self.assertIn("Shown: content-security-policy", explain.question(r.issues[1], "https"))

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

    def test_a_scan_that_was_cut_off_still_gives_a_report_that_says_so(self):
        r = self.with_issue()
        path = sorted(self.space.runs_dir.glob("[0-9]*-*.json"))[-1]
        record = json.loads(path.read_text())
        del record["ended"]     # the computer went off during this run
        path.write_text(json.dumps(record | {"result": "not finished"}))
        self.assertIn(report.day(datetime.date.today()), report.period(self.space, r))
        text = report.body(self.space, r, "", settings.DEFAULTS)
        self.assertIn("not finished", text)
        self.assertRegex(text, r"www\.example\.com</td><td[^>]*>Tested</td>")
        r.done["ports"] = "stopped"
        text = report.body(self.space, r, "", settings.DEFAULTS)
        self.assertRegex(text, r"www\.example\.com</td><td[^>]*>Tested in part</td>")
        self.assertIn("Ports: stopped", text)
        self.assertIn("We tested 1 host in part for", report.draft(self.space, r))
        del r.done["ports"]
        self.assertIn("Not tested", report.body(self.space, r, "", settings.DEFAULTS))

    def test_the_report_names_what_the_scan_left_out(self):
        r = self.with_issue()
        r.hosts["www.example.com"]["many"] = True
        r.hosts["silent.example.com"] = dict(r.hosts["www.example.com"], state="unknown", chosen=False, ports={}, many=False)
        text = report.body(self.space, r, "", settings.DEFAULTS)
        for part in ("Not complete", "DNS: no answer for 2 names", "silent.example.com</td>", "443 and more"):
            self.assertIn(part, text)
        r.hosts["www.example.com"]["far"] = True     # only an IPv6 address, and this computer has none
        text = report.body(self.space, r, "", settings.DEFAULTS)
        self.assertRegex(text, r"www\.example\.com</td><td[^>]*>Not tested: no way to it</td><td[^>]*></td>")
        self.assertIn("We tested 0 hosts for", report.draft(self.space, r))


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
        self.assertIn("100 most common TCP ports were tried.", text)     # a scan from before the ports of databases were added
        r.approve({"www.example.com"}, "full", "1000")
        self.assertIn("1,000 most common TCP ports were tried, and those of common databases", report.body(self.space, r, "", settings.DEFAULTS))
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
                     "+---+---+\n| user | password |\n+---+---+\n" + "| a | b |\n" * 9 + "| admin | Hu |", "user,password\n" + "a,b\n" * 9 + "admin,Hu", "USER   PASSWORD\n" + "a   b\n" * 9 + "admin  Hu", "The password is:\n\n\nHu",
                     "email:password\n" + "a@b.test:c\n" * 9 + "d:Hu", "Table: passwords\n[9 entries]\n+--+--+\n| id | value |\n+--+--+\n" + "| 1 | a |\n" * 9 + "| 2 | Hu |", "Table: passwords\n\n+--+--+\n| id | value |\n+--+--+\n" + "| 1 | a |\n" * 9 + "| 2 | Hu |",
                     "Passwords found\n" + "a\n" * 9 + "Hu", '"passwords": [\n' + '"a",\n' * 9 + '"Hu"]', "<th>Password</th>\n" + "<tr><td>a</td></tr>\n" * 9 + "<td>Hu</td>", "USER PASSWORD\n" + "a b\n" * 9 + "c Hu",
                     "passwords: [\n\n" + '"a#b",\n\n' * 9 + '"Hu"\n\n]', "<th>Password</th>\n\n" + "<tr><td>a</td></tr>\n\n" * 9 + "<tr><td>Hu</td></tr>", "Passwords\n\n" + "a!b\n\n" * 9 + "Hu",
                     "SCRAM-SHA-256$4096:Hu", "{SSHA}Hu", "{crypt}Hu", "github_pat_11ABCDEFG Hu", "glpat-abcdef Hu", "sk-proj-abc Hu", "rk_live_abc Hu", "npm_abc Hu", "https://hooks.slack.com/services/T0/B0/Hu", "x 9fKq2LmZ8Rt4Vw7Yp3Ns Hu"):
            with self.subTest(text):
                self.assertIn("Hu", "\n".join(drafts.to_look_at(text)))
        for text in ("The server shows its version, Apache 2.4.49.", "Anyone who passes by can bypass the check.", "GET /passage HTTP/1.1", "nmap -p 443 a.test", "Update to version 2. Then test again.", "https://a.test:8443/x?id=1", "PWN"):
            self.assertEqual(drafts.to_look_at(text), [], text)
        self.assertEqual(drafts.to_look_at("a\npassword\nb\nc"), ["password", "b", "c"])
        self.assertEqual(drafts.to_look_at("password\na\nb\nc\nd\n\ne"), ["password", "a", "b", "c", "d"])
        self.assertEqual(drafts.to_look_at("password\na password:\n\nb"), ["password", "a password:", "b"])
        began = time.monotonic()
        for text in ("github_pat_" + "a1" * 20, "glpat-" + "a1" * 10, "sk-proj-" + "a1-" * 10, "rk_live_" + "a1" * 10, "npm_" + "a1" * 18, "https://hooks.slack.com/services/T01/B01/abcdef12"):
            self.assertNotIn("a1", drafts.mask(text))
            self.assertEqual(drafts.held(text), ["an access key"])
        for text in ("SCRAM-SHA-256$4096:c2FsdHNhbHQ=$c3RvcmVk:c2VydmVy", "{SSHA}c2FsdHNhbHRzYWx0", "$6$salt$abcdefghijkl", "$2b$12$abcdefghijklmnop"):
            self.assertEqual((drafts.held(text), drafts.mask(text)), (["a password hash"], "********"))
        for text in ("5f4dcc3b5aa765d61d8327deb882cf99", "admin:500:aad3b435b51404eeaad3b435b51404ee:8846f7eaee8fb117ad06bdd830b7586c:::"):       # it can also be something else, so it only warns
            self.assertEqual((drafts.held(text), drafts.mask(text)), (["what can be a password hash"], text))
        self.assertEqual(drafts.to_look_at("a\nbackground: url(data:image/png;base64," + "aA1/" * 900 + ")\nb"), [])
        for part in ("password\n\n", "password\n\na\n\n", "a1", "password,\n", "\n", "|\n", "a", "a:", ":", "@", "//", "&amp;", "%25", "key ", "x:y"):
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
class Trouble(Base):
    """A scan that goes wrong must not look like one that found nothing."""

    def tested(self):
        """A scan whose second half has begun, with one web server."""
        r = self.scan()
        r.approve({"www.example.com"}, "quick", "100")
        r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": 80}))
        r.feed(WEB, json.dumps({"input": "www.example.com:80", "scheme": "http", "status_code": 200}))
        r.command(CHECKS)
        return r

    def test_a_host_that_is_out_of_reach_after_the_port_scan_is_told(self):
        def scanned(*errors):
            r = self.scan()
            r.approve({"www.example.com"}, "quick", "100")
            for port in range(80, 80 + len(errors)):
                r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": port}))
            r.finish(PORTS, "done")
            self.assertIn("-probe", r.command(WEB)[0])
            for port, error in enumerate(errors, 80):       # what httpx 1.13.1 prints
                r.feed(WEB, json.dumps({"input": f"www.example.com:{port}", "url": f"http://www.example.com:{port}", "failed": True, "error": error, "status_code": 0}))
            r.finish(WEB, "done")
            self.assertFalse(any("url" in p for p in r.hosts["www.example.com"]["ports"].values()))
            return [r.done[k] for k in ("ports", "web")]
        timeout, silent = '443 chain="i/o timeout" (Client.Timeout exceeded while awaiting headers)', "context deadline exceeded (Client.Timeout exceeded while awaiting headers)"
        for said in scanned(timeout, '81 chain="no route to host"'):
            self.assertRegex(said, "could no longer be reached.*: www.example.com$")
        for errors in ((timeout, silent), (silent,), ("EOF",), ('25 chain="connection refused"',)):
            self.assertEqual(scanned(*errors), ["done", "done"])

    def test_dns_that_does_not_answer_is_not_a_host_that_is_gone(self):
        r = self.scan()
        for host, code in (("broken", "SERVFAIL"), ("refused", "REFUSED"), ("away", "NXDOMAIN"), ("empty", "NOERROR"), ("silent", "")):
            r.feed(NAMES, json.dumps({"host": host + ".example.com"}))
            if code:        # dnsx says nothing about a name when the server did not answer
                r.feed(DNS, json.dumps({"host": host + ".example.com", "status_code": code}))
        r.finish(DNS, "done")
        self.assertEqual({n.split(".")[0]: h["state"] for n, h in r.hosts.items() if n.count(".") == 2 and not n[0].isdigit()},
                         {"www": "live", "broken": "unknown", "refused": "unknown", "away": "gone", "empty": "gone", "silent": "unknown"})
        self.assertEqual(r.done["dns"], "done")
        self.assertIn(("DNS", "no answer for 4 names"), r.unfinished())     # and example.com itself

    def test_dns_that_is_down_is_a_failure(self):
        r = core.Recon(self.space)
        r.begin()
        r.finish(DNS, "done")
        self.assertEqual(r.done["dns"], core.NO_ANSWER)
        r = self.scan()
        r.approve({"www.example.com"}, "quick", "100")
        r.feed(core.AGAIN, json.dumps({"host": "www.example.com", "status_code": "SERVFAIL"}))
        r.finish(core.AGAIN, "done")
        self.assertEqual(r.done["again"], core.NO_ANSWER)
        self.assertEqual(r.hosts["www.example.com"]["state"], "live")       # so that it can be tried again

    def test_a_name_without_an_answer_after_the_approval_is_not_tested(self):
        r = self.scan({"a.example.com": ["93.184.216.34"], "b.example.com": ["93.184.216.35"]})
        r.approve({"a.example.com", "b.example.com"}, "quick", "100")
        r.feed(core.AGAIN, json.dumps({"host": "a.example.com", "a": ["93.184.216.34"]}))
        r.finish(core.AGAIN, "done")
        self.assertEqual(r.command(PORTS)[1], ["a.example.com"])
        self.assertEqual(r.hosts["b.example.com"]["state"], "unknown")

    def test_checks_that_gave_up_on_a_server_are_not_done(self):
        r = self.tested()
        for where in ("www.example.com:80", "www.example.com:80", "www.example.com:22", "evil.test:80"):
            r.feed(CHECKS, f"[INF] Skipped {where} from target list as found unresponsive 30 times")
        r.finish(CHECKS, "done")
        self.assertEqual(r.done["checks"], "not every check ran, because these stopped answering: www.example.com:80")
        self.assertNotIn("-silent", r.command(CHECKS)[0])       # it would hide that line

    def test_a_server_that_slowed_the_checks_is_named(self):
        r = self.tested()
        refused = {"template-id": "valcon-blocked", "host": "www.example.com", "port": "80", "matched-at": "http://www.example.com:80/.env",
                   "info": {"name": "The server slowed or blocked the scan", "severity": "high"}}
        for host in ("www.example.com", "www.example.com", "evil.test"):
            r.feed(CHECKS, json.dumps(refused | {"host": host}))
        r.finish(CHECKS, "done")
        self.assertEqual(r.issues, [])      # it is no weakness
        self.assertEqual(r.done["checks"], "these servers slowed or blocked the scan, so weaknesses there can be missing: www.example.com:80 (2 requests)")
        self.assertIn(("Checks", r.done["checks"]), r.unfinished())
        self.assertEqual(r.command(core.LOOK)[1], [])       # it is known, so it is not asked again

    def test_checks_that_try_a_list_run_by_themselves(self):
        """A refusal would end them early, if nuclei looked for refusals in the same run."""
        r = self.tested()
        with mock.patch.object(core, "tries_a_list", lambda: ["one", "two"]):
            (first, web), (then, _) = r.command(core.LISTS), r.command(CHECKS)
        self.assertEqual((first[first.index("-id") + 1], web), ("one,two", ["http://www.example.com:80"]))
        self.assertNotIn(core.BLOCKED, first)
        self.assertIn(program.LEFT_OUT, first)
        self.assertIn("one,two", [then[i + 1] for i, a in enumerate(then) if a == "-eid"])
        with mock.patch.object(core, "tries_a_list", lambda: []):
            self.assertEqual(r.command(core.LISTS)[1], [])
            self.assertIn(core.BLOCKED, r.command(CHECKS)[0])
        r.numbers["lists"] = 7
        r.feed(core.LISTS, json.dumps({"template-id": "one", "host": "www.example.com", "port": "80", "matched-at": "http://www.example.com:80/a",
                                       "info": {"name": "Found with a list", "severity": "high"}}))
        self.assertEqual([(i["title"], i["run"]) for i in r.issues], [("Found with a list", 7)])
        for first, then, result in (("done", "done", "done"), ("nothing to do", "done", "done"), ("exit 2", "done", "exit 2"), ("done", "exit 2", "exit 2")):
            r.finish(core.LISTS, first)
            r.finish(CHECKS, then)
            self.assertEqual(r.done["checks"], result)
        r.finish(core.LISTS, "stopped")     # nothing comes after it then
        self.assertEqual(r.done["checks"], "stopped")

    def test_an_older_recon_can_read_a_newer_scan(self):
        r = self.tested()
        r.approve({"www.example.com"}, "quick", "100")
        r.save()
        self.assertEqual(json.loads(r.path.read_text())["asked"], ["100", "quick"])
        self.assertEqual(core.Recon(self.space).asked, ["100", "quick", "exposed"])

    def test_nuclei_gets_the_list_of_refusals_and_no_other_of_that_kind(self):
        r = self.tested()
        argv, _ = r.command(CHECKS)
        self.assertEqual([argv[i + 1] for i, a in enumerate(argv) if a == "-t"], [core.TEMPLATES, core.BLOCKED])
        self.assertIn("-egm", argv)
        self.space.pins = {}
        self.space.claim(9, [])
        (self.home / "http/global-matchers").mkdir(parents=True)
        with mock.patch.object(spaces, "TEMPLATES", str(self.home)):
            wrapped = self.space.wrap(9, argv)
        self.assertIn(core.BLOCKED, wrapped)
        self.assertEqual(wrapped[wrapped.index(str(self.home / "http/global-matchers")) - 1], "--tmpfs")
        self.assertNotIn(core.BLOCKED, self.space.wrap(9, ["httpx"]))

    def test_the_front_pages_are_asked_for_again_after_the_checks(self):
        for before, after, result in ((200, 200, "done"), (200, 404, "done"), (403, 403, "done"), (200, 403, "slowed or blocked the scan"),
                                      (302, 429, "slowed or blocked the scan"), (200, None, "stopped answering: www.example.com:80")):
            with self.subTest(before=before, after=after):
                r = self.scan()
                r.approve({"www.example.com"}, "quick", "100")
                for port in (22, 80):
                    r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": port}))
                r.feed(WEB, json.dumps({"input": "www.example.com:80", "scheme": "http", "status_code": before}))
                r.command(CHECKS)
                r.finish(CHECKS, "done")
                argv, targets = r.command(core.LOOK)
                self.assertEqual((argv[0], targets), ("httpx", ["http://www.example.com:80"]))
                self.assertEqual(self.space.pins, {"www.example.com": ["93.184.216.34"]})
                if after:
                    r.feed(core.LOOK, json.dumps({"input": "http://www.example.com:80", "scheme": "http", "port": "80", "status_code": after}))
                r.finish(core.LOOK, "done")
                (self.assertEqual if result == "done" else self.assertIn)(result, r.done["checks"])

    def test_a_second_look_that_fails_is_told(self):
        for ended, result in (("done", "it is not known if a server slowed or blocked the scan: exit 1"), ("exit 2", "exit 2; it is not known"), ("stopped", "stopped")):
            r = self.tested()
            r.finish(CHECKS, ended)
            r.command(core.LOOK)
            r.finish(core.LOOK, "exit 1")
            self.assertTrue(r.done["checks"].startswith(result), r.done["checks"])

    def test_no_public_source_could_be_reached(self):
        row = " {}          4ms                 {}          {}          {}"
        for rows, result in (([("crtsh", 0, 1, 2), ("anubis", 0, 1, 1), ("virustotal", 0, 0, 0)], "none of the public sources could be reached"),
                             ([("crtsh", 0, 1, 1), ("anubis", 0, 1, 0)], "done"), ([], "done")):
            r = core.Recon(self.space)
            r.begin()
            r.feed(NAMES, " Source               Duration      Results   Requests     Errors")
            for each in rows:
                r.feed(NAMES, row.format(*each))
            r.finish(NAMES, "done")
            self.assertEqual(r.done["names"], result)

    def test_results_that_cannot_be_read_are_counted(self):
        r = self.tested()
        for text in ('{"template-id": "env-fi', "{" * 100_000, '{"a":' * 100_000, '{"percent": Infinity}', "[INF] Something"):
            r.feed(CHECKS, text)
        r.finish(CHECKS, "done")
        self.assertEqual(r.done["checks"], "3 results could not be read")

    def test_an_address_in_a_network_that_was_not_chosen_stays_out(self):
        r = self.scan()
        r.approve({"198.51.100.0/30"}, "quick", "100")
        self.assertEqual(r.feed(PORTS, json.dumps({"ip": "198.51.100.6", "port": 80})), [])
        self.assertEqual(r.feed(PORTS, json.dumps({"ip": "198.51.100.1", "port": 80})), ["198.51.100.1"])
        self.assertNotIn("198.51.100.6", r.hosts)

    def test_an_address_that_is_excluded_during_the_scan_is_not_tested(self):
        r = self.scan({"a.example.com": ["93.184.216.34"], "b.example.com": ["93.184.216.35"]})
        r.approve({"a.example.com", "b.example.com"}, "quick", "100")
        path = self.space.folder / "scope.toml"
        path.write_text(path.read_text().replace("exclude = [", 'exclude = ["93.184.216.34", '))
        self.space.reload_scope()
        self.assertEqual(r.command(PORTS)[1], ["b.example.com"])
        self.assertEqual(list(self.space.pins), ["b.example.com"])

    def test_a_damaged_scan_is_put_aside(self):
        whole = self.with_issue().path.read_text()
        for text in ("", whole[:200], "[]", "null", "[" * 100_000, whole.replace('"live"', '"odd"'), whole.replace('"run":', '"ran":'),
                     whole.replace('"started": "2', '"started": "../../2')):
            self.space.folder.joinpath("recon.json").write_text(text)
            r = core.Recon(self.space)
            self.assertEqual((r.hosts, r.issues, r.done, r.started), ({}, [], {}, None), text[:50])
            self.assertEqual(r.damaged.read_text(), text)
        self.space.folder.joinpath("recon.json").write_text(whole)
        r = core.Recon(self.space)
        self.assertEqual((r.damaged, len(r.issues)), (None, 1))

    def test_a_scan_that_cannot_be_saved_does_not_replace_the_last_one(self):
        r = self.with_issue()
        with mock.patch.object(r, "save", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
            r.begin()
        self.assertEqual(len(r.issues), 1)

    def test_a_full_disk_leaves_the_last_scan_where_it_is(self):
        r = self.with_issue()
        kept = r.path.read_text()
        with mock.patch.object(core.json, "dumps", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
            r.begin()
        self.assertEqual((r.path.read_text(), list(self.space.folder.glob("recon-2*"))), (kept, []))

    def test_results_that_did_not_fit_on_the_disk_are_saved_before_a_new_scan(self):
        r = self.with_issue()
        r.done["checks"], r.hosts["www.example.com"]["ports"]["22"] = "stopped", {}
        with mock.patch.object(pathlib.Path, "write_text", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
            r.finish(CHECKS, "stopped")
        r.begin()
        old = json.loads(next(self.space.folder.glob("recon-2*")).read_text())
        self.assertEqual((old["done"]["checks"], "22" in old["hosts"]["www.example.com"]["ports"]), ("stopped", True))

    def test_the_file_says_that_a_running_stage_was_cut_off(self):
        """Nothing else can say it after a crash."""
        for stage, before, key, said in ((PORTS, None, "ports", core.CUT), (core.LISTS, None, "checks", core.CUT), (CHECKS, None, "checks", core.CUT),
                                         (core.BEHIND, None, "web", core.CUT), (core.PAGES, None, "checks", core.CUT),
                                         (core.LOOK, "done", "checks", core.CUT), (core.LOOK, "exit 2", "checks", f"exit 2; {core.CUT}")):
            r = self.tested()
            if before:
                r.finish(CHECKS, before)
            r.save(stage)
            self.assertEqual(json.loads(r.path.read_text())["done"][key], said)
            self.assertNotIn(core.CUT, r.done.values())
        self.assertIn(("Checks", said), core.Recon(self.space).unfinished())

    def test_a_scan_does_not_begin_after_recon_has_crashed(self):
        """Before bubblewrap runs, valcon-quiet waits for the session's services."""
        slow = self.home / "valcon-quiet"
        slow.write_text('#!/bin/sh\ntouch "$0.waits"\nsleep 1\nexec "$@"\n')
        slow.chmod(0o755)
        self.space.close()
        code = f"""if True:
            import shutil, sys
            sys.path[:0] = {sys.path!r}
            from valcon_recon import space
            real = shutil.which
            shutil.which = lambda name, **how: {str(slow)!r} if name == "valcon-quiet" else real(name, **how)
            space.Space({str(self.space.folder)!r}).run(1, ["touch", "/home/tester/begun"], ["www.example.com"], 20)"""
        begun = self.space.tool_home / "begun"
        for crash in (False, True):
            p = subprocess.Popen([sys.executable, "-c", code])
            while not (waits := self.home / "valcon-quiet.waits").exists():
                self.assertIsNone(p.poll())
                time.sleep(.01)
            if crash:
                p.kill()
            p.wait()
            time.sleep(2 * crash)
            self.assertEqual(begun.exists(), not crash)
            for path in (waits, begun, *self.space.runs_dir.iterdir()):
                path.unlink(missing_ok=True)

    def test_a_host_that_this_computer_can_not_reach_is_not_called_tested(self):
        r = self.scan({"a.example.com": ["93.184.216.34", "2606:2800::1"], "six.example.com": ["2606:2800::2"]})
        r.approve({"a.example.com", "six.example.com"}, "quick", "100")
        with mock.patch.object(core, "ways", lambda found: {a: None if ":" in a else "10.0.0.2" for a in found}):
            _, targets = r.command(PORTS)
        self.assertEqual(targets, ["a.example.com"])
        r.finish(PORTS, "done")
        self.assertIn(("Ports", "this computer has no way to these, so they were not tested: six.example.com"), r.unfinished())
        self.assertFalse(report.was_tested(r, "six.example.com"))
        self.assertIn(("Ports", "this computer has no way to the IPv6 addresses of these, so only their other addresses were tested: a.example.com"), r.unfinished())
        with mock.patch.object(core, "ways", lambda found: {a: "2001:db8::2" if ":" in a else None for a in found}):      # a tester with IPv6 only
            self.assertEqual(r.command(PORTS)[1], ["a.example.com"])
        self.assertIn(("Ports", "this computer has no way to the IPv4 addresses of these, so only their other addresses were tested: a.example.com"), r.unfinished())
        with mock.patch.object(core, "ways", lambda found: dict.fromkeys(found, "10.0.0.2")):      # with a way to both kinds nothing is left
            r.command(PORTS)
        self.assertEqual([why for _, why in r.unfinished() if "no way" in why], [])
        r.approve({"a.example.com", "six.example.com"}, "quick", "100")
        with mock.patch.object(core, "ways", lambda found: dict.fromkeys(found)):       # without any network the stage says so
            self.assertEqual(len(r.command(PORTS)[1]), 2)

    def test_a_network_that_this_computer_can_not_reach_is_not_called_tested(self):
        r = self.scan()
        r.add_network(ipaddress.ip_network("2001:db8::/120"))
        with mock.patch.object(self.space.scope, "check", lambda target, *a, **k: core.Target(str(target))):
            r.approve({"www.example.com", "2001:db8::/120"}, "quick", "100")
            with mock.patch.object(core, "ways", lambda found: {a: None if ":" in a else "10.0.0.2" for a in found}):
                _, targets = r.command(PORTS)
        self.assertEqual(targets, ["www.example.com"])
        r.finish(PORTS, "done")
        self.assertIn(("Ports", "this computer has no way to these, so they were not tested: 2001:db8::/120"), r.unfinished())
        self.assertFalse(report.was_tested(r, "2001:db8::/120"))

    def test_the_way_to_an_address(self):
        self.assertEqual(spaces.ways(["127.0.0.1", "256.0.0.1"]), {"127.0.0.1": "127.0.0.1", "256.0.0.1": None})

    def test_ports_that_were_left_out_are_told(self):
        r = self.scan()
        r.approve({"www.example.com"}, "quick", "100")
        for port in range(1, core.SHOWN_PORTS + 2):
            r.feed(PORTS, json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": port}))
        r.finish(PORTS, "done")
        self.assertIn(("Ports", "only 60 open ports of 1 host were looked at, because nearly every port answers"), r.unfinished())

    def test_a_service_that_never_ends_its_answer_does_not_hold_up_the_others(self):
        tool = self.space.tool_home / "fingerprintx"
        tool.write_text('#!/bin/sh\ncase "$*" in *a:1) exec sleep 60;; *) echo "$@";; esac\n')
        tool.chmod(0o755)
        r = self.tested()
        with mock.patch.object(spaces, "PATH", f"{spaces.HOME}:{spaces.PATH}"), mock.patch("valcon_ai.program.LONGEST", 1):
            record = self.space.run(1, ["fingerprintx", "-l", spaces.TARGETS, "--json"], ["a:1", "b:2"], 20)
        self.assertEqual((record["result"], self.space.output(1)), ("exit 0", "gave up on a:1\n--json -t b:2\n"))
        for said in self.space.output(1).splitlines():
            r.feed(SERVICES, said)
        r.finish(SERVICES, "done")
        self.assertIn("a:1", r.done["services"])

    def test_a_page_with_very_many_matches(self):
        r = self.tested()
        found = {"template-id": "t", "host": "www.example.com", "port": "80", "info": {"name": "x", "severity": "low"}, "extracted-results": ["a\x1b[31mb" + "c" * 9000] * 20000}
        with mock.patch.object(core, "line", wraps=core.line) as cleaned:
            r.feed(CHECKS, json.dumps(found))
        self.assertLess(cleaned.call_count, 20)
        self.assertEqual((len(r.issues[0]["shown"]), r.issues[0]["shown"][0][:3], len(r.issues[0]["shown"][0])), (5, "abc", 200))

    def test_very_many_names_outside_the_scope(self):
        class Names(list):
            def __contains__(self, _):
                raise AssertionError("it goes through all of them")
        r = self.scan()
        r.left_out = Names()
        for i in (1, 2, 1):
            r.feed(NAMES, json.dumps({"host": f"h{i}.other.test"}))
        self.assertEqual(r.left_out, ["h1.other.test", "h2.other.test"])

    def test_a_scope_that_is_no_text_is_refused(self):
        (self.space.folder / "scope.toml").write_bytes(b'client = "\xff"')
        with self.assertRaises(ScopeError):
            self.space.reload_scope()

    def test_a_run_that_was_cut_off_keeps_its_number_and_its_place(self):
        self.space.run(1, ["echo", "one"], ["www.example.com"], 20)
        (self.space.runs_dir / "001-echo.json").write_text('{"run": 1, "comm')       # a full disk
        (self.space.runs_dir / "002-naabu.txt").write_text("{")                      # killed, by an earlier version
        self.assertEqual(self.space.next_run(), 3)
        self.assertEqual([(r["run"], r["command"], r["result"]) for r in self.space.runs()], [(1, ["echo"], "its record can't be read")])
        self.assertEqual(self.space.output(1), "one\n")
        with mock.patch.object(subprocess.Popen, "wait", side_effect=SystemError), self.assertRaises(SystemError):
            self.space.run(3, ["echo", "x"], ["www.example.com"], 20)
        self.assertEqual((self.space.runs()[-1]["result"], self.space.runs()[-1]["targets"]), ("not finished", ["www.example.com"]))

    def test_two_windows_cannot_take_the_same_run(self):
        self.space.run(1, ["echo", "one"], ["www.example.com"], 20)
        other = Engagement(self.space.folder)
        for start in (lambda: other.run(1, ["echo", "two"], ["x.example.com"], 20), lambda: other.run_local(1, "echo two", 20)):
            with self.assertRaisesRegex(OSError, "another window"):
                start()
        self.assertEqual(self.space.list_file(1).read_text(), "www.example.com\n")
        self.assertEqual(self.space.output(1), "one\n")

    def test_output_on_a_full_disk_is_not_complete(self):
        with mock.patch("valcon_ai.engagement.shutil.disk_usage", return_value=mock.Mock(free=0)):
            self.assertIn("disk is full", self.space.run(1, ["echo", "x"], ["www.example.com"], 20)["result"])

    def test_a_scan_ends_with_the_last_approved_day(self):
        import datetime
        self.space.scope.end = datetime.date.today()
        now = datetime.datetime.now()
        left = window.Runner(self.space, 1, ["echo"], []).job[-1]
        self.assertLessEqual(left, max(1, 86400 - now.hour * 3600 - now.minute * 60 - now.second))
        self.space.scope.end = None
        self.assertEqual(window.Runner(self.space, 1, ["echo"], []).job[-1], window.HOURS * 3600)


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

    def test_a_host_that_the_scan_before_did_not_look_for_is_not_new(self):
        r = self.with_issue()
        r.left_out.append("known.example.com")
        r.looked_in = ["example.com", "*.example.com"]
        self.space.scope.targets.append("*.example.org")
        with mock.patch.object(self.space, "reload_scope"):
            self.again(r, {"known.example.com": "93.184.216.35", "a.example.org": "93.184.216.36", "new.example.com": "93.184.216.37"})
        self.assertEqual([n for n, new in r.news()[0].items() if "New host" in new], ["new.example.com"])

    def test_two_scans_that_failed_alike_are_not_compared(self):
        r = self.with_issue()
        r.done["names"] = "1 result could not be read"
        self.again(r, {"new.example.com": "93.184.216.35"})
        r.done["names"] = "1 result could not be read"
        self.assertNotIn("new.example.com", r.news()[0])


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

    def left(self, number, result, said, command=("valcon", "scan", "example.com")):
        """A run of the valcon command as the workspace keeps it."""
        name = f"{number:03d}-valcon"
        self.space.keep(name, {"run": number, "command": list(command), "targets": ["example.com"], "started": "", "output": name + ".txt", "result": result})
        (self.space.runs_dir / f"{name}.txt").write_text(said)

    def test_valcon_waits_as_long_as_the_window_lets_it(self):
        self.space.scope.exclude = []
        r = core.Recon(self.space)
        argv, _ = r.cazo_command("example.com", "https://cazo.test/api/v1")
        waits = int(argv[argv.index("--timeout") + 1])
        self.assertGreater(waits, 90)       # valcon's own 90 minutes ended a long scan, and the window had no way back to it
        self.assertLess(waits * 60, window.HOURS * 3600)        # valcon says how it ended, before the window ends valcon
        self.assertLessEqual(waits, 1440)       # the most that valcon takes

    def test_a_scan_that_was_not_waited_for_is_offered_again(self):
        self.space.scope.exclude = []
        r = core.Recon(self.space)
        self.assertIsNone(r.cazo_left())
        waiting = "Scan 0b7e-41:a of example.com\n  running 40%\n"
        gave_up = "valcon: Stopped waiting, but the scan is still running. Continue later with: valcon scan --resume 0b7e-41:a\n"
        for result, said, left in (("exit 1", waiting + gave_up, True), ("stopped by the user", waiting, True), ("timed out", waiting, True),
                                   ("not finished", waiting, True),        # the power went
                                   ("exit 0", waiting + "{}", False),
                                   ("exit 1", waiting + "valcon: The scan ended as failed, so there are no new results.\n", False),
                                   ("exit 1", "valcon: The server refused the API key.\n", False),
                                   ("exit 1", "Scan --yes of example.com\n", False), ("exit 1", "Scan a\x1b[2Jb of example.com\n", False),
                                   ("exit 1", "Scan abc of other.test\n", False)):
            self.left(1, result, said)
            self.assertEqual(r.cazo_left(), ("0b7e-41:a", "example.com") if left else None, (result, said))
        self.left(1, "exit 1", waiting)
        argv, targets = r.cazo_command("example.com", "https://cazo.test/api/v1", r.cazo_left()[0])
        self.assertEqual((argv[:4], targets), (["valcon", "scan", "--resume", "0b7e-41:a"], ["example.com"]))
        self.assertNotIn("--yes", argv)      # nothing is started
        self.assertNotIn("example.com", argv)
        with self.assertRaises(ScopeError):
            r.cazo_command("example.com", "https://cazo.test/api/v1", "--type")
        self.left(2, "exit 0", waiting + "{}", command=argv)     # the results came, so it is over
        self.assertIsNone(r.cazo_left())
        self.left(3, "exit 1", waiting)
        self.space.scope.exclude = ["payroll.example.com"]      # the client has taken a part out since
        self.assertIsNone(r.cazo_left())

    @unittest.skipUnless(os.path.exists("/usr/bin/valcon"), "needs the valcon command")
    def test_a_scan_that_outlasts_the_wait_is_picked_up_again(self):
        from fake_server import KEY, FakeServer
        server = FakeServer()
        server.steps = [("running", 10)]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.space.scope.exclude = []
        (self.home / ".config/valcon").mkdir(parents=True)
        (self.home / ".config/valcon/api-key").write_text(KEY + "\n")
        (self.home / ".config/valcon/api-key").chmod(0o600)
        r = core.Recon(self.space)
        argv, targets = r.cazo_command("example.com", server.url)
        with mock.patch.object(pathlib.Path, "home", return_value=self.home):
            self.assertEqual(self.space.run(1, argv, targets, 3)["result"], "timed out")       # as the window ends it, or the user
            self.assertEqual(r.cazo_left(), ("scan-1", "example.com"))
            server.steps = [("running", 10), ("completed", 100)]
            argv, targets = r.cazo_command("example.com", server.url, "scan-1")
            self.assertEqual(self.space.run(2, argv, targets, 60)["result"], "exit 0", self.space.output(2))
        self.assertEqual(r.take_cazo(2), 2)
        self.assertIsNone(r.cazo_left())
        self.assertEqual([m for m, p, _, _, _ in server.requests if (m, p) == ("POST", "/scans")], ["POST"])      # one scan, not two

    def test_what_cazo_did_not_do_is_told(self):
        r = self.scan()
        r.finish(core.CAZO, "stopped")
        self.assertIn(("CAZO EASM", "Recon no longer waits for it, but CAZO's servers may go on with the scan"), r.unfinished())
        said = {"findings": [], "notes": ["The score is not available. x", "The scan could not check everything, so there may be more to find."]}
        with mock.patch.object(self.space, "output", return_value=json.dumps(said)):
            r.take_cazo(1)
        self.assertEqual(r.done["cazo"], said["notes"][1])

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
        self.addCleanup(lambda: (w.unsaved.clear(), setattr(w, "typing", None)))      # or closing it asks, and waits for an answer
        app.processEvents()
        return w

    def button(self, w, text):
        app.processEvents()
        return next(b for b in w.side.findChildren(QPushButton) if b.text() == text and b.isVisible())

    def texts(self, w, kind=QLabel):
        app.processEvents()
        return " | ".join(x.text() for x in w.side.findChildren(kind) if x.isVisible())


class CazoWindow(Screen):
    exclude = ["198.51.100.4"]      # no name is taken out, so CAZO may scan the domain

    def test_a_scan_that_is_still_with_cazo_can_be_waited_for(self):
        Cazo.left(self, 1, "timed out", "Scan scan-7 of example.com\n  running 40%\n")
        w = self.open(None)
        with mock.patch.object(window.QTimer, "singleShot") as later:
            w.ask_cazo()
        self.assertIn("Scan scan-7 of example.com was started from here", self.texts(w))
        wait = self.button(w, "Wait for that scan")
        self.assertFalse(wait.isEnabled())       # a stray click cannot send anything
        for call in later.call_args_list:
            call.args[-1]()
        self.assertTrue(wait.isEnabled())
        next(x for x in w.side.findChildren(QLineEdit) if x.placeholderText().startswith("https://")).setText("https://cazo.test/api/v1")
        with mock.patch.object(window.shutil, "which", return_value="/usr/bin/valcon"), mock.patch.object(w, "launch") as launch:
            wait.click()
        stage, argv, targets = launch.call_args.args
        self.assertEqual((stage, argv[:4], targets), (core.CAZO, ["valcon", "scan", "--resume", "scan-7"], ["example.com"]))
        self.assertIn('"resume": "scan-7"', (self.space.folder / "log.jsonl").read_text())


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

    def go(self, w, code, stage=CHECKS):
        """Run a script in the place of a stage's tool."""
        w.launch(stage, ["python3", "-c", code], ["www.example.com"])

    def test_how_a_tool_ends_is_told(self):
        self.with_issue()
        w = self.open(None)
        for code, result in (("print('{}')", "done"), ("import sys; print('[FTL] No templates'); print('Usage: x'); sys.exit(1)", "[FTL] No templates"),
                             ("import sys; sys.exit(3)", "exit 3"), ("print('{\"half')", "1 result could not be read"),
                             ("import os; os.kill(os.getpid(), 9)", "exit 137")):
            self.go(w, code)
            self.spin(lambda: not w.runner)
            self.assertEqual(w.recon.done["checks"], result)
        self.assertIn("Checks: exit 137", self.texts(w))
        with mock.patch.object(window, "HOURS", .0001):
            self.go(w, "print('[WRN] slow', flush=True); import time; time.sleep(60)")
        self.spin(lambda: not w.runner)
        self.assertEqual(w.recon.done["checks"], "timed out")
        refused = {"template-id": "valcon-blocked", "host": "www.example.com", "port": "443", "info": {}}
        self.go(w, f"print({json.dumps(refused)!r})")
        self.spin(lambda: not w.runner)
        self.assertIn("www.example.com:443 (1 request)", self.texts(w))
        self.assertIn("Ask the client to let this computer through", self.texts(w))

    def test_an_enormous_line_is_not_kept(self):
        self.with_issue()
        w = self.open(None)
        with mock.patch.object(window, "LONGEST", 1000):
            self.go(w, "import time\nfor _ in range(5): print('{' + 'x' * 5000, end='', flush=True); time.sleep(.3)\nprint(); print('{}')")
            self.spin(lambda: not w.runner)
        self.assertEqual(w.recon.done["checks"], "1 result could not be read")

    def test_stop_works_before_the_tool_has_started(self):
        self.with_issue()
        w = self.open(None)
        real = w.space.claim

        def slow(*given):
            time.sleep(.5)
            real(*given)
        with mock.patch.object(w.space, "claim", slow):
            self.go(w, "import time; time.sleep(60)")
            w.go.click()
            self.spin(lambda: not w.runner)
        self.assertEqual(w.recon.done["checks"], "stopped")

    def test_closing_during_a_stage_keeps_what_was_found(self):
        r = self.scan()
        r.approve({"www.example.com"}, "quick", "100")
        r.finish(core.AGAIN, "done")
        w = self.open(None)
        found = json.dumps({"host": "www.example.com", "ip": "93.184.216.34", "port": 80})
        self.go(w, f"import time; print({found!r}, flush=True); time.sleep(60)", PORTS)
        self.spin(lambda: w.recon.counts()["ports"])
        with mock.patch.object(window.QMessageBox, "question", return_value=window.QMessageBox.StandardButton.Yes):
            self.assertTrue(w.close())
        app.processEvents()
        w = self.open(None)
        self.assertEqual((w.recon.done["ports"], w.recon.counts()["ports"]), ("stopped", 1))
        for part in ("Not complete", "Ports: stopped", "Checks: not run"):
            self.assertIn(part, self.texts(w))

    def test_what_happened_to_this_computer_during_a_stage_is_told(self):
        self.with_issue()
        w = self.open(None)
        for part, name, value, said in ((window, "ways", lambda found: {"93.184.216.34": None}, "network connection was lost or changed"),
                                        (window, "ways", lambda found: {"93.184.216.34": "10.8.0.2"}, "network connection was lost or changed"),
                                        (window.Window, "asleep", mock.Mock(side_effect=[0, *[60] * 99]), "this computer slept"),
                                        (window.shutil, "disk_usage", lambda path: mock.Mock(free=0), "the disk was full")):
            with self.subTest(said):
                w.recon.command(CHECKS)
                w.recon.ways = {"93.184.216.34": "10.0.0.2"}
                with mock.patch.object(window, "ways", dict), mock.patch.object(part, name, value):
                    self.go(w, "import time; time.sleep(.6)")
                    self.spin(lambda: w.recon.trouble)
                self.spin(lambda: not w.runner)
                self.assertIn(said, w.recon.done["checks"])
        self.go(w, "print()")
        w.recon.command(CHECKS)
        w.recon.ways = {}
        self.spin(lambda: not w.runner)
        self.assertEqual(w.recon.done["checks"], "done")

    def test_a_scan_does_not_outlive_the_approval_in_a_sleep(self):
        import datetime
        self.with_issue()
        w = self.open(None)
        self.go(w, "import time; time.sleep(60)")
        w.queue = [core.LOOK]
        w.space.scope.end = datetime.date.today() - datetime.timedelta(1)
        self.spin(lambda: not w.runner)
        self.assertIn("the approval ended on", w.recon.done["checks"])
        self.assertIsNone(w.stage)

    def test_a_hostile_host_does_not_fill_the_disk(self):
        self.with_issue()
        w = self.open(None)
        with mock.patch.object(window, "MOST", 1000):
            self.go(w, "import time\nwhile True: print('x' * 100, flush=True); time.sleep(.001)")
            self.spin(lambda: not w.runner)
        self.assertIn("would fill the disk", w.recon.done["checks"])

    def test_a_crash_does_not_lose_what_was_found(self):
        self.with_issue()
        w = self.open(None)
        found = json.dumps({"template-id": "t", "host": "www.example.com", "port": "443", "matched-at": "https://www.example.com/x", "info": {"name": "Something", "severity": "low"}})
        with mock.patch.object(window, "KEEP", 0):
            self.go(w, f"import time; print({found!r}, flush=True); time.sleep(60)")
            self.spin(lambda: len(json.loads(w.recon.path.read_text())["issues"]) == 2)
        self.assertEqual(json.loads(w.recon.path.read_text())["done"]["checks"], core.CUT)
        w.go.click()
        self.spin(lambda: not w.runner)
        self.assertEqual(json.loads(w.recon.path.read_text())["done"]["checks"], "stopped")

    def test_output_that_can_not_be_read_is_not_an_empty_result(self):
        self.with_issue()
        w = self.open(None)
        self.go(w, "print()")
        w.source = self.home / "none"
        self.spin(lambda: not w.runner)
        self.assertEqual(w.recon.done["checks"], "1 result could not be read")

    def test_a_full_disk_ends_the_scan_and_says_so(self):
        self.with_issue()
        w = self.open(None)
        self.go(w, "print('{}')")
        w.queue = [CHECKS]
        full = OSError(28, "No space left on device")
        with mock.patch.object(w.recon, "save", side_effect=full), mock.patch.object(w.space, "log", side_effect=full), mock.patch.object(w, "tell") as tell:
            self.spin(lambda: not w.runner)
            self.assertEqual(w.queue, [])
            self.assertIn("No space left", tell.call_args.args[1])
            w.go.click()        # and a new one does not begin
        self.assertIsNone(w.runner)
        self.assertEqual(len(w.recon.issues), 1)

    def test_a_damaged_scan_still_opens(self):
        self.with_issue()
        (self.space.folder / "recon.json").write_text("{")
        with mock.patch.object(window.Window, "tell") as tell:
            w = self.open(None)
        self.assertIn("damaged", tell.call_args.args[1])
        self.assertIn("Ready to scan", self.texts(w))

    def test_dns_that_is_down_is_told(self):
        r = core.Recon(self.space)
        r.begin()
        for name in list(r.hosts):
            if name[0].isdigit():
                del r.hosts[name]
        r.finish(DNS, "done")
        w = self.open(None)
        self.assertIn("No hosts to test", self.texts(w))
        self.assertIn(f"DNS: {core.NO_ANSWER}", self.texts(w))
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

    def test_a_port_that_nothing_names_says_what_it_usually_is(self):
        r = self.with_issue()
        r.hosts["www.example.com"]["ports"]["9042"] = {}
        r.save()
        w = self.open(None)
        w.pick("www.example.com")
        self.assertIn("Usually Cassandra, going by the port's number", self.texts(w))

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

    def test_what_comes_while_the_report_is_made_does_not_get_in_unseen(self):
        self.with_issue()
        w = self.open(None)
        about = {"title": "Open door", "severity": "low", "target": "www.example.com"}
        w.space.add_finding(findings.by_hand(w.space, about))
        from valcon_recon import report as made
        make = made.make

        def slow(*args):
            w.space.add_finding(findings.by_hand(w.space, about | {"proof": "password: Hu"}))
            return make(*args)
        with mock.patch.object(w, "open_file") as opened, mock.patch.object(made, "make", slow):
            w.report_button.click()
        opened.assert_not_called()
        self.assertEqual(list(w.space.folder.glob("*.pdf")), [])
        self.assertIn("There is no new PDF yet", self.texts(w))

    def test_a_list_with_empty_values_still_makes_a_report(self):
        self.with_issue()
        w = self.open(None)
        (w.space.folder / "findings.json").write_text('[{"title": "x", "target": "www.example.com", "severity": "low", "about": null, "impact": null, "pictures": null, "also": null}]')
        with mock.patch.object(w, "open_file") as opened:
            w.report_button.click()
        opened.assert_called_once()

    def test_a_box_shows_its_last_line(self):
        for text in ("पासवर्ड की जाँच\n" * 200 + "x", "password\n" * 200 + "x", "a" * 5000):
            for size in range(8, 17):
                box = look.Code(text)
                font = box.font()
                font.setPointSizeF(size)
                box.setFont(font)
                box.resize(300, 100)
                box.show()
                app.processEvents()
                box.resize(301, 100)
                app.processEvents()
                last = box.document().lastBlock()
                self.assertLessEqual(box.blockBoundingGeometry(last).translated(box.contentOffset()).bottom(), box.viewport().height() + 1, (text[:5], size))
                self.assertEqual(box.verticalScrollBar().maximum(), 0)
                box.close()

    def test_a_hostile_file_among_the_pictures(self):
        r = self.with_issue()
        shelf = self.space.folder / "screenshots"
        shelf.mkdir(exist_ok=True)
        os.mkfifo(shelf / "pipe.png")
        (self.space.folder / "private.png").write_bytes(b"x")
        (shelf / "link.png").symlink_to(self.space.folder / "private.png")
        with open(shelf / "huge.png", "wb") as f:
            f.truncate(3_000_000_000)
        names = ["pipe.png", "link.png", "huge.png"]
        self.space.add_finding(findings.by_hand(self.space, self.own if hasattr(self, "own") else {"title": "x", "severity": "low", "target": "www.example.com"}) | {"pictures": names})
        began = time.monotonic()
        findings.to_look_at(self.space, r, "")
        for n in names:
            with self.assertRaises(ValueError):
                findings.pixels(shelf / n)
        self.assertLess(time.monotonic() - began, 2)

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
        for n, text in enumerate(("", '[{"title": "x"', "{}", '["x"]', '[{"title": "x"}]', '[{"title": "x", "target": "y", "severity": "low", "proof": 5}]', '[{"title": "x", "target": "y", "severity": "low", "pictures": "a"}]', "\0" * 40)):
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
        count = 5000
        r = core.Recon(self.space)
        r.begin()
        for i in range(count):
            r.add_host(f"h{i}.example.com").update(state="live", chosen=True, addresses=[f"2606:2800::{i + 1:x}", f"9.0.{i // 250}.{i % 250 + 1}"])
        _, targets = r.command(PORTS)
        record = self.space.run(1, ["sh", "-c", f"cat /etc/hosts {spaces.TARGETS}; echo $HF_MAX_HOSTS"], targets, 60)
        self.assertEqual((record["result"], record["targets"]), ("exit 0", targets))
        seen = self.space.output(1).splitlines()
        self.assertEqual(seen[2:2 * count + 2], [f"{a} {n}" for n in targets for a in r.hosts[n]["addresses"]])
        self.assertEqual(seen[2 * count + 2:], [*targets, "10000000"])       # or they read only 4096 names, and ask DNS for the rest

    def test_naabu_gets_addresses(self):
        """It asks DNS also about names in the hosts file, and scans what it answers too."""
        r = self.scan({"a.example.com": ["93.184.216.34", "2606:2800::1"], "b.example.com": ["93.184.216.34"], "six.example.com": ["2606:2800::2"]})
        r.approve({"a.example.com", "b.example.com", "six.example.com"}, "quick", "100")
        _, targets = r.command(PORTS)
        self.assertEqual(self.space.address_list(1, targets, self.space.pins),
                         {"93.184.216.34": ["a.example.com", "b.example.com"], "2606:2800::1": ["a.example.com"], "2606:2800::2": ["six.example.com"]})
        self.assertEqual(self.space.list_file(1).read_text(), "93.184.216.34\n2606:2800::1\n2606:2800::2\n")
        for ip, names in (("2606:2800::1", ["a.example.com"]), ("93.184.216.34", ["a.example.com", "b.example.com"]), ("2606:2800::2", ["six.example.com"]), ("93.184.216.99", [])):
            self.assertEqual(r.feed(PORTS, json.dumps({"host": ip, "ip": ip, "port": 443})), names)

    def test_an_address_with_a_name_is_tested_once(self):
        r = self.scan({"a.example.com": ["198.51.100.1"]})      # in a network that is approved too
        self.assertEqual(r.feed(PORTS, json.dumps({"host": "198.51.100.1", "ip": "198.51.100.1", "port": 80})), ["a.example.com"])
        self.assertNotIn("198.51.100.1", r.hosts)
        r.add_host("198.51.100.1").update(state="live", chosen=True)        # approved as such: its web server can show another site
        self.assertEqual(r.feed(PORTS, json.dumps({"host": "198.51.100.1", "ip": "198.51.100.1", "port": 80})), ["a.example.com", "198.51.100.1"])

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
