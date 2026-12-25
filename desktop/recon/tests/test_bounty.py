#!/usr/bin/env python3
"""Checks of the bug bounty start: what a program's scope becomes, the two platforms, and the pages.

Needs what test_recon.py needs, and the publicsuffix package. The platforms are played by fake_platforms.py on this machine.
"""
import json
import pathlib
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import test_recon as base  # noqa: E402  (sets the paths and the offscreen screen)
from fake_platforms import BUGCROWD, ENGAGEMENT, HACKERONE, Fake, scope  # noqa: E402

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit, QMessageBox  # noqa: E402

from valcon_ai import program  # noqa: E402
from valcon_ai.scope import Scope, ScopeError  # noqa: E402
from valcon_recon import bounty, bounty_page, drafts, hunt_look, platforms, recon as core, settings, space as spaces, window  # noqa: E402

HEAD = "identifier,asset_type,instruction,eligible_for_bounty,eligible_for_submission,availability_requirement,confidentiality_requirement,integrity_requirement,max_severity,system_tags,created_at,updated_at\n"


def ins(*texts, kind="url"):
    return [bounty.Entry(t, kind, True) for t in texts]


def outs(*texts, kind="url"):
    return [bounty.Entry(t, kind, False) for t in texts]


def allowed(plan, *hosts):
    """Which of the hosts the scope made from a plan lets through."""
    s = Scope("x", "y", *plan.choose(set(plan.targets)))
    found = []
    for h in hosts:
        try:
            s.check(h)
            found.append(h)
        except ScopeError:
            pass
    return found


class InScope(unittest.TestCase):
    def test_plain_hosts_are_taken(self):
        for text, entry in (("example.com", "example.com"), ("Example.COM.", "example.com"), ("https://example.com/", "example.com"), ("*.example.com", "*.example.com"),
                            ("https://*.example.com/*", "*.example.com"), ("http://example.com:80", "example.com"), ("https://example.com:443/", "example.com"),
                            ("203.0.113.0/24", "203.0.113.0/24"), ("203.0.113.7", "203.0.113.7"), ("2606:4700::/32", "2606:4700::/32"),
                            ("bücher.example.com", "xn--bcher-kva.example.com")):
            self.assertEqual(list(bounty.sort_out(ins(text)).targets), [entry], text)

    def test_several_hosts_in_one_entry(self):
        self.assertEqual(list(bounty.sort_out(ins("a.example.com, b.example.com")).targets), ["a.example.com", "b.example.com"])

    def test_anything_else_is_left_out_with_a_reason(self):
        for text in ("https://example.com/app", "example.com/app/*", "example.com:8443", "www.example.*", "api-*.example.com", "{shop}.example.com", "*.com", "*.co.uk",
                     "*.github.io", "*.s3.amazonaws.com", "*", "example", "localhost", "everything we own", "example.com only", "not example.com",
                     "*.example.com except pay.example.com", "ftp://example.com", "wss://example.com", "10.0.0.0/8", "192.168.1.1", "0.0.0.0/0", "8.0.0.0/5",
                     "127.0.0.1", "169.254.169.254", "::1", "fe80::/10", "::/0", "2000::/2", "::ffff:10.0.0.1", "127.1", "0x7f000001", "2130706433", "http://10.0.0.1",
                     "192.0.2.1-192.0.2.9", "ASP.NET", "Node", "com.example.app/x", "user@example.com", "https://user:x@example.com", "example.com?x=1", "example.com#x",
                     "ex\u202eample.com/a", "**.example.com", "*.*.example.com", "-H.example.com/x", ""):
            plan = bounty.sort_out(ins(text))
            self.assertEqual((plan.targets, plan.offers), ({}, []), text)
            if text:
                self.assertEqual(len(plan.unclear), 1, text)
                self.assertTrue(plan.unclear[0][1])

    def test_without_the_list_of_shared_domains_no_wildcard_is_taken(self):
        bounty.suffixes.cache_clear()
        self.addCleanup(bounty.suffixes.cache_clear)
        with mock.patch.object(bounty, "SUFFIXES", pathlib.Path("/nonexistent")):
            plan = bounty.sort_out(ins("*.example.com", "example.com"))
        self.assertEqual(list(plan.targets), ["example.com"])

    def test_apps_and_code_are_never_targets(self):
        for kind in ("GOOGLE_PLAY_APP_ID", "SOURCE_CODE", "HARDWARE", "SMART_CONTRACT", "android", "iot"):
            plan = bounty.sort_out(ins("example.com", kind=bounty.kind_of(kind)))
            self.assertEqual((plan.targets, plan.offers, len(plan.others)), ({}, [], 1), kind)

    def test_an_unknown_kind_is_offered_and_not_taken(self):
        plan = bounty.sort_out(ins("example.com", kind="other"))
        self.assertEqual((plan.targets, [o.entry for o in plan.offers]), ({}, ["example.com"]))
        self.assertEqual(plan.choose({"example.com"}), (["example.com"], []))


