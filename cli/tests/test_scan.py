"""Tests for the valcon command, against tests/fake_server.py on this machine."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
from fake_server import KEY, FakeServer

PROGRAM = HERE.parent / "valcon"
loader = importlib.machinery.SourceFileLoader("valcon", str(PROGRAM))
valcon = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon", loader))
loader.exec_module(valcon)


class Stdin(io.StringIO):
    tty = False

    def isatty(self):
        return self.tty


class Case(unittest.TestCase):
    def setUp(self):
        self.server = FakeServer()
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        env = {"HOME": home.name, "XDG_CONFIG_HOME": home.name, "VALCON_API_KEY": KEY, "PATH": os.environ["PATH"]}
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.sleeps = []
        patch = mock.patch.object(valcon.Server.__init__, "__defaults__", (5, self.sleeps.append))
        patch.start()
        self.addCleanup(patch.stop)

    def run_it(self, *args, stdin="", tty=False):
        typed = Stdin(stdin)
        typed.tty = tty
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(sys, "stdin", typed):
            code = valcon.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def scan(self, *args, **kw):
        return self.run_it("scan", "--server", self.server.url, "--yes", *args, **kw)

    def sent(self, method, path):
        return [r for r in self.server.requests if r[:2] == (method, path)]


class ScanTests(Case):
    def test_shows_score_and_findings_worst_first(self):
        code, out, err = self.scan("Example.com")
        self.assertEqual(code, 0, err)
        self.assertIn("Security score: 41/100, grade F", out)
        self.assertIn("Open findings: 2 (1 critical, 1 low)", out)
        self.assertLess(out.index("Exposed .env"), out.index("Missing security header"))
        self.assertIn("running 40%", err)
        self.assertEqual(self.sent("POST", "/scans")[0][4], {"domain": "example.com", "scan_type": "full"})

    def test_json_is_clean_and_complete(self):
        code, out, _ = self.scan("example.com", "--json", "--type", "quick")
        data = json.loads(out)
        self.assertEqual((code, data["score"], len(data["findings"])), (0, 41, 2))
        self.assertEqual(self.sent("POST", "/scans")[0][4]["scan_type"], "quick")

    def test_results_are_asked_for_the_scanned_domain(self):
        self.scan("example.com")
        for path in ("/security-score", "/tracked-findings"):
            self.assertEqual(self.sent("GET", path)[0][3]["domain"], ["example.com"])

    def test_no_findings_and_no_score_are_stated(self):
        self.server.findings, self.server.score = [], {"score": None, "grade": None}
        _, out, _ = self.scan("example.com")
        self.assertIn("not rated", out)
        self.assertIn("Open findings: none", out)

    def test_partial_scan_is_not_shown_as_complete(self):
        self.server.coverage = "partial"
        self.assertIn("could not check everything", self.scan("example.com")[1])

    def test_failed_scan_shows_no_results(self):
        self.server.steps = [("queued", 0), ("failed", 10)]
        code, out, err = self.scan("example.com")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("ended as failed", err)

    def test_resume_does_not_start_a_new_scan(self):
        self.scan("example.com")
        code, out, _ = self.scan("--resume", "scan-1")
        self.assertEqual((code, len(self.sent("POST", "/scans"))), (0, 1))
        self.assertIn("41/100", out)

    def test_hostile_text_cannot_control_the_terminal(self):
        self.server.findings = [{"id": "x", "severity": "high", "name": "a\x1b[2Jb\u202ec\nd", "host": "h\r", "status": "open"}]
        _, out, _ = self.scan("example.com")
        self.assertNotRegex(out, "[\x1b\r\u202e]")
        self.assertIn("a [2Jb c d", out)

    def test_timeout_says_how_to_continue(self):
        self.server.steps = [("running", 5)]
        clock = iter([0, 0, 10 ** 6, 10 ** 6, 10 ** 6])
        with mock.patch.object(valcon.time, "monotonic", lambda: next(clock)), \
                mock.patch.object(valcon.wait_for, "__defaults__", (lambda: 10 ** 6,)):
            code, _, err = self.scan("example.com")
        self.assertEqual(code, 1)
        self.assertIn("still running", err)
        self.assertIn("valcon scan --resume scan-1", err)


class ErrorTests(Case):
    def test_refusals_are_explained_and_not_retried(self):
        cases = [(401, "Invalid API key", "valcon login"), (402, {"message": "Out of credits"}, "Out of credits"),
                 (403, {"msg": "example.com is not in scope"}, "example.com is not in scope"),
                 (422, [{"msg": "Bad domain"}], "Bad domain")]
        for status, detail, expected in cases:
            with self.subTest(status):
                self.server.requests.clear()
                self.server.replies = [(status, {"detail": detail})]
                code, out, err = self.scan("example.com")
                self.assertEqual((code, out, len(self.server.requests)), (1, "", 1))
                self.assertIn(expected, err)

    def test_busy_server_is_retried_after_the_time_it_names(self):
        self.server.replies = [(429, {"detail": "slow down"}, {"Retry-After": "7"}), (503, {})]
        self.assertEqual(self.scan("example.com")[0], 0)
        self.assertEqual(self.sleeps[:2], [7, 4])

    def test_long_retry_after_stops_with_the_time(self):
        self.server.replies = [(429, {}, {"Retry-After": "3600"})]
        code, _, err = self.scan("example.com")
        self.assertEqual((code, self.sleeps), (1, []))
        self.assertIn("3600 seconds", err)

    def test_lost_answer_does_not_start_a_second_scan(self):
        self.server.drop_after_start = 2
        self.assertEqual(self.scan("example.com")[0], 0)
        keys = {r[2]["Idempotency-Key"] for r in self.sent("POST", "/scans")}
        self.assertEqual((len(self.sent("POST", "/scans")), len(keys), len(self.server.scans)), (3, 1, 1))

    def test_never_answered_start_warns_that_it_may_have_started(self):
        self.server.drop_after_start = 99
        code, _, err = self.scan("example.com")
        self.assertEqual(code, 1)
        self.assertIn("may have started", err)

    def test_missing_score_is_a_note_not_a_guess(self):
        real = valcon.Server.call

        def call(server, method, path, **kw):
            if path == "/security-score":
                raise valcon.ValconError("Your CAZO plan does not allow this scan.")
            return real(server, method, path, **kw)

        with mock.patch.object(valcon.Server, "call", call):
            code, out, _ = self.scan("example.com")
        self.assertEqual(code, 0)
        self.assertIn("not rated", out)
        self.assertIn("The score is not available", out)

    def test_answers_that_are_not_the_api(self):
        for body in (b"<html>", [], {"id": 5}):
            with self.subTest(body):
                self.server.replies = [(200, body)]
                self.assertEqual(self.scan("example.com")[0], 1)


class SafetyTests(Case):
    def test_nothing_starts_without_a_yes(self):
        for answer, tty in (("n\n", True), ("\n", True), ("", True), ("y\n", False)):
            with self.subTest(answer=answer, tty=tty):
                code, _, _ = self.run_it("scan", "--server", self.server.url, "example.com", stdin=answer, tty=tty)
                self.assertEqual((code, self.server.requests), (1, []))

    def test_yes_at_the_prompt_starts(self):
        code, _, _ = self.run_it("scan", "--server", self.server.url, "example.com", stdin="y\n", tty=True)
        self.assertEqual((code, len(self.server.scans)), (0, 1))

    def test_redirect_is_refused_and_the_key_stays_home(self):
        other = FakeServer()
        threading.Thread(target=other.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        self.server.replies = [(302, {}, {"Location": other.url + "/scans"})]
        code, _, err = self.scan("example.com")
        self.assertEqual((code, other.requests), (1, []))
        self.assertIn("redirected", err)

    def test_server_address(self):
        for bad in (None, "", "http://cazo.example/api/v1", "ftp://x/", "https://", "https://u:p@x/", "https://[/",
                    "http://localhost.evil.example/", "https://x:abc/"):
            with self.subTest(bad), self.assertRaises(valcon.ValconError):
                valcon.server_url(bad)
        for good in ("https://cazo.example/api/v1/", "http://localhost:1/x", "http://127.0.0.1:8/x", "http://[::1]/x"):
            valcon.server_url(good)

    def test_there_is_no_default_server(self):
        code, _, err = self.run_it("scan", "--yes", "example.com")
        self.assertEqual(code, 1)
        self.assertIn("No server is set", err)

    def test_domains(self):
        self.assertEqual(valcon.domain_name(" WWW.Example.com. "), "www.example.com")
        self.assertEqual(valcon.domain_name("bücher.example"), "xn--bcher-kva.example")
        for bad in ("", "example", "https://example.com", "a b.com", "-a.com", "10.0.0.1", "a..com", "x" * 300 + ".com",
                    "example.com/../x"):
            with self.subTest(bad), self.assertRaises(valcon.ValconError):
                valcon.domain_name(bad)

    def test_login_saves_a_private_key_that_scan_uses(self):
        del os.environ["VALCON_API_KEY"]
        self.assertIn("valcon login", self.scan("example.com")[2])
        code, out, err = self.run_it("login", stdin=KEY + "\n")
        path = self.home / "valcon" / "api-key"
        self.assertEqual((code, path.stat().st_mode & 0o777), (0, 0o600))
        self.assertNotIn(KEY, out + err)
        self.assertEqual(self.scan("example.com")[0], 0)
        path.chmod(0o644)
        self.assertIn("chmod 600", self.scan("example.com")[2])

    def test_login_refuses_a_bad_key(self):
        for bad in ("", "short", "has space in it", "line\u2028break-key"):
            with self.subTest(bad):
                self.assertEqual(self.run_it("login", stdin=bad + "\n")[0], 1)
        self.assertFalse((self.home / "valcon").exists())


class ProgramTests(Case):
    def test_ctrl_c_leaves_the_scan_running_and_says_so(self):
        self.server.steps = [("running", 5)]
        p = subprocess.Popen([sys.executable, str(PROGRAM), "scan", "--yes", "--server", self.server.url, "example.com"],
                             stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        for _ in range(100):
            if self.sent("POST", "/scans"):
                break
            time.sleep(0.05)
        time.sleep(0.5)
        p.send_signal(signal.SIGINT)
        _, err = p.communicate(timeout=10)
        self.assertEqual(p.returncode, 130)
        self.assertIn("not cancelled", err)
        self.assertIn("--resume scan-1", err)


if __name__ == "__main__":
    unittest.main()
