"""Ask HackerOne or Bugcrowd for the hunter's programs and their scope, with the hunter's own API key.

It only reads. The key goes to the platform's own address over HTTPS and nowhere else, so redirects are refused.
"""
import base64
import http.client
import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import quote, urlencode

from valcon_ai.text import line

from . import bounty, settings

MOST = 100          # pages of one list
LARGEST = 20_000_000


class PlatformError(Exception):
    """The platform can't be asked, or refused."""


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
        key = self.saved()
        if not key:
            raise PlatformError("There is no saved API key.")
        url = self.base + path + ("?" + urlencode(query) if query else "")
        request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Valcon", "Authorization": self.sign(key)})
        try:
            with urllib.request.build_opener(Stay).open(request, timeout=30) as r:
                data = r.read(LARGEST + 1)
            if len(data) > LARGEST:
                raise PlatformError(f"{self.title}'s answer is too large.")
            found = json.loads(data)
        except urllib.error.HTTPError as e:
            raise PlatformError(self.refusal(e)) from None
        except (OSError, http.client.HTTPException) as e:
            raise PlatformError(f"{self.title} can't be reached: {line(getattr(e, 'reason', e), 150)}") from None
        except ValueError:
            raise PlatformError(f"{self.title}'s answer can't be read.") from None
        if not isinstance(found, dict):
            raise PlatformError(f"{self.title}'s answer can't be read.")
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
        """[(id, name, note)] of the programs that the hunter can take part in."""
        return self.read(self.list)

    def program(self, number):
        """One program with its scope and rules."""
        return self.read(self.one, number)

    def read(self, how, *args):
        try:
            return how(*args)
        except (KeyError, TypeError, AttributeError, IndexError):
            raise PlatformError(f"{self.title} answered in a form that Valcon doesn't know, so nothing was taken from it.") from None


class HackerOne(Platform):
    key, title, base = "hackerone", "HackerOne", "https://api.hackerone.com/v1/hackers"
    fields = (("HackerOne username", False), ("API token", True))
    keys, shape = "https://hackerone.com/settings/api_token/edit", r"[!-9;-~]{1,200}:[!-~]{8,400}"

    def join(self, name, token):
        return f"{name}:{token}"

    def sign(self, key):
        return "Basic " + base64.b64encode(key.encode()).decode()

    def pages(self, path):
        for n in range(1, MOST + 1):
            page = self.get(path, **{"page[number]": n, "page[size]": 100})
            yield from page["data"]
            if not page["data"] or not page["links"].get("next"):
                return
        raise PlatformError("This list is too long to be read whole, so nothing was taken from it.")

    def list(self):
        found = []
        for p in self.pages("/programs"):
            a = p["attributes"]
            note = "Pays bounties" if a.get("offers_bounties") else "No bounties"
            found.append((str(a["handle"]), line(a["name"], 80), note if a["submission_state"] == "open" else "Takes no reports now"))
        return found

    def one(self, handle):
        path = "/programs/" + quote(handle, safe="")
        a = self.get(path)
        a = a.get("data", a)["attributes"]
        alerts = []
        if a["submission_state"] != "open":
            alerts.append("The program takes no reports at the moment.")
        if a.get("gateway"):
            alerts.append("The program asks you to test through HackerOne's Gateway, its VPN. Valcon doesn't connect to it for you, so connect before you scan.")
        rules = "\n\n".join(str(a[k]) for k in ("introduction", "policy", "credential_instructions") if a.get(k))
        return bounty.Program(self.title, line(a["name"], 80), "https://hackerone.com/" + quote(handle, safe=""),
                              bounty.read_hackerone(self.pages(path + "/structured_scopes")), rules, alerts)


class Bugcrowd(Platform):
    key, title, base = "bugcrowd", "Bugcrowd", "https://hacker-api.bugcrowd.com/v1"
    site = "https://bugcrowd.com"
    fields = (("API token", True),)
    shape = r"Token [!-9;-~]{1,300}:[!-~]{8,300}"

    @property
    def keys(self):
        return self.site + "/settings/api_credentials"

    def join(self, token):
        return token if token.startswith("Token ") else "Token " + token

    def sign(self, key):
        return key

    def list(self):
        found = []
        for n in range(MOST):
            page = self.get("/engagements", limit=100, offset=n * 100)
            for p in page["data"]:
                a = p["attributes"]
                found.append((str(p["id"]), line(a["name"], 80), line(a.get("tagline") or a.get("engagement_type") or "", 100)))
            if not page["data"] or not page["pagination"]["has_more"]:
                return found
        raise PlatformError("This list is too long to be read whole, so nothing was taken from it.")

    def one(self, number):
        path = "/engagements/" + quote(number, safe="")
        a = self.get(path)["data"]["attributes"]
        brief = self.get(path + "/brief")
        rules = "\n\n".join(str(brief[k]) for k in ("description", "targets_overview", "additional_information") if brief.get(k))
        alerts = [] if a["state"] == "in_progress" else [f"Bugcrowd says that this program's state is: {line(a['state'], 40).replace('_', ' ')}."]
        link = f"{self.site}/engagements/{quote(str(a['code']), safe='')}" if a.get("code") else self.site
        return bounty.Program(self.title, line(a["name"], 80), link, bounty.read_bugcrowd(self.get(path + "/scope")), rules, alerts)


class BugcrowdEurope(Bugcrowd):
    key, title, base, site = "bugcrowd-eu", "Bugcrowd Europe", "https://hacker-api.eu.bugcrowd.net/v1", "https://eu.bugcrowd.net"


ALL = (HackerOne(), Bugcrowd(), BugcrowdEurope())