class OutOfScope(unittest.TestCase):
    def test_an_exclusion_wins(self):
        plan = bounty.sort_out(ins("example.com", "*.example.com", "pay.example.com") + outs("pay.example.com"))
        self.assertEqual(allowed(plan, "example.com", "www.example.com", "pay.example.com", "a.pay.example.com"), ["example.com", "www.example.com"])
        self.assertIn("pay.example.com", [t for t, _ in plan.unclear])

    def test_exclusions_are_found_inside_words(self):
        for text in ("pay.example.com (run by a partner)", "Do not test https://pay.example.com.", "Anything on pay.example.com, status.example.com", "PAY.example.com:",
                     "[pay.example.com](https://pay.example.com)", "<https://pay.example.com>", "//pay.example.com", "pay.example.com:*", "pay.example.com?x=1", "pay.example.com#top", "https://me@pay.example.com/", ".pay.example.com", "pay.example.com/*"):
            plan = bounty.sort_out(ins("*.example.com") + outs(text))
            self.assertEqual(allowed(plan, "www.example.com", "pay.example.com"), ["www.example.com"], text)

    def test_words_that_cannot_be_checked_are_shown(self):
        plan = bounty.sort_out(ins("*.example.com") + outs("All staging systems", "pay.example.com", "Our partner's sites, such as pay2.example.com"))
        self.assertEqual(plan.unchecked, ["All staging systems", "Our partner's sites, such as pay2.example.com"])

    def test_a_part_of_a_host_takes_the_host(self):
        for text in ("https://www.example.com/careers", "www.example.com:8443", "www.example.com/careers"):
            plan = bounty.sort_out(ins("example.com", "www.example.com", "*.example.com") + outs(text))
            self.assertEqual(allowed(plan, "example.com", "www.example.com", "shop.example.com"), ["example.com", "shop.example.com"], text)
        plan = bounty.sort_out(ins("example.com", "*.example.com") + outs("example.com/blog"))
        self.assertEqual(allowed(plan, "example.com", "shop.example.com"), ["shop.example.com"])
        plan = bounty.sort_out(ins("203.0.113.0/24") + outs("https://203.0.113.9/x"))
        self.assertEqual(allowed(plan, "203.0.113.8", "203.0.113.9"), ["203.0.113.8"])

    def test_a_pattern_that_cannot_be_checked_takes_what_it_could_cover(self):
        for text in ("dev-*.example.com", "*-dev.example.com", "https://dev-*.example.com/x", "dev.example.*",
                     "dev[0-9]+.example.com", "(dev|test)-1.example.com", "*-dev.example.com:*"):
            plan = bounty.sort_out(ins("example.com", "www.example.com", "*.example.com", "dev-1.example.com", "*.other.org") + outs(text))
            self.assertNotIn("*.example.com", plan.targets, text)
            self.assertIn("www.example.com", plan.targets, text)
        plan = bounty.sort_out(ins("dev-1.example.com", "*.other.org") + outs("dev-*.example.com"))
        self.assertEqual(list(plan.targets), ["*.other.org"])
        plan = bounty.sort_out(ins("*.example.com", "*.other.com") + outs("*example.com"))
        self.assertEqual(list(plan.targets), ["*.other.com"])
        self.assertEqual(bounty.sort_out(ins("*.example.com", "203.0.113.1") + outs("*.*")).targets, {})
        self.assertNotIn("*.example.com", bounty.sort_out(ins("*.example.com") + outs("*.com")).targets)

    def test_a_placeholder_is_a_wildcard(self):
        for text in ("{env}.dev.example.com", "<env>.dev.example.com", "[env].dev.example.com"):
            plan = bounty.sort_out(ins("*.example.com") + outs(text))
            self.assertEqual(allowed(plan, "www.example.com", "a.dev.example.com"), ["www.example.com"], text)

    def test_addresses_and_ranges(self):
        every = [f"203.0.113.{i}" for i in range(256)]
        for text, gone in (("203.0.113.10-203.0.113.20", range(10, 21)), ("203.0.113.10 - 20", range(10, 21)), ("203.0.113.10 to 203.0.113.20", range(10, 21)),
                           ("203.0.113.10–20", range(10, 21)), ("203.0.113.128/25", range(128, 256)), ("203.0.113.*", range(256)), ("203.0.x.x", range(256)),
                           ("203.0.113.7", (7,)), ("0.0.0.0/0", ())):
            plan = bounty.sort_out(ins("203.0.113.0/24") + outs(text))
            self.assertEqual(allowed(plan, *every) if plan.targets else [], [h for i, h in enumerate(every) if i not in gone], text)
        self.assertEqual(bounty.sort_out(outs("0.0.0.0/0")).unchecked, ["0.0.0.0/0"])

    def test_one_named_host_below_an_excluded_wildcard_is_the_hunters_decision(self):
        plan = bounty.sort_out(ins("app.example.com", "other.org") + outs("*.example.com"))
        self.assertEqual((list(plan.targets), [o.entry for o in plan.offers]), (["other.org"], ["app.example.com"]))
        self.assertEqual(plan.choose({"other.org"}), (["other.org"], ["*.example.com"]))
        self.assertEqual(plan.choose({"app.example.com"}), (["app.example.com"], []))

    def test_an_exclusion_is_not_lifted_where_another_target_reaches_further(self):
        plan = bounty.sort_out(ins("app.dev.example.com", "*.example.com") + outs("*.dev.example.com"))
        self.assertEqual((list(plan.targets), plan.offers), (["*.example.com"], []))
        self.assertEqual(allowed(plan, "www.example.com", "app.dev.example.com"), ["www.example.com"])

    def test_an_unticked_host_does_not_come_back_through_a_wildcard(self):
        plan = bounty.sort_out(ins("*.example.com", "www.example.com"))
        self.assertEqual(plan.choose({"*.example.com"}), (["*.example.com"], ["www.example.com"]))

    def test_no_choice_reaches_an_excluded_host(self):
        """Every mix of entries, and every choice: what is plainly out of scope never passes."""
        import itertools
        some = ("example.com", "*.example.com", "www.example.com", "*.dev.example.com", "a.dev.example.com")
        for n, m in itertools.product((1, 2, 3), (1, 2)):
            for a in itertools.combinations(some, n):
                for b in itertools.combinations(some, m):
                    plan = bounty.sort_out(ins(*a) + outs(*b))
                    names = [*plan.targets, *(o.entry for o in plan.offers)]
                    for k in range(1, len(names) + 1):
                        for chosen in itertools.combinations(names, k):
                            s = Scope("x", "y", *plan.choose(set(chosen)))
                            lifted = [o.entry for o in plan.offers if o.entry in chosen]
                            for host in ("example.com", "www.example.com", "x.example.com", "dev.example.com", "a.dev.example.com", "b.dev.example.com"):
                                if any(Scope._excluded(host, x) for x in b) and host not in lifted:
                                    with self.assertRaises(ScopeError, msg=(a, b, chosen, host)):
                                        s.check(host)


