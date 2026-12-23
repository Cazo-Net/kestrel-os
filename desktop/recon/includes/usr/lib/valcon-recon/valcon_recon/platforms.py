"""Ask HackerOne or Bugcrowd about the hunter's programs and reports, with the hunter's own API key.

It reads, with one exception: HackerOne.send submits a report, and only the hunter's own click may call it. The key goes to
the platform's own address over HTTPS and nowhere else, so redirects are refused.
"""
import base64
import http.client
import json
import os
import re
import socket
import ssl
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.parse import quote, urlencode

from valcon_ai.text import clean, line

from . import bounty, settings

MOST = 100          # pages of one list
LARGEST = 20_000_000


class PlatformError(Exception):
    """The platform can't be asked, or refused."""

    def __init__(self, text, status=0):
        super().__init__(text)
        self.status = status


class Unsure(PlatformError):
    """A report was on its way when the connection broke, so nobody here knows whether it arrived."""


@dataclass
class Listed:
    """A program in the list of those that the hunter can take part in."""
    number: str
    name: str
    link: str = ""
    open: bool = True
    pays: bool | None = None        # None where the platform doesn't say
    starred: bool = False
    since: str = ""                 # the day on which it began to take reports
    reports: int | None = None      # how many the hunter has sent
    about: str = ""
    tags: list = field(default_factory=list)


@dataclass
class Sent:
    """A report that the hunter has sent, as the platform shows it."""
    number: str
    title: str
    program: str = ""       # as in Listed.number
    state: str = "new"      # one of STATES
    severity: str = ""      # as in recon.SEVERITIES, or empty
    paid: list = field(default_factory=list)    # (amount, currency)
    day: str = ""
    link: str = ""
    waits: bool = False     # for the hunter


# What a report's state means for the hunter: (words, whether it is still open)
STATES = {"new": ("New", True), "triaged": ("Triaged", True), "needs-more-info": ("Needs more information", True), "retesting": ("Being retested", True),
          "pending-program-review": ("With the program", True), "unresolved": ("Accepted", True), "resolved": ("Resolved", False),
          "informative": ("Informative", False), "informational": ("Informative", False), "duplicate": ("Duplicate", False),
          "not-applicable": ("Not applicable", False), "not-reproducible": ("Not reproducible", False), "out-of-scope": ("Out of scope", False),
          "spam": ("Spam", False)}


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


class Platform:
    fields = ()             # what the hunter enters: (name, whether it is a secret)

    def key_path(self):
        return settings.PATH.parent / f"{self.key}.key"

    def saved(self):
        """The saved key, or None."""
        try:
            with open(self.key_path(), encoding="ascii") as f:
                if os.fstat(f.fileno()).st_mode & 0o077:
                    raise PlatformError(f"Other users can read {self.key_path()}, so it is not used. Enter the key again.")
                return self.check(f.read().strip())
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError) as e:
            raise PlatformError(f"The saved key can't be read: {line(e)}") from None

    def check(self, key):
        if not re.fullmatch(self.shape, key):
            raise PlatformError(f"This doesn't look like an API key from {self.title}.")
        return key

    def save(self, *values):
        key, path = self.check(self.join(*(v.strip() for v in values))), self.key_path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = path.with_suffix(".new")
        tmp.unlink(missing_ok=True)
        with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(key + "\n")
        tmp.replace(path)

    def forget(self):
        self.key_path().unlink(missing_ok=True)

    def get(self, path, **query):
        return self.ask(path + ("?" + urlencode(query) if query else ""))

    def ask(self, path, body=None):
        """The platform's answer. With a body, this changes something there."""
        key = self.saved()
        if not key:
            raise PlatformError("There is no saved API key.")
        headers = {"Accept": "application/json", "User-Agent": "Valcon", "Authorization": self.sign(key)}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base + path, None if body is None else json.dumps(body).encode(), headers)
        lost = PlatformError if body is None else Unsure
        try:
            with urllib.request.build_opener(Stay).open(request, timeout=30 if body is None else 90) as r:
                data = r.read(LARGEST + 1)
            if len(data) > LARGEST:
                raise lost(f"{self.title}'s answer is too large.")
            found = json.loads(data)
        except urllib.error.HTTPError as e:
            raise (lost if e.code >= 500 else PlatformError)(self.refusal(e), e.code) from None
        except (OSError, http.client.HTTPException) as e:
            # A name that isn't found and a refused connection are sure to have sent nothing.
            nothing = isinstance(getattr(e, "reason", e), (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError))
            raise (PlatformError if nothing else lost)(f"{self.title} can't be reached: {line(getattr(e, 'reason', e), 150)}") from None
        except ValueError:
            raise lost(f"{self.title}'s answer can't be read.") from None
        if not isinstance(found, dict):
            raise lost(f"{self.title}'s answer can't be read.")
        return found

    def refusal(self, e):
        if e.code == 401:
            return f"{self.title} didn't accept the API key. Check it, or make a new one."
        if e.code == 429:
            wait = e.headers.get("Retry-After", "")
            return f"{self.title} gets too many requests from this account. Try again in {wait if wait.isdigit() else 60} seconds."
        said = ""
        try:
            said = line(json.loads(e.read(100_000))["errors"][0]["detail"], 200)
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            pass
        return f"{self.title} refused with status {e.code}" + (f": {said}" if said else ".")

    def programs(self):
        """The programs that the hunter can take part in, as Listed."""
        return self.read(self.list)

    def program(self, number):
        """One program with its scope, rules, rewards and news."""
        return self.read(self.one, number)

    def reports(self):
        """The newest reports that the hunter has sent, as Sent."""
        return self.read(self.sent)

    def read(self, how, *args):
        try:
            return how(*args)
        except (KeyError, TypeError, AttributeError, IndexError):
            raise PlatformError(f"{self.title} answered in a form that Valcon doesn't know, so nothing was taken from it.") from None


