"""HackerOne's and Bugcrowd's APIs on this machine, with the answers that their references document.

https://api.hackerone.com/hacker-resources and https://docs.bugcrowd.com/hacker-api/1.0.0/, read on 2026-12-22.
"""
import base64
import http.server
import json
from urllib.parse import parse_qs, urlsplit

HACKERONE, BUGCROWD = "hunter:secret-token-1", "Token abc123:secret-token-2"
ENGAGEMENT = "497f6eca-6276-4993-bfeb-53cbbbba6f08"


def scope(number, kind, name, ok=True, instruction=None, pays=None, most="critical"):
    return {"id": str(number), "type": "structured-scope", "attributes": {
        "asset_type": kind, "asset_identifier": name, "eligible_for_bounty": ok if pays is None else pays, "eligible_for_submission": ok, "instruction": instruction,
        "max_severity": most, "created_at": "2026-01-01T00:00:00.000Z", "updated_at": "2026-01-01T00:00:00.000Z"}}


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

    def do_POST(self):
        s, body = self.server, json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s.requests.append((urlsplit(self.path).path, {}, dict(self.headers)))
        s.posted.append(body)
        if s.posting == "hang up":
            self.close_connection = True
            return None
        if s.posting:
            return self.send(*s.posting)
        if self.headers.get("Authorization") != "Basic " + base64.b64encode(HACKERONE.encode()).decode() or self.path != "/h1/reports":
            return self.send(401, {"errors": [{"status": 401, "detail": "no"}]})
        self.send(201, {"data": {"id": "1337", "type": "report", "attributes": {"title": body["data"]["attributes"]["title"], "state": "new"}, "relationships": {}}})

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
            return page([{"id": i, "type": "program", "attributes": {"handle": h, "name": h.title(), "submission_state": state, "offers_bounties": True} | s.more.get(h, {})}
                         for i, (h, state) in enumerate(s.programs)])
        if path == "/me/reports":
            return page(s.reports)
        if path == "/programs/acme/bounty_table":
            return s.table and {"data": s.table}
        for name in ("scope_exclusions", "updates", "weaknesses", "custom_fields"):
            if path == f"/programs/acme/{name}":
                return page([{"id": str(n), "type": name, "attributes": a} for n, a in s.lists[name]])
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
                                                     "targets_overview": None, "additional_information": "Send User-Agent: bugcrowd.", "reward_range": s.range},
                f"/engagements/{ENGAGEMENT}/announcements": {"data": [{"id": "1", "type": "announcement", "attributes": {
                    "title": "New shop", "body": "The new shop is in scope.", "published_at": "2026-12-01T10:00:00Z"}}], "pagination": {"has_more": False}},
                "/submissions": {"data": s.submissions, "pagination": {"has_more": False}},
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
        self.more, self.posted, self.posting = {}, [], None
        self.table = {"id": "1", "type": "bounty-table", "attributes": {"description": None}, "relationships": {"bounty_table_rows": {"data": [
            {"id": "1", "type": "bounty-table-row", "attributes": {
                "name": "Core", "use_range": True, "low": 250, "low_minimum": 100, "medium": 1500, "medium_minimum": 500, "high": 5000, "high_minimum": 2500,
                "critical": 15000, "critical_minimum": 7500}}]}}}
        self.lists = {
            "scope_exclusions": [(1, {"category": "Rate limiting", "details": "Missing limits on pages without a login"}), (2, {"category": "Clickjacking", "details": None})],
            "updates": [(1, {"title": "New assets", "message": "We added api.acme.test.", "created_at": "2026-12-01T00:00:00.000Z"})],
            "weaknesses": [(60, {"name": "Cross-site Scripting (XSS) - Stored", "external_id": "cwe-79"}), (67, {"name": "SQL Injection", "external_id": "cwe-89"})],
            "custom_fields": [(4242, {"label": "Test account", "field_type": "Text", "required": True, "helper_text": "The account that you used.", "error_message": None})]}
        self.reports = [self.report(11, "Stored XSS in comments", "triaged", "high"), self.report(12, "Open redirect after login", "needs-more-info", "low"),
                        self.report(13, "Other people's invoices", "resolved", "critical", [("7500.00", "500.00")])]
        self.range = {"p1": {"min_cents": 250000, "max_cents": 500000}, "p2": {"min_cents": 100000, "max_cents": 150000}, "p3": None, "p4": None, "p5": None, "program_max_cents": 500000}
        self.submissions = [{"id": "aa", "type": "submission", "attributes": {
            "draft": False, "engagement_id": ENGAGEMENT, "title": "Reset link works twice", "severity": "p3_moderate", "state": "not_applicable", "submitted_at": "2026-11-02T00:00:00Z",
            "needs_your_action": False}, "links": {}}]
        self.engagement = {"engagement_id": ENGAGEMENT, "vrt_version": "1.14", "last_updated_at": None, "vrt_exclusions": [{"vrt_ids": [{"id": "server_security_misconfiguration.clickjacking"}], "exclusion_type": "out_of_scope", "all_targets": True, "notes": None}],
                           "in_scope": [{"id": "1", "type": "website", "value": "https://www.acme.test/", "description": "Shop", "target_group_name": "Main",
                                         "target_group_description": None, "categories": []},
                                        {"id": "2", "type": "android", "value": "Acme app", "description": None, "target_group_name": "Main", "categories": []},
                                        {"id": "3", "type": "other", "value": "*.acme-dev.test", "description": None, "target_group_name": "Main", "categories": []}],
                           "out_of_scope": [{"type": "website", "value": "pay.acme.test", "reason": "Third party"}]}

    @staticmethod
    def report(number, title, state, rating, bounties=(), program="acme", day="2026-12-0"):
        return {"id": str(number), "type": "report", "attributes": {"title": title, "state": state, "created_at": f"{day}{number % 9 + 1}T10:00:00.000Z"},
                "relationships": {"program": {"data": {"id": "9", "type": "program", "attributes": {"handle": program}}},
                                  "severity": {"data": {"id": "1", "type": "severity", "attributes": {"rating": rating}}},
                                  "bounties": {"data": [{"id": "1", "type": "bounty", "attributes": {"amount": a, "bonus_amount": b}} for a, b in bounties]}}}
