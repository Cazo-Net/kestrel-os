#!/usr/bin/env python3
"""A local stand-in for the CAZO server, for tests only.

It runs no engine and contacts nothing: every scan, score and finding here is
invented. Run it by hand to try the command:

    python3 cli/tests/fake_server.py 8099
    VALCON_API_KEY=test-key-123 cli/valcon scan --server http://127.0.0.1:8099/api/v1 example.com
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

KEY = "test-key-123"
STEPS = [("queued", 0), ("running", 40), ("completed", 100)]
FINDINGS = [
    {"id": "f1", "severity": "low", "name": "Missing security header", "host": "www.example.com", "status": "open"},
    {"id": "f2", "severity": "critical", "name": "Exposed .env file", "host": "dev.example.com", "status": "open"},
]


class FakeServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.scans, self.by_idempotency, self.requests = {}, {}, []
        self.replies = []            # canned (status, headers, body) answers, used first
        self.drop_after_start = 0    # start the scan, then hang up without answering
        self.steps, self.findings = list(STEPS), list(FINDINGS)
        self.score = {"score": 41, "grade": "F"}
        self.coverage = "complete"

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}/api/v1"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, status, body, headers=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def handle_request(self):
        s = self.server
        url = urlsplit(self.path)
        path, query = url.path.removeprefix("/api/v1"), parse_qs(url.query)
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        s.requests.append((self.command, path, dict(self.headers), query, json.loads(body) if body else None))
        if s.replies:
            return self.answer(*s.replies.pop(0))
        if self.headers.get("X-API-Key") != KEY:
            return self.answer(401, {"detail": "Invalid API key"})
        if (self.command, path) == ("POST", "/scans"):
            once = self.headers.get("Idempotency-Key")
            scan_id = s.by_idempotency.setdefault(once, f"scan-{len(s.scans) + 1}")
            s.scans.setdefault(scan_id, {"domain": json.loads(body)["domain"], "step": 0})
            if s.drop_after_start:
                s.drop_after_start -= 1
                self.close_connection = True
                return None
            return self.answer(200, self.scan(scan_id))
        if path.startswith("/scans/"):
            scan_id = path.removeprefix("/scans/")
            if scan_id not in s.scans:
                return self.answer(404, {"detail": "Scan not found"})
            s.scans[scan_id]["step"] = min(s.scans[scan_id]["step"] + 1, len(s.steps) - 1)
            return self.answer(200, self.scan(scan_id))
        if path == "/security-score":
            return self.answer(200, s.score)
        if path == "/tracked-findings":
            return self.answer(200, s.findings)
        return self.answer(404, {"detail": "Not found"})

    do_GET = do_POST = handle_request

    def scan(self, scan_id):
        scan = self.server.scans[scan_id]
        status, progress = self.server.steps[scan["step"]]
        return {"id": scan_id, "domain": scan["domain"], "status": status, "progress": progress,
                "coverage_status": self.server.coverage if status == "completed" else None}


if __name__ == "__main__":
    server = FakeServer(int(sys.argv[1]) if len(sys.argv) > 1 else 8099)
    print(f"Fake CAZO server on {server.url}. API key: {KEY}", flush=True)
    server.serve_forever()