def whole(value):
    """An amount of money without its cents, or None."""
    try:
        return round(float(value)) if value is not None and 0 <= float(value) < 1e9 else None
    except (TypeError, ValueError):
        return None


def day(text):
    return text[:10] if isinstance(text, str) and re.match(r"\d{4}-\d\d-\d\d", text) else ""


def pairs(items, *names):
    """[[title, text]] from objects whose text people wrote."""
    return [[line(i.get(names[0]) or "", 200), clean(str(i.get(names[1]) or "")).strip()[:4000], *(day(i.get(n)) for n in names[2:])] for i in items]


class HackerOne(Platform):
    key, title, base = "hackerone", "HackerOne", "https://api.hackerone.com/v1/hackers"
    fields = (("HackerOne username", False), ("API token", True))
    keys, shape = "https://hackerone.com/settings/api_token/edit", r"[!-9;-~]{1,200}:[!-~]{8,400}"
    sends = True

    def join(self, name, token):
        return f"{name}:{token}"

    def sign(self, key):
        return "Basic " + base64.b64encode(key.encode()).decode()

    def pages(self, path, most=None, **query):
        """All objects of a list, or the first most pages of it."""
        for n in range(1, (most or MOST) + 1):
            page = self.get(path, **query, **{"page[number]": n, "page[size]": 100})
            yield from page["data"]
            if not page["data"] or not page["links"].get("next"):
                return
        if not most:
            raise PlatformError("This list is too long to be read whole, so nothing was taken from it.")

    def list(self):
        found = []
        for p in self.pages("/programs"):
            a = p["attributes"]
            tags = [words for name, words in (("fast_payments", "Pays fast"), ("gold_standard_safe_harbor", "Safe harbor"), ("open_scope", "Open scope"),
                                              ("triage_active", "Triaged by HackerOne")) if a.get(name) is True]
            count = a.get("number_of_reports_for_user")
            found.append(Listed(str(a["handle"]), line(a["name"], 80), "https://hackerone.com/" + quote(str(a["handle"]), safe=""),
                                a["submission_state"] == "open", a["offers_bounties"] if isinstance(a.get("offers_bounties"), bool) else None,
                                a.get("bookmarked") is True, day(a.get("started_accepting_at")), count if type(count) is int else None, "", tags))
        return found

    def extra(self, path, most=None):
        """A list that not every program has."""
        try:
            return list(self.pages(path, most))
        except PlatformError as e:
            if e.status == 404:
                return []
            raise

    def table(self, path):
        """What the program pays: [[group, [[severity, lowest, highest]]]]."""
        try:
            data = self.get(path + "/bounty_table")["data"]
        except PlatformError as e:
            if e.status in (404, 409):      # it has none, or it is being changed right now
                return []
            raise
        rows = []
        for row in data["relationships"]["bounty_table_rows"]["data"]:
            a, amounts = row["attributes"], []
            for severity in ("critical", "high", "medium", "low"):
                high = whole(a.get(severity))
                low = whole(a.get(severity + "_minimum")) if a.get("use_range") else None
                if high:
                    amounts.append([severity, high if low is None else min(low, high), high])
            if amounts:
                rows.append([line(a.get("name") or "", 80), amounts])
        return rows

    def one(self, handle):
        path = "/programs/" + quote(handle, safe="")
        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(*job) for job in (
                (self.get, path), (lambda: list(self.pages(path + "/structured_scopes")),), (self.table, path), (self.extra, path + "/scope_exclusions"),
                (self.extra, path + "/updates", 1), (self.extra, path + "/weaknesses"), (self.extra, path + "/custom_fields"))]
        a, scopes, rewards, unwanted, news, weaknesses, questions = (j.result() for j in jobs)
        a = a.get("data", a)["attributes"]
        alerts = []
        if a["submission_state"] != "open":
            alerts.append("The program takes no reports at the moment.")
        if a.get("gateway"):
            alerts.append("The program asks you to test through HackerOne's Gateway, its VPN. Valcon doesn't connect to it for you, so connect before you scan.")
        needs = a.get("submission_requirements") or {}
        may = a.get("submission_eligibility") or {}
        if may.get("identity_verification_needed") is True:
            alerts.append("HackerOne wants to verify your identity before you can report to this program.")
        rules = "\n\n".join(str(a[k]) for k in ("introduction", "policy", "credential_instructions") if a.get(k))
        return bounty.Program(
            self.title, line(a["name"], 80), "https://hackerone.com/" + quote(handle, safe=""), bounty.read_hackerone(scopes), rules, alerts,
            key=self.key, number=handle, rewards=rewards, currency=line(a.get("currency") or "USD", 8).upper(),
            unwanted=pairs((x["attributes"] for x in unwanted), "category", "details"),
            news=pairs((x["attributes"] for x in news), "title", "message", "created_at"),
            weaknesses=[[str(int(x["id"])), line(x["attributes"]["name"], 150)] for x in weaknesses],
            questions=[{"id": str(int(x["id"])), "label": line(x["attributes"]["label"], 200), "kind": line(x["attributes"].get("field_type") or "", 20).lower(),
                        "required": x["attributes"].get("required") is True, "help": line(x["attributes"].get("helper_text") or "", 400),
                        "items": [line(i, 200) for i in x["attributes"].get("items") or []]} for x in questions],
            needs=[n for n in ("asset", "weakness") if needs.get(n + "_required") is True])

    def sent(self):
        found = []
        for r in self.pages("/me/reports", 5, sort="-created_at"):
            a, more = r["attributes"], r.get("relationships") or {}
            paid = []
            for b in (more.get("bounties") or {}).get("data") or []:
                b = b["attributes"]
                own = b.get("awarded_amount") is not None and b.get("awarded_currency")
                parts = [whole(b.get(n)) or 0 for n in (("awarded_amount", "awarded_bonus_amount") if own else ("amount", "bonus_amount"))]
                if sum(parts):
                    paid.append((sum(parts), line(b["awarded_currency"], 8).upper() if own else "USD"))
            rating = str((((more.get("severity") or {}).get("data") or {}).get("attributes") or {}).get("rating") or "")
            found.append(Sent(str(int(r["id"])), line(a["title"], 200), line(more["program"]["data"]["attributes"]["handle"], 100), line(a["state"], 40),
                              {"none": "info"}.get(rating, rating) if rating in ("none", "low", "medium", "high", "critical") else "", paid,
                              day(a.get("created_at")), f"https://hackerone.com/reports/{int(r['id'])}", a["state"] == "needs-more-info"))
        return found

    def send(self, handle, report):
        """Submit a report. Returns its number. Raises Unsure if nobody can tell whether it arrived."""
        answer = self.ask("/reports", {"data": {"type": "report", "attributes": {"team_handle": handle, **report}}})
        try:
            return str(int(answer["data"]["id"]))
        except (KeyError, TypeError, ValueError):
            raise Unsure("HackerOne answered in a form that Valcon doesn't know.") from None


