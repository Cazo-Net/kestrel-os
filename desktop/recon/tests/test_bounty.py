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
from fake_platforms import BUGCROWD, ENGAGEMENT, HACKERONE, Fake  # noqa: E402

from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton  # noqa: E402

from valcon_ai.scope import Scope, ScopeError  # noqa: E402
from valcon_recon import bounty, bounty_page, platforms, recon as core, settings, space as spaces, window  # noqa: E402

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
        r.feed(core.SECOND[1], json.dumps({"host": "example.com", "port": 443, "protocol": "https", "tls": True}))
        for stage in core.SECOND[2:]:
            argv, _ = r.command(stage)
            self.assertEqual(argv[argv.index("-H") + 1], "X-Bug-Bounty: me")
            self.assertEqual(argv[argv.index("-rl") + 1], "5")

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


class Asking(Home):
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
        found = self.one.programs()
        self.assertEqual((len(found), found[0], found[1][2]), (150, ("acme", "Acme", "Pays bounties"), "Takes no reports now"))
        p = self.one.program("acme")
        plan = bounty.sort_out(p.entries)
        self.assertEqual((len(plan.targets), plan.exclude, len(plan.others)), (121, ["blog.acme.test"], 1))      # both pages were read
        self.assertIn("X-Bug-Bounty", p.rules)
        self.assertEqual((p.link, p.alerts), ("https://hackerone.com/acme", []))
        self.assertEqual({h["Host"] for _, _, h in self.server.requests}, {self.server.url[7:]})

    def test_a_gateway_or_a_pause_is_said(self):
        self.keys()
        self.server.acme |= {"gateway": True, "submission_state": "paused"}
        self.assertEqual(len(self.one.program("acme").alerts), 2)

    def test_bugcrowd(self):
        self.keys()
        self.assertEqual(self.crowd.programs(), [(ENGAGEMENT, "Acme", "Hack us")])
        p = self.crowd.program(ENGAGEMENT)
        plan = bounty.sort_out(p.entries)
        self.assertEqual((list(plan.targets), plan.exclude, [o.entry for o in plan.offers]), (["www.acme.test"], ["pay.acme.test"], ["*.acme-dev.test"]))
        self.assertEqual(p.link, "https://bugcrowd.com/engagements/acme-og")
        self.assertIn("No automated scanning", p.rules)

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
                for ask in (p.programs, lambda: p.program("acme")):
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


class Pages(Asking):
    def window(self, **more):
        w = window.Window(**more)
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
        return next(b for b in page.findChildren(QPushButton) if b.text() == text and not b.isHidden())

    @staticmethod
    def texts(page):
        return "\n".join(x.text() for x in page.findChildren(QLabel) if not x.isHidden())

    def test_from_a_program_to_the_approval(self):
        self.keys()
        w = self.window(bounty=True)
        b = w.bounty
        self.assertIs(w.pages.currentWidget(), b)
        self.spin(lambda: b.programs.count() == 150)
        b.search.setText("acme")
        self.assertEqual(b.programs.count(), 1)
        b.pick(b.programs.item(0))
        self.spin(lambda: b.currentIndex() == 1)
        said = self.texts(b.check)
        for part in ("Send the header X-Bug-Bounty", "At most 5 requests per second", "blog.acme.test", "May be tested: 121", "Office network"):
            self.assertIn(part, said)
        b.header.setText("X-Bug-Bounty: me")
        self.assertEqual(b.rate.value(), 5)     # from the rules
        self.button(b.check, "Create and open in Recon").click()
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

    def test_no_platform_is_asked_before_the_page_opens(self):
        self.keys()
        self.window()
        time.sleep(.2)
        self.assertEqual(self.server.requests, [])

    def test_a_key_is_asked_for_and_can_be_forgotten(self):
        w = self.window(bounty=True)
        b = w.bounty
        self.assertTrue(b.list_box.isHidden())
        from PySide6.QtWidgets import QLineEdit
        name, token = b.key_box.findChildren(QLineEdit)
        self.assertEqual(token.echoMode(), QLineEdit.EchoMode.Password)
        name.setText("hunter")
        token.setText("wrong-token")
        self.button(b.key_box, "Show my programs").click()
        self.spin(lambda: "didn't accept" in b.error.text())
        b.forget()
        self.assertFalse(b.key_box.isHidden())
        self.assertIsNone(self.one.saved())

    def test_pasted_targets(self):
        w = self.window(bounty=True)
        b = w.bounty
        b.pasted.setPlainText("*.example.com\n<b>bold</b>.example.com")
        b.read_pasted()
        self.assertIn("page or name first", b.error.text())
        b.source.setText("https://hackerone.com/acme?type=team")
        b.pasted_out.setPlainText("pay.example.com")
        b.read_pasted()
        self.assertEqual((b.currentIndex(), b.program.name, b.program.platform), (1, "acme", "HackerOne"))
        for x in b.check.findChildren(QLabel):
            self.assertEqual(x.textFormat(), window.Qt.TextFormat.PlainText)
        with mock.patch.object(window.subprocess, "Popen") as started:
            self.button(b.check, "Create and open sealed workspace").click()
        self.assertEqual(started.call_args[0][0], ["valcon-client", str(self.home / "acme")])
        self.assertEqual(w.pages.currentIndex(), 0)

    def test_with_nothing_chosen_there_is_nothing_to_open(self):
        w = self.window(bounty=True)
        b = w.bounty
        b.source.setText("Acme")
        b.pasted.setPlainText("example.com")
        b.read_pasted()
        b.check.findChildren(QCheckBox)[0].setChecked(False)
        self.assertFalse(b.go.isEnabled() or b.seal.isEnabled())

    def test_closing_while_a_platform_is_asked(self):
        self.keys()
        w = self.window(bounty=True)
        w.close()
        self.assertFalse(any(t.isRunning() for t in w.bounty.running))


if __name__ == "__main__":
    unittest.main()
