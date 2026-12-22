"""HackerOne's and Bugcrowd's APIs on this machine, with the answers that their references document.

https://api.hackerone.com/hacker-resources and https://docs.bugcrowd.com/hacker-api/1.0.0/, read on 2026-12-22.
"""
import base64
import http.server
import json
from urllib.parse import parse_qs, urlsplit

HACKERONE, BUGCROWD = "hunter:secret-token-1", "Token abc123:secret-token-2"
ENGAGEMENT = "497f6eca-6276-4993-bfeb-53cbbbba6f08"


def scope(number, kind, name, ok=True, instruction=None):
    return {"id": str(number), "type": "structured-scope", "attributes": {
        "asset_type": kind, "asset_identifier": name, "eligible_for_bounty": ok, "eligible_for_submission": ok, "instruction": instruction,
        "max_severity": "critical", "created_at": "2026-01-01T00:00:00.000Z", "updated_at": "2026-01-01T00:00:00.000Z"}}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        s, url = self.server, urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        s.requests.append((url.path, query, dict(self.headers)))
        if s.answer:
            status, headers, body = s.answer
            return self.send(status, body, headers)
        one = "Basic " + base64.b64encode(HACKERONE.encode()).decode()
        if self.headers.get("Authorization") != (one if url.path.startswith("/h1") else BUGCROWD):
            return self.send(401, {"errors": [{"status": 401, "detail": "no"}]})
        found = getattr(self, "h1" if url.path.startswith("/h1") else "bc")(url.path[3:], query)
        self.send(*(200, found) if found else (404, {"errors": [{"detail": "not here"}]}))

    def send(self, status, body, headers=()):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        for k, v in dict(headers).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def h1(self, path, query):
        s = self.server
        n, size = int(query.get("page[number]", 1)), int(query.get("page[size]", 25))

        def page(items):
            more = {"next": "http://evil.test/steal"} if n * size < len(items) else {}
            return {"data": items[(n - 1) * size:n * size], "links": more}
        if path == "/programs":
            return page([{"id": i, "type": "program", "attributes": {"handle": h, "name": h.title(), "submission_state": state, "offers_bounties": True}}
                         for i, (h, state) in enumerate(s.programs)])
        if path == "/programs/acme":
            return {"data": {"id": 9, "type": "program", "attributes": s.acme}}
        if path == "/programs/acme/structured_scopes":
            return page(s.scopes)

    def bc(self, path, query):
        s = self.server
        attributes = {"code": "acme-og", "state": s.state, "name": "Acme", "tagline": "Hack us", "engagement_type": "bug_bounty"}
        one = {"id": ENGAGEMENT, "type": "engagement", "attributes": attributes, "links": {}}
        return {"/engagements": {"data": [one], "pagination": {"offset": 0, "limit": 100, "total_count": 1, "has_more": False}},
                f"/engagements/{ENGAGEMENT}": {"data": one},
                f"/engagements/{ENGAGEMENT}/brief": {"engagement_id": ENGAGEMENT, "name": "Acme", "description": "No automated scanning on checkout.",
                                                     "targets_overview": None, "additional_information": "Send User-Agent: bugcrowd."},
                f"/engagements/{ENGAGEMENT}/scope": s.engagement}.get(path)


class Fake(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_port}"
        self.requests, self.answer, self.state = [], None, "in_progress"
        self.programs = [("acme", "open"), ("sleepy", "paused")] + [(f"other{i}", "open") for i in range(148)]
        self.acme = {"handle": "acme", "name": "Acme", "submission_state": "open", "gateway": False, "introduction": None,
                     "policy": "Welcome.\nSend the header X-Bug-Bounty: your-name.\nAt most 5 requests per second.\nThank you."}
        self.scopes = [scope(1, "WILDCARD", "*.acme.test", instruction="Main site"), scope(2, "URL", "blog.acme.test", False),
                       scope(3, "GOOGLE_PLAY_APP_ID", "test.acme.app"), scope(4, "OTHER", "Office network")]
        self.scopes += [scope(10 + i, "URL", f"h{i}.acme2.test") for i in range(120)]
        self.engagement = {"engagement_id": ENGAGEMENT, "vrt_version": "1.14", "last_updated_at": None, "vrt_exclusions": [],
                           "in_scope": [{"id": "1", "type": "website", "value": "https://www.acme.test/", "description": "Shop", "target_group_name": "Main",
                                         "target_group_description": None, "categories": []},
                                        {"id": "2", "type": "android", "value": "Acme app", "description": None, "target_group_name": "Main", "categories": []},
                                        {"id": "3", "type": "other", "value": "*.acme-dev.test", "description": None, "target_group_name": "Main", "categories": []}],
                           "out_of_scope": [{"type": "website", "value": "pay.acme.test", "reason": "Third party"}]}