class Reading(unittest.TestCase):
    def test_hackerones_file(self):
        text = "\ufeff" + HEAD + ('hackerone.test,URL,"Main app,\nwith a line break",true,true,,,,critical,,2017,2024\n'
                                  'support.hackerone.test,URL,"Hosted by a partner",false,false,,,,critical,"ruby,rails",2017,2023\n'
                                  'odd.hackerone.test,URL,,true,,,,,critical,,2017,2023\n'
                                  'com.example.app,GOOGLE_PLAY_APP_ID,,true,true,,,,critical,,2017,2023\n')
        plan = bounty.sort_out(bounty.read_text(text))
        self.assertEqual(plan.targets, {"hackerone.test": "Main app,\nwith a line break"})
        self.assertEqual(plan.exclude, ["support.hackerone.test", "odd.hackerone.test"])
        self.assertEqual(len(plan.others), 1)

    def test_a_broken_table_is_refused_whole(self):
        for text in ("identifier,asset_type\nexample.com,URL\n", HEAD + "example.com,URL,,true,true\n", HEAD + 'example.com,URL,"open\n'):
            with self.assertRaises(ScopeError):
                bounty.read_text(text)

    def test_pasted_lines_and_headings(self):
        plan = bounty.sort_out(bounty.read_text("In scope\n*.example.com\n\nOut of scope:\nblog.example.com\nIn-scope targets\nother.org", "shop.example.com"))
        self.assertEqual((list(plan.targets), plan.exclude), (["*.example.com", "other.org"], ["blog.example.com", "shop.example.com"]))
        plan = bounty.sort_out(bounty.read_text("*.example.com\nExclusions\nblog.example.com"))
        self.assertEqual((plan.exclude, plan.unchecked), (["blog.example.com"], []))

    def test_files(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "x"
            for data in (b"\xff\xfe\x00", b"example.com\n", b"{}", b"{\"in_scope\": 3, \"out_of_scope\": []}", b"x" * (bounty.LARGEST + 1)):
                path.write_bytes(data)
                with self.assertRaises(ScopeError):
                    bounty.read_file(path)

    def test_the_rules_to_read_first(self):
        found = bounty.important("Hello.\nPlease send at most 5 requests per second.\nNo automated tools.\x1b[31m\nBye.")
        self.assertEqual(found, ["Please send at most 5 requests per second.", "No automated tools."])

    def test_headers(self):
        self.assertEqual(bounty.check_header(" X-Bug-Bounty: me "), "X-Bug-Bounty: me")
        for bad in ("X", "X-A: b\nHost: c", "X A: b", "X-A: b,c", "-H: x", "X-A: ", "/etc/passwd"):
            with self.assertRaises(ScopeError, msg=bad):
                bounty.check_header(bad)


class Pace(unittest.TestCase):
    def test_a_limit_in_the_rules_lowers_the_start(self):
        for text, rate in (("At most 5 requests per second.", 5), ("max 3 req/s", 3), ("2 rps", 2), ("120 requests per minute", 2), ("60 rpm", 1), ("10 requests/minute", 1),
                           ("4 HTTP requests a second", 4), ("5 requests per second, 2 requests per second on the API", 2), ("0 requests per second", 1), ("1.5 requests per second", 1)):
            self.assertEqual(bounty.allowed_rate(text), rate, text)

    def test_nothing_in_the_rules_raises_it(self):
        for text in ("", "Be gentle.", "50 requests per second", "1,000 requests per second", "Reward: 5 to 10 per second report"):
            self.assertEqual(bounty.allowed_rate(text), bounty.RATE, text)


class Home(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.home = pathlib.Path(d.name) / "engagements"
        for what, name, value in ((settings, "PATH", pathlib.Path(d.name) / "config/settings.json"), (window, "HOME", self.home)):
            p = mock.patch.object(what, name, value)
            p.start()
            self.addCleanup(p.stop)


class Keeping(Home):
    program = bounty.Program("HackerOne", "Acme", "https://hackerone.com/acme", ins("*.example.com", "example.com") + outs("pay.example.com"), "At most 5 requests per second.")

    def begin(self, **more):
        plan = bounty.sort_out(self.program.entries)
        return bounty.begin(self.home, self.program, plan, plan.targets, **more)

    def test_services_are_asked_no_faster_than_the_program_allows(self):
        s = spaces.Space(self.begin(rate=5))
        self.addCleanup(s.close)
        tool = s.tool_home / "fingerprintx"
        tool.write_text('#!/bin/sh\ndate +%s.%N\n')
        tool.chmod(0o755)
        with mock.patch.object(spaces, "PATH", f"{spaces.HOME}:{spaces.PATH}"):
            record = s.run(1, ["fingerprintx", "-l", spaces.TARGETS, "--json", "--fast"], ["a.example.com:1", "b.example.com:2", "c.example.com:3"], 20)
        self.assertEqual(record["result"], "exit 0")
        at = [float(t) for t in s.output(1).split()]
        self.assertEqual(len(at), 3)
        self.assertGreater(at[2] - at[0], 0.75)       # it opens up to 2 connections to each port

    def test_the_workspace_has_the_scope_and_the_rules(self):
        s = spaces.Space(self.begin(header="X-Bug-Bounty: me", rate=5))
        self.addCleanup(s.close)
        self.assertEqual((s.scope.targets, s.scope.exclude), (["*.example.com", "example.com"], ["pay.example.com"]))
        self.assertIn("https://hackerone.com/acme", s.scope.authorisation)
        self.assertEqual(s.folder.stat().st_mode & 0o077, 0)
        r = core.Recon(s)
        self.assertEqual((r.rate, r.program["header"]), (5, "X-Bug-Bounty: me"))
        self.assertEqual(r.cazo_domains(), [])
        r.begin()
        r.feed(core.FIRST[1], json.dumps({"host": "example.com", "a": ["93.184.216.34"]}))
        r.approve({"example.com"}, "quick", "100")
        r.feed(core.SECOND[0], json.dumps({"host": "example.com", "ip": "93.184.216.34", "port": 443}))
        r.feed(core.SECOND[0], json.dumps({"host": "example.com", "ip": "93.184.216.34", "port": 22}))
        r.feed(core.SECOND[1], json.dumps({"input": "example.com:443", "scheme": "https", "status_code": 200}))
        argv, targets = r.command(core.SECOND[2])       # sends no header, so it must not ask a web server
        self.assertEqual((argv[-1], targets), ("--fast", ["example.com:22"]))
        checks = pathlib.Path(self.home) / "checks"
        (checks / "http").mkdir(parents=True)
        for name, text in (("plain", "http:\n  - raw:\n"), ("mixed", "http:\n  - raw:\njavascript:\n  - code: |\n"), ("digest", "http:\n    digest-username: a\n"),
                           ("bare", "http:\n  - raw:\n      - |+\n        GET / HTTP/1.0\n"),
                           ("hidden", "http:\n  - raw:\n      - |+\n        GET /  HTTP/1.1\n        Host: a\n\n        GET /b HTTP/1.1\n\n    unsafe: true\n"),
                           ("two", "http:\n  - raw:\n      - |\n        GET / HTTP/1.1\n\n      - | # then\n        GET /b HTTP/1.1\n\n    unsafe: true\n")):
            (checks / f"http/{name}.yaml").write_text(text)
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(program, "TEMPLATES", str(checks)).start()
        for stage in (core.SECOND[1], core.SECOND[3]):
            argv, _ = r.command(stage)
            self.assertEqual(argv[argv.index("-H") + 1], "X-Bug-Bounty: me")
            self.assertEqual(argv[argv.index("-rl") + 1], "2" if stage.key == "web" else "1")
        self.assertEqual(argv[argv.index("-rld") + 1], "200ms")
        self.assertEqual(argv[argv.index("-ept") + 1], "tcp,javascript,websocket")   # Nuclei can't put the header in these
        out = argv[argv.index("-et") + 1].split(",")
        self.assertEqual([f.removeprefix(f"{checks}/") for f in out], ["network", "javascript", "websocket", "http/bare.yaml", "http/digest.yaml", "http/hidden.yaml", "http/mixed.yaml"])
        r.program["header"] = ""
        self.assertNotIn("-ept", r.command(core.SECOND[-1])[0])

    def test_reading_again_updates_the_scope_and_keeps_the_old_one(self):
        folder = self.begin()
        (folder / "findings.json").write_text("[]")
        self.program = bounty.Program("HackerOne", "Acme", "https://hackerone.com/acme", ins("example.com"))
        self.assertEqual(self.begin(), folder)
        self.assertEqual(Scope.load(folder / "scope.toml").targets, ["example.com"])
        self.assertEqual(len(list(folder.glob("scope-until-*.toml"))), 1)
        self.assertTrue((folder / "findings.json").exists())

    def test_the_scope_does_not_change_while_recon_has_it_open(self):
        s = spaces.Space(self.begin())
        with self.assertRaises(spaces.Busy):
            self.begin()
        s.close()
        self.assertTrue((s.folder / "scope.toml").exists())

    def test_another_client_with_this_name_is_not_touched(self):
        (self.home / "acme").mkdir(parents=True)
        (self.home / "acme/scope.toml").write_text("mine")
        self.assertEqual(self.begin().name, "acme-2")
        self.assertEqual((self.home / "acme/scope.toml").read_text(), "mine")

    def test_names_cannot_leave_the_folder(self):
        for name in ("../../etc", "/etc/x", "..", "\u202e", "é"):
            folder, _ = bounty.place(self.home, bounty.Program(name=name))
            self.assertEqual(folder.parent, self.home)
            self.assertRegex(folder.name, r"\A[a-z0-9][a-z0-9-]*\Z")

    def test_broken_rules_close_the_workspace(self):
        folder = self.begin()
        (folder / bounty.FILE).write_text("{")
        with self.assertRaises(ScopeError):
            bounty.load(folder)
        w = window.Window()
        with mock.patch.object(w, "tell") as told:
            w.open(folder)
        told.assert_called_once()
        self.assertIsNone(w.recon)
        spaces.Space(folder).close()        # and it isn't held


class Served(Home):
    def setUp(self):
        super().setUp()
        self.server = Fake()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.one, self.crowd = platforms.ALL[:2]
        for p, part in ((self.one, "/h1"), (self.crowd, "/bc")):
            m = mock.patch.object(type(p), "base", self.server.url + part)
            m.start()
            self.addCleanup(m.stop)

    def keys(self):
        self.one.save(*HACKERONE.split(":"))
        self.crowd.save(BUGCROWD)


class Asking(Served):
    def test_the_real_addresses(self):
        mock.patch.stopall()
        for p in platforms.ALL:
            self.assertRegex(p.base, r"\Ahttps://(api\.hackerone\.com|hacker-api\.bugcrowd\.com|hacker-api\.eu\.bugcrowd\.net)/v1")

    def test_keys_are_private_files(self):
        self.keys()
        for p in (self.one, self.crowd):
            self.assertEqual(p.key_path().stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.one.saved(), HACKERONE)
        self.crowd.save(BUGCROWD.removeprefix("Token "))
        self.assertEqual(self.crowd.saved(), BUGCROWD)
        for bad in (("", "secret-token"), ("me", "short"), ("me", "a b c d e f g"), ("me", "secret\nX: token"), ("me", "sécret-token")):
            with self.assertRaises(platforms.PlatformError):
                self.one.save(*bad)
        self.one.key_path().chmod(0o644)
        with self.assertRaises(platforms.PlatformError):
            self.one.saved()
        self.one.forget()
        self.assertIsNone(self.one.saved())

    def test_hackerone(self):
        self.keys()
        self.server.more["acme"] = {"bookmarked": True, "number_of_reports_for_user": 3, "started_accepting_at": "2026-11-01T00:00:00Z", "fast_payments": True, "offers_bounties": None}
        found = self.one.programs()
        self.assertEqual((len(found), [p.open for p in found[:3]], found[1].pays), (150, [True, False, True], True))
        self.assertEqual(found[0], platforms.Listed("acme", "Acme", "https://hackerone.com/acme", True, None, True, "2026-11-01", 3, "", ["Pays fast"]))
        p = self.one.program("acme")
        self.assertEqual((p.key, p.number, p.currency, p.needs), ("hackerone", "acme", "USD", []))
        self.assertEqual(p.rewards, [["Core", [["critical", 7500, 15000], ["high", 2500, 5000], ["medium", 500, 1500], ["low", 100, 250]]]])
        self.assertEqual((p.unwanted[0], p.news), (["Rate limiting", "Missing limits on pages without a login"], [["New assets", "We added api.acme.test.", "2026-12-01"]]))
        self.assertEqual((p.weaknesses[1], p.questions[0]["label"], p.questions[0]["required"]), (["67", "SQL Injection"], "Test account", True))
        self.assertEqual((p.entries[0].number, p.entries[0].pays, p.entries[0].most, p.entries[1].pays), ("1", True, "critical", False))
        plan = bounty.sort_out(p.entries)
        self.assertEqual((len(plan.targets), plan.exclude, len(plan.others)), (121, ["blog.acme.test"], 1))      # both pages were read
        self.assertIn("X-Bug-Bounty", p.rules)
        self.assertEqual((p.link, p.alerts), ("https://hackerone.com/acme", []))
        self.assertEqual({h["Host"] for _, _, h in self.server.requests}, {self.server.url[7:]})

    def test_a_program_may_have_no_table_and_no_lists(self):
        self.keys()
        self.server.table = None
        self.server.lists = {k: [] for k in self.server.lists}
        p = self.one.program("acme")
        self.assertEqual((p.rewards, p.unwanted, p.news, p.weaknesses, p.questions), ([], [], [], [], []))

    def test_reports_that_were_sent(self):
        self.keys()
        one, two, three = self.one.reports()
        self.assertEqual((one.title, one.state, one.severity, one.program, one.waits), ("Stored XSS in comments", "triaged", "high", "acme", False))
        self.assertTrue(two.waits)
        self.assertEqual((three.paid, three.link), ([(8000, "USD")], "https://hackerone.com/reports/13"))
        a = self.server.reports[2]["relationships"]["bounties"]["data"][0]["attributes"]
        a |= {"awarded_amount": "7000.00", "awarded_bonus_amount": None, "awarded_currency": "EUR"}
        self.assertEqual(self.one.reports()[2].paid, [(7000, "EUR")])
        crowd, = self.crowd.reports()
        self.assertEqual((crowd.state, crowd.severity, crowd.day, crowd.link), ("not-applicable", "medium", "2026-11-02", "https://bugcrowd.com/submissions"))

    def test_a_gateway_or_a_pause_is_said(self):
        self.keys()
        self.server.acme |= {"gateway": True, "submission_state": "paused"}
        self.assertEqual(len(self.one.program("acme").alerts), 2)

    def test_bugcrowd(self):
        self.keys()
        found, = self.crowd.programs()
        self.assertEqual((found.number, found.name, found.about, found.pays, found.tags), (ENGAGEMENT, "Acme", "Hack us", None, ["Bug bounty"]))
        p = self.crowd.program(ENGAGEMENT)
        plan = bounty.sort_out(p.entries)
        self.assertEqual((list(plan.targets), plan.exclude, [o.entry for o in plan.offers]), (["www.acme.test"], ["pay.acme.test"], ["*.acme-dev.test"]))
        self.assertEqual(p.link, "https://bugcrowd.com/engagements/acme-og")
        self.assertIn("No automated scanning", p.rules)
        self.assertEqual((p.rewards, p.currency), ([["", [["critical", 2500, 5000], ["high", 1000, 1500]]]], ""))    # it doesn't say which currency
        self.assertEqual((p.unwanted, p.news[0][0]), ([["server security misconfiguration: clickjacking", ""]], "New shop"))

    def test_a_paused_program_gives_nothing(self):
        self.keys()
        for t in self.server.engagement["in_scope"]:
            t["value"] = "REDACTED"
        with self.assertRaisesRegex(ScopeError, "paused"):
            self.crowd.program(ENGAGEMENT)

    def test_a_key_does_not_follow_a_redirect(self):
        self.keys()
        self.server.answer = 302, {"Location": self.server.url + "/other"}, b""
        with self.assertRaises(platforms.PlatformError):
            self.one.programs()
        self.assertEqual(len(self.server.requests), 1)

    def test_bad_answers_give_nothing(self):
        self.keys()
        for answer, said in (((401, {}, b""), "didn't accept"), ((429, {"Retry-After": "7"}, b"Retry later"), "in 7 seconds"), ((500, {}, b"<html>"), "status 500"),
                             ((403, {}, {"errors": [{"code": "x", "detail": "identity\x1b[31m not verified"}]}), "identity not verified"),
                             ((200, {}, b"<html>"), "can't be read"), ((200, {}, b"[]"), "can't be read"), ((200, {}, {"data": [{}]}), "doesn't know"),
                             ((200, {}, {"data": None}), "doesn't know"), ((200, {}, {"data": {"attributes": {}}}), "doesn't know")):
            self.server.answer = answer
            for p in (self.one, self.crowd):
                for ask in (p.programs, p.reports, lambda: p.program("acme")):
                    with self.assertRaises(platforms.PlatformError) as e:
                        ask()
                    self.assertNotIn("secret", str(e.exception))
            self.assertIn(said, str(e.exception), answer)

    def test_a_scope_without_a_clear_yes_is_out(self):
        self.keys()
        self.server.scopes[0]["attributes"]["eligible_for_submission"] = "true"
        self.assertFalse(self.one.program("acme").entries[0].inside)
        del self.server.scopes[0]["attributes"]["eligible_for_submission"]
        with self.assertRaises(platforms.PlatformError):
            self.one.program("acme")


class Changes(Home):
    program = Keeping.program
    begin = Keeping.begin

    def test_what_changed(self):
        new = ins("*.example.com", "new.example.org") + outs("example.com", "blog.example.com")
        self.assertEqual(bounty.changes(self.program.entries, new), [
            ("New in scope", "new.example.org"), ("Now out of scope", "example.com"), ("Newly out of scope", "blog.example.com"), ("No longer listed as out of scope", "pay.example.com")])
        self.assertEqual(bounty.changes(self.program.entries, list(reversed(self.program.entries))), [])

    def test_a_program_keeps_what_was_chosen_for_it(self):
        plan = bounty.sort_out(self.program.entries)
        bounty.begin(self.home, self.program, plan, ["*.example.com"])
        known = bounty.known(self.home, self.program)
        self.assertEqual((known["left"], known["entries"]), (["example.com"], self.program.entries))
        again = bounty.sort_out(self.program.entries + ins("new.example.org"))
        self.assertEqual(bounty.picked(again, known), {"*.example.com", "new.example.org"})
        self.assertEqual(bounty.picked(plan, None), {"*.example.com", "example.com"})

    def test_a_program_is_known_by_its_number(self):
        a = bounty.Program("HackerOne", "Acme", "https://hackerone.com/acme", ins("example.com"), key="hackerone", number="acme")
        folder = bounty.begin(self.home, a, bounty.sort_out(a.entries), ["example.com"])
        a.name = "Acme Payments"
        self.assertEqual(bounty.place(self.home, bounty.Program(name="Acme", platform="HackerOne", key="hackerone", number="other"))[1], False)
        self.assertEqual(folder.name, "acme")

    def test_folders_from_the_first_version_still_open(self):
        folder = self.begin()
        old = json.loads((folder / bounty.FILE).read_text())
        for k in ("key", "number", "currency", "rewards", "unwanted", "news", "weaknesses", "questions", "needs", "left", "entries"):
            del old[k]
        (folder / bounty.FILE).write_text(json.dumps(old))
        p = bounty.load(folder)
        self.assertEqual((p["entries"], p["rewards"], p["number"]), ([], [], ""))
        self.assertEqual([m["name"] for m in bounty.mine(self.home)], ["Acme"])
        self.assertEqual(drafts.check(drafts.Draft(target="www.example.com"), p, Scope.load(folder / "scope.toml"))[1], [])

    def test_the_list_of_bounties(self):
        self.assertEqual(bounty.mine(self.home / "none"), [])
        folder = self.begin()
        (self.home / "client").mkdir()
        (self.home / "broken").mkdir()
        (self.home / "broken" / bounty.FILE).write_text("{")
        one, = bounty.mine(self.home)
        self.assertEqual((one["folder"], one["hosts"]), (folder, None))
        (folder / "recon.json").write_text(json.dumps({"started": "2026-12-20T10:00:00", "hosts": {"a": {"state": "live"}, "b": {"state": "gone"}}, "issues": [1, 2]}))
        one, = bounty.mine(self.home)
        self.assertEqual((one["hosts"], one["issues"], one["scanned"]), (1, 2, "2026-12-20"))


GOOD = {"title": "Anyone can read invoices", "target": "https://www.acme.test/api/invoices?id=2", "severity": "high", "weakness": "67", "summary": "The number is not checked.",
        "steps": "1. Open https://www.acme.test/api/invoices?id=2\n2. The invoice of another customer appears.", "impact": "All invoices of all customers can be read.",
        "evidence": "HTTP/1.1 200 OK", "answers": {"4242": "hunter+test"}}


class Reports(Served):
    def setUp(self):
        super().setUp()
        self.keys()
        self.server.scopes = self.server.scopes[:4]
        p = self.one.program("acme")
        self.folder = bounty.begin(self.home, p, bounty.sort_out(p.entries), ["*.acme.test"])
        self.server.requests.clear()

    def program(self):
        return bounty.load(self.folder)

    def draft(self, **more):
        return drafts.save(self.folder, drafts.Draft(**GOOD | more))

    def check(self, **more):
        return drafts.check(drafts.Draft(**GOOD | more), self.program(), Scope.load(self.folder / "scope.toml"))

    def test_drafts_are_kept(self):
        a, b = self.draft(), self.draft(title="Another one")
        self.assertEqual((a.number, b.number), (1, 2))
        self.assertEqual(drafts.load(self.folder, 1), a)
        self.assertEqual((self.folder / "reports").stat().st_mode & 0o077, 0)
        (self.folder / "reports/003.json").write_text('{"title": 5}')
        self.assertEqual({d.number for d in drafts.every(self.folder)}, {1, 2})
        drafts.delete(self.folder, a)
        self.assertEqual([d.number for d in drafts.every(self.folder)], [2])

    def test_what_is_missing(self):
        self.assertEqual(self.check(), ([], []))
        missing, _ = drafts.check(drafts.Draft(), self.program(), Scope.load(self.folder / "scope.toml"))
        self.assertEqual(len(missing), 6)
        self.assertIn("An answer to: Test account", missing)

    def test_what_to_think_about(self):
        for more, said in (({"target": "https://blog.acme.test/"}, "can't confirm"), ({"target": "evil.test"}, "can't confirm"), ({"title": "Clickjacking on the login page"}, "doesn't reward"),
                           ({"evidence": "Cookie: session=1"}, "a cookie"), ({"evidence": "Authorization: Bearer abcdefgh12345"}, "a login header"),
                           ({"steps": GOOD["steps"] + "\nAKIAABCDEFGHIJKLMNOP"}, "an access key"), ({"summary": "-----BEGIN RSA PRIVATE KEY-----"}, "a private key"),
                           ({"answers": {"4242": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0"}}, "a token")):
            missing, hints = self.check(**more)
            self.assertEqual((missing, len(hints)), ([], 1), more)
            self.assertIn(said, hints[0])
        self.assertIn("similar", drafts.check(drafts.Draft(**GOOD), self.program(), Scope.load(self.folder / "scope.toml"), ["Anyone can read the invoices"])[1][0])
        e = self.program()["entries"]
        e[0].most, e[0].pays = "medium", False
        _, hints = drafts.check(drafts.Draft(**GOOD), self.program() | {"entries": e}, Scope.load(self.folder / "scope.toml"))
        self.assertIn("at most medium", hints[0])
        self.assertIn("pays no bounty", hints[1])

    def test_a_scan_result_alone_is_no_report(self):
        i = {"title": "Git Configuration", "host": "www.acme.test", "at": "https://www.acme.test/.git/config", "severity": "medium", "about": "A file is public.", "check": "git-config",
             "shown": ["[core]"]}
        d = drafts.from_issue(i)
        missing, _ = drafts.check(d, self.program(), Scope.load(self.folder / "scope.toml"))
        self.assertIn("The steps that show the bug, so that anyone can repeat them", missing)
        self.assertIn("What an attacker gains from it", missing)

    def test_text_from_a_target_stays_in_its_block(self):
        serious = drafts.Draft(summary="x", severity="high")
        self.assertIn("## Severity\n\nHigh", drafts.whole(serious))      # by email there is no field for it
        self.assertNotIn("Severity", drafts.whole(serious, "bugcrowd"))
        text = drafts.whole(drafts.Draft(evidence="```\n# Not a title\n````", target="a`b"))
        self.assertIn("`````\n```\n# Not a title\n````\n`````", text)
        self.assertIn("`a%60b`", text)

    def test_a_report_is_sent_once(self):
        d = self.draft()
        self.assertEqual(drafts.send(self.folder, d, self.program(), self.one), "1337")
        a = self.server.posted[0]["data"]["attributes"]
        self.assertEqual({k: a[k] for k in ("team_handle", "title", "severity_rating", "weakness_id", "structured_scope_id", "impact")},
                         {"team_handle": "acme", "title": GOOD["title"], "severity_rating": "high", "weakness_id": 67, "structured_scope_id": 1, "impact": GOOD["impact"]})
        self.assertEqual(a["custom_field_values"], [{"custom_field_attribute_id": 4242, "value": "hunter+test"}])
        self.assertNotIn(GOOD["impact"], a["vulnerability_information"])
        self.assertNotIn("secret", json.dumps(self.server.posted))
        self.assertEqual((drafts.load(self.folder, 1).state, drafts.load(self.folder, 1).sent), ("sent", "1337"))
        d.state = "draft"       # another window with an old copy
        with self.assertRaises(ScopeError):
            drafts.send(self.folder, d, self.program(), self.one)
        self.assertEqual(len(self.server.posted), 1)

    def test_a_refused_report_stays_a_draft(self):
        self.server.posting = 422, {"errors": [{"detail": "title is too short"}]}
        with self.assertRaisesRegex(platforms.PlatformError, "too short"):
            drafts.send(self.folder, self.draft(), self.program(), self.one)
        self.assertEqual((drafts.load(self.folder, 1).state, drafts.load(self.folder, 1).day), ("draft", ""))

    def test_nobody_knows_whether_it_arrived(self):
        for posting in ("hang up", (502, {}), (201, b"<html>"), (201, {"data": {}})):
            self.server.posting = posting
            d = self.draft()
            with self.assertRaises(platforms.Unsure):
                drafts.send(self.folder, d, self.program(), self.one)
            self.assertEqual(drafts.load(self.folder, d.number).state, "sending", posting)
            sent = len(self.server.posted)
            with self.assertRaises(ScopeError):
                drafts.send(self.folder, d, self.program(), self.one)
            self.assertEqual(len(self.server.posted), sent)
        drafts.settle(self.folder, d, False)
        self.assertEqual(drafts.load(self.folder, d.number).state, "draft")
        drafts.settle(self.folder, d, True)
        self.assertEqual(drafts.load(self.folder, d.number).state, "sent")

    def test_without_a_connection_nothing_was_sent(self):
        with mock.patch.object(type(self.one), "base", "http://127.0.0.1:1/h1"), self.assertRaises(platforms.PlatformError) as e:
            drafts.send(self.folder, self.draft(), self.program(), self.one)
        self.assertNotIsInstance(e.exception, platforms.Unsure)
        self.assertEqual(drafts.load(self.folder, 1).state, "draft")


class Pages(Served):
    def window(self, **more):
        w = window.Window(**more)
        w.resize(1100, 700)
        w.show()
        self.addCleanup(w.close)
        return w

    def spin(self, until):
        end = time.time() + 10
        while not until() and time.time() < end:
            base.app.processEvents()
            time.sleep(.01)
        self.assertTrue(until())

    @staticmethod
    def button(page, text):
        base.app.processEvents()        # new controls appear with the next turn of the loop
        return next(b for b in page.findChildren(QAbstractButton) if b.text() == text and not b.isHidden())

    @staticmethod
    def texts(page):
        return "\n".join(x.text() for x in page.findChildren(QLabel) if not x.isHidden())

    def small(self):
        """A program whose scope is short."""
        self.server.scopes = self.server.scopes[:4]

    def bounty(self):
        """A bounty that was started with a key."""
        self.keys()
        self.small()
        p = self.one.program("acme")
        return bounty.begin(self.home, p, bounty.sort_out(p.entries), ["*.acme.test"])

    def check_page(self, w):
        return w.bounty.stack.widget(bounty_page.CHECK)

    def test_from_a_program_to_the_approval(self):
        self.keys()
        w = self.window(bounty=True)
        b = w.bounty
        self.assertIs(w.pages.currentWidget(), b)
        self.spin(lambda: len(b.found) == 150)
        self.assertEqual(len(b.cards), bounty_page.CARDS)
        b.search.setText("acme")
        self.assertEqual(list(b.cards), ["acme"])
        b.cards["acme"].click()
        self.spin(lambda: b.stack.currentIndex() == bounty_page.CHECK)
        said = self.texts(self.check_page(w))
        for part in ("Send the header X-Bug-Bounty", "At most 5 requests per second", "blog.acme.test", "May be tested: 121", "Office network", "Rate limiting", "We added api.acme.test"):
            self.assertIn(part, said)
        b.header.setText("X-Bug-Bounty: me")
        self.assertEqual(b.rate.value(), 5)     # from the rules
        self.button(self.check_page(w), "Start this bounty").click()
        self.assertEqual(w.pages.currentIndex(), 1)
        r = w.recon
        self.assertEqual(r.space.scope.exclude, ["blog.acme.test"])
        self.assertIsNone(r.started)            # nothing starts by itself
        r.begin()
        r.feed(core.FIRST[0], json.dumps({"host": "www.acme.test"}))
        r.feed(core.FIRST[1], json.dumps({"host": "www.acme.test", "a": ["93.184.216.34"]}))
        r.finish(core.FIRST[1], "done")
        w.review()
        self.assertEqual(w.rate.maximum(), 5)
        w.count()
        self.assertFalse(w.yes.isEnabled())     # not before the hunter says that the rules allow it
        w.allowed.setChecked(True)
        self.assertTrue(w.yes.isEnabled())
        w.show_rules()
        self.assertIn("Welcome.", self.texts(w.side))
        w.go_back()
        self.assertIs(w.pages.currentWidget(), b)
        self.assertEqual(b.stack.currentIndex(), bounty_page.MINE)

    def test_the_filters(self):
        self.keys()
        self.server.more = {"other3": {"bookmarked": True, "offers_bounties": False}, "other4": {"number_of_reports_for_user": 2}}
        b = self.window(bounty=True).bounty
        self.spin(lambda: len(b.found) == 150)
        self.assertEqual([k[0] for k in b.kinds()], ["all", "pays", "starred", "known"])
        for kind, numbers in (("starred", ["other3"]), ("known", ["other4"])):
            b.kind = kind
            b.fill_grid()
            self.assertEqual(list(b.cards), numbers)
        b.kind = "all"
        b.fill_grid()
        self.button(b.stack.widget(bounty_page.PROGRAMS), "Show more of 150").click()
        self.assertEqual(len(b.cards), 2 * bounty_page.CARDS)

    def test_no_platform_is_asked_before_the_page_opens(self):
        self.keys()
        self.window()
        time.sleep(.2)
        self.assertEqual(self.server.requests, [])

    def test_a_key_is_asked_for_and_can_be_forgotten(self):
        w = self.window(bounty=True)
        b = w.bounty
        name, token = b.key_fields
        self.assertEqual(token.echoMode(), QLineEdit.EchoMode.Password)
        name.setText("hunter")
        token.setText("wrong-token")
        b.save_key.click()
        self.spin(lambda: "didn't accept" in b.error.text())
        b.forget()
        self.assertEqual(b.error.text(), "")
        self.assertIsNone(self.one.saved())
        base.app.processEvents()
        self.assertTrue(b.save_key.isVisible())

    def test_pasted_targets(self):
        w = self.window(bounty=True)
        b = w.bounty
        b.say("This doesn't look like an API key from HackerOne.")
        self.button(b.stack.widget(bounty_page.PROGRAMS), "Start without a key").click()
        self.assertFalse(b.talk.isVisibleTo(b))
        self.assertEqual(b.stack.currentIndex(), bounty_page.PASTE)
        b.pasted.setPlainText("*.example.com\n<b>bold</b>.example.com")
        b.read_pasted()
        self.assertIn("page or name first", b.error.text())
        b.source.setText("https://hackerone.com/acme?type=team")
        b.pasted_out.setPlainText("pay.example.com")
        b.read_pasted()
        self.assertEqual((b.stack.currentIndex(), b.program.name, b.program.platform), (bounty_page.CHECK, "acme", "HackerOne"))
        for x in self.check_page(w).findChildren(QLabel):
            self.assertEqual(x.textFormat(), window.Qt.TextFormat.PlainText, (type(x), x.text()))
        with mock.patch.object(window.subprocess, "Popen") as started:
            self.button(self.check_page(w), "Start in a sealed workspace").click()
        self.assertEqual(started.call_args[0][0], ["valcon-client", str(self.home / "acme")])
        self.assertEqual(w.pages.currentIndex(), 0)

    def test_with_nothing_chosen_there_is_nothing_to_open(self):
        w = self.window(bounty=True)
        b = w.bounty
        b.source.setText("Acme")
        b.pasted.setPlainText("example.com")
        b.read_pasted()
        self.assertTrue(b.go.isEnabled())
        b.boxes["example.com"].setChecked(False)
        self.assertFalse(b.go.isEnabled() or b.seal.isEnabled())

    def test_closing_while_a_platform_is_asked(self):
        self.keys()
        w = self.window(bounty=True)
        w.close()
        self.assertFalse(any(t.isRunning() for t in w.bounty.running))

    def test_an_answer_for_another_page_is_dropped(self):
        self.keys()
        b = self.window(bounty=True).bounty
        self.spin(lambda: b.found)
        b.pick("acme")
        b.show_tab(bounty_page.MINE)
        self.spin(lambda: not b.running)
        self.assertEqual(b.stack.currentIndex(), bounty_page.MINE)

    def test_changes_since_the_last_visit(self):
        folder = self.bounty()
        self.server.scopes += [scope(99, "URL", "new.acme.example")]
        w = self.window(bounty=True)
        b = w.bounty
        b.show_tab(bounty_page.MINE)
        self.assertEqual(b.mine_cards[folder].alarm, "")
        b.look.click()
        self.spin(lambda: b.fresh)
        self.assertEqual(b.mine_cards[folder].alarm, "1 change in its scope")
        self.button(b.mine_cards[folder], "See it").click()
        self.assertIn("New in scope:  new.acme.example", self.texts(self.check_page(w)))
        self.assertTrue(b.boxes["new.acme.example"].isChecked())
        self.assertEqual(Scope.load(folder / "scope.toml").targets, ["*.acme.test"])     # until the hunter takes it over
        self.button(self.check_page(w), "Use this scope and open").click()
        self.assertEqual(Scope.load(folder / "scope.toml").targets, ["*.acme.test", "new.acme.example"])

    def test_the_reports(self):
        folder = self.bounty()
        drafts.save(folder, drafts.Draft(title="Half written"))
        b = self.window(bounty=True).bounty
        b.show_tab(bounty_page.REPORTS)
        self.spin(lambda: b.sent)
        self.assertEqual({r.title for r in b.report_rows}, {"Half written", "Stored XSS in comments", "Open redirect after login", "Other people's invoices", "Reset link works twice"})
        self.assertEqual(next(r.title for r in b.report_rows[1:]), "Open redirect after login")       # it waits for the hunter
        b.search.setText("invoices")
        self.assertEqual([r.title for r in b.report_rows], ["Other people's invoices"])

    def editor(self, **draft):
        folder = self.bounty()
        w = self.window(bounty=True)
        self.assertTrue(w.bounty.write(folder, drafts.Draft(**draft)))
        self.server.requests.clear()
        return w, w.bounty.editor, folder

    def test_writing_a_report(self):
        w, e, folder = self.editor()
        self.assertFalse(e.go.isEnabled())
        self.assertEqual(drafts.every(folder), [])      # an empty one isn't kept
        for key in ("title", "target"):
            e.inputs[key].setText(GOOD[key])
        for key in ("summary", "steps", "impact", "evidence"):
            e.inputs[key].setPlainText(GOOD[key])
        e.severity.choose(drafts.SEVERITIES.index("high"))
        self.assertIn("$2,500", e.worth.text())
        self.assertFalse(e.go.isEnabled())
        e.answers["4242"].setText("hunter+test")
        self.assertEqual((e.missing, e.go.isEnabled(), e.go.text()), ([], True, "Send to HackerOne"))
        e.close_it()
        self.assertEqual(drafts.load(folder, 1).title, GOOD["title"])
        self.assertEqual(w.bounty.stack.currentIndex(), bounty_page.REPORTS)
        self.assertEqual(self.server.posted, [])

    def test_nothing_is_sent_without_the_tick(self):
        _, e, folder = self.editor(**GOOD)
        seen = []

        def answer(m):
            go = next(b for b in m.buttons() if b.text() == "Send")
            seen.append(go.isEnabled())
            if tick:
                m.checkBox().setChecked(True)
            seen.append(go.isEnabled())
            go.click()
            if not tick:
                m.reject()
        for tick in (False, True):
            with mock.patch.object(QMessageBox, "exec", answer):
                e.go.click()
            if not tick:
                self.assertFalse(e.sending)
                self.assertEqual(self.server.posted, [])
        self.assertEqual(seen, [False, False, False, True])
        self.assertTrue(e.sending)
        self.spin(lambda: not e.sending)
        self.assertEqual((len(self.server.posted), drafts.load(folder, 1).sent), (1, "1337"))
        self.assertFalse(e.go.isVisible())
        self.assertFalse(e.inputs["title"].isEnabled())
        self.assertIn("report 1337 on HackerOne", self.texts(e))

    def test_pictures_that_belong_to_a_report(self):
        _, e, folder = self.editor(**GOOD)
        self.assertEqual(e.pictures, {})
        (folder / "screenshots").mkdir()
        for n in ("a.png", "b.webm", ".hidden"):
            (folder / "screenshots" / n).write_bytes(b"x")
        (folder / "screenshots/link.png").symlink_to("/etc/hostname")
        e.fill()
        self.assertEqual(set(e.pictures), {"a.png", "b.webm"})
        e.pictures["a.png"].setChecked(True)
        with mock.patch.object(e, "agreed", return_value=True):
            e.go.click()
        self.spin(lambda: not e.sending)
        self.assertEqual(drafts.load(folder, 1).pictures, ["a.png"])
        self.assertIn("Add these files on its page: a.png", self.texts(e))
        self.assertNotIn("a.png", json.dumps(self.server.posted))

    def test_a_broken_connection_is_said(self):
        _, e, folder = self.editor(**GOOD)
        self.server.posting = "hang up"
        with mock.patch.object(e, "agreed", return_value=True):
            e.go.click()
        self.spin(lambda: not e.sending)
        self.assertIn("Did HackerOne get this report?", self.texts(e))
        self.assertFalse(e.go.isVisible())
        self.button(e, "It is not there").click()
        self.assertTrue(e.go.isVisible() and e.go.isEnabled())

    def test_without_a_key_the_text_is_copied(self):
        _, e, _ = self.editor(**GOOD)
        self.one.forget()
        e.fill()
        self.assertEqual(e.go.text(), "Copy and open the page")
        with mock.patch("valcon_recon.report_page.QDesktopServices.openUrl") as opened:
            e.go.click()
        self.assertEqual(opened.call_args[0][0].toString(), "https://hackerone.com/acme")
        self.assertIn("## Steps to reproduce", base.app.clipboard().text())
        self.assertIn("## Impact", base.app.clipboard().text())
        self.assertEqual(self.server.posted, [])

    def test_words_survive_closing_the_window(self):
        w, e, folder = self.editor()
        e.inputs["title"].setText("Written just before closing")
        w.close()
        self.assertEqual(drafts.load(folder, 1).title, "Written just before closing")

    def test_the_preview_loads_nothing(self):
        p = hunt_look.Preview()
        with mock.patch.object(hunt_look.Preview, "isVisible", return_value=True):
            p.show_text("# T\n\n![x](/etc/hostname) <img src='file:///etc/hostname'> [link](file:///etc/passwd)")
        self.assertFalse(p.openLinks() or p.openExternalLinks())
        for name in ("/etc/hostname", "file:///etc/hostname", "https://example.com/x.png"):
            self.assertIsNone(p.loadResource(2, QUrl(name)))

    def test_from_a_lead_to_a_report_and_back(self):
        folder = self.bounty()
        w = self.window()
        w.open(folder)
        i = {"id": 1, "title": "Git Configuration", "host": "www.acme.test", "at": "https://www.acme.test/.git/config", "severity": "medium", "about": "A file is public.",
             "check": "git-config", "shown": ["[core]"]}
        w.write_about(i)
        e = w.bounty.editor
        self.assertIs(w.pages.currentWidget(), w.bounty)
        self.assertIn("It began with a scan's result", self.texts(e))
        self.assertTrue(e.missing)
        e.inputs["impact"].setPlainText("The source code can be downloaded.")
        e.close_it()
        self.assertEqual(w.pages.currentIndex(), 1)
        w.write_about(i)        # the same one again
        self.assertEqual(e.draft.number, 1)
        self.assertEqual(len(drafts.every(folder)), 1)


if __name__ == "__main__":
    unittest.main()