class Bugcrowd(Platform):
    key, title, base = "bugcrowd", "Bugcrowd", "https://hacker-api.bugcrowd.com/v1"
    site = "https://bugcrowd.com"
    fields = (("API token", True),)
    shape = r"Token [!-9;-~]{1,300}:[!-~]{8,300}"
    sends = False       # its API can't take reports yet

    @property
    def keys(self):
        return self.site + "/settings/api_credentials"

    def join(self, token):
        return token if token.startswith("Token ") else "Token " + token

    def sign(self, key):
        return key

    def pages(self, path, most=None, **query):
        for n in range(most or MOST):
            page = self.get(path, **query, limit=100, offset=n * 100)
            yield from page["data"]
            if not page["data"] or not page["pagination"]["has_more"]:
                return
        if not most:
            raise PlatformError("This list is too long to be read whole, so nothing was taken from it.")

    def address(self, a):
        return f"{self.site}/engagements/{quote(str(a['code']), safe='')}" if a.get("code") else self.site

    def list(self):
        found = []
        for p in self.pages("/engagements"):
            a = p["attributes"]
            kind = line(a.get("engagement_type") or "", 40).replace("_", " ").capitalize()
            tags = [kind] if kind else []
            if a.get("safe_harbor_status") == "full":
                tags.append("Safe harbor")
            found.append(Listed(str(p["id"]), line(a["name"], 80), self.address(a), a.get("state", "in_progress") == "in_progress", None, False,
                                day(a.get("starts_at")), None, line(a.get("tagline") or "", 160), tags))
        return found

    def one(self, number):
        path = "/engagements/" + quote(number, safe="")
        a = self.get(path)["data"]["attributes"]
        brief, scope = self.get(path + "/brief"), self.get(path + "/scope")
        try:
            news = list(self.pages(path + "/announcements", 1))
        except PlatformError as e:
            if e.status not in (403, 404):
                raise
            news = []
        rules = "\n\n".join(str(brief[k]) for k in ("description", "targets_overview", "additional_information") if brief.get(k))
        alerts = [] if a["state"] == "in_progress" else [f"Bugcrowd says that this program's state is: {line(a['state'], 40).replace('_', ' ')}."]
        amounts = []
        for p, severity in (("p1", "critical"), ("p2", "high"), ("p3", "medium"), ("p4", "low"), ("p5", "info")):
            both = (brief.get("reward_range") or {}).get(p) or {}
            low, high = (whole(both[k] / 100) if type(both.get(k)) is int else None for k in ("min_cents", "max_cents"))
            if high:
                amounts.append([severity, high if low is None else low, high])
        unwanted = []
        for x in scope.get("vrt_exclusions") or []:
            names = ", ".join(line(v["id"], 100).replace("_", " ").replace(".", ": ") for v in x.get("vrt_ids") or [])
            if names:
                unwanted.append([names, "\n".join(filter(None, ("Only under conditions." if x.get("exclusion_type") == "conditional" else "",
                                                               "" if x.get("all_targets") else "For some of the targets.", clean(str(x.get("notes") or "")).strip()[:2000])))])
        return bounty.Program(self.title, line(a["name"], 80), self.address(a), bounty.read_bugcrowd(scope), rules, alerts, key=self.key, number=number,
                              rewards=[["", amounts]] if amounts else [], currency="", unwanted=unwanted,
                              news=pairs((x["attributes"] for x in news), "title", "body", "published_at"))

    def sent(self):
        found = []
        for r in self.pages("/submissions", 5, sort="-created_at"):
            a = r["attributes"]
            if a.get("draft") is True:
                continue
            link = str((r.get("links") or {}).get("self") or "")
            severity = {"p1": "critical", "p2": "high", "p3": "medium", "p4": "low", "p5": "info"}.get(str(a.get("severity") or "")[:2], "")
            found.append(Sent(str(r["id"]), line(a.get("title") or "Without a title", 200), str(a.get("engagement_id") or ""), line(a["state"], 40).replace("_", "-"), severity,
                              [], day(a.get("submitted_at") or a.get("created_at")), link if link.startswith(self.site + "/") else self.site + "/submissions",
                              a.get("needs_your_action") is True))
        return found


class BugcrowdEurope(Bugcrowd):
    key, title, base, site = "bugcrowd-eu", "Bugcrowd Europe", "https://hacker-api.eu.bugcrowd.net/v1", "https://eu.bugcrowd.net"


ALL = (HackerOne(), Bugcrowd(), BugcrowdEurope())


def named(key):
    return next((p for p in ALL if p.key == key), None)
