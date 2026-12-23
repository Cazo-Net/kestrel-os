"""Turn the scope that a bug bounty program publishes into what Valcon may test. No window and no network code here.

The scope comes from a website or a file, so it is read strictly. Whatever is not plainly a host is left out of the
targets and shown with the reason. What the program puts out of scope is read generously, because an exclusion
that goes unnoticed leads to a test that nobody allowed.
"""
import csv
import datetime
import io
import ipaddress
import json
import re
from dataclasses import asdict, dataclass, field
from functools import cache
from pathlib import Path

from valcon_ai.engagement import Engagement
from valcon_ai.scope import HOSTNAME, Scope, ScopeError, check_entry, is_net, matches, parse_host
from valcon_ai.text import clean, line

from .space import hold

FILE = "bounty.json"             # the program's rules, in the client's folder
LARGEST = 5_000_000              # bytes of a scope file
SUFFIXES = Path("/usr/share/publicsuffix/public_suffix_list.dat")
RATE = 10                        # requests a second, until the hunter enters what the program allows
# How the platforms name what is a host, and what is not. Anything else is only offered, never taken by itself.
HOSTS = {"url", "domain", "wildcard", "cidr", "ipaddress", "api", "website", "network", ""}
OTHERS = {"googleplayappid", "applestoreappid", "testflight", "otheripa", "otherapk", "windowsappstoreappid", "sourcecode", "hardware",
          "downloadableexecutables", "smartcontract", "aimodel", "awscloudconfig", "azurecloudconfig", "android", "ios", "iot"}
# Names of programming tools that are also domains. A copied page lists them as tags beside the targets.
TAGS = {"asp.net", "ado.net", "vb.net", "socket.io"}
# Networks that would be the tester's own, or no single computer.
LOCAL = [ipaddress.ip_network(n) for n in ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
                                           "192.0.0.0/24", "192.168.0.0/16", "198.18.0.0/15", "224.0.0.0/3")]
PUBLIC_6 = ipaddress.ip_network("2000::/3")
OUT = re.compile(r"out[- ]of[- ]scope|not in scope|exclu(?:ded|sions?)\b", re.I)
IN = re.compile(r"\W*(?:targets? )?in[- ]scope(?: targets?)?\W*\Z", re.I)
# Lines of the rules that a tester should see first. This only finds them, it doesn't judge them.
PACE = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{1,7})(?:\.\d+)?\s*(?:(?:https?\s+)?(?:requests?|reqs?|queries|calls)\s*(?:/|per|an?|each|every)\s*|r(?=p[sm]\b)p?)"
                  r"(s(?:ec(?:ond)?)?|m(?:in(?:ute)?)?)\b", re.I)
KEY = re.compile(r"automat|scann|\brate\b|rate.?limit|requests? (?:per|a|/)|per second|throttl|\bheaders?\b|user.?agent|\bvpn\b|gateway|nuclei|"
                 r"out[- ]of[- ]scope|not in scope|do not|don't|must not|prohibit|forbid|not allowed|not permitted", re.I)
HEADER = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,60}: ?[!-+\--~](?:[ -+\--~]{0,200}[!-+\--~])?")   # no comma: tools split a list there


@dataclass
class Entry:
    text: str
    kind: str = ""
    inside: bool = True
    note: str = ""
    number: str = ""        # what the platform calls it, for a report
    pays: bool | None = None
    most: str = ""          # the highest severity that the program accepts for it


@dataclass
class Program:
    platform: str = ""
    name: str = ""
    link: str = ""
    entries: list = field(default_factory=list)
    rules: str = ""
    alerts: list = field(default_factory=list)      # what Valcon itself has to say about the program
    key: str = ""                                   # of the platform, and the program's number there, if it was read with an API key
    number: str = ""
    rewards: list = field(default_factory=list)     # [[group, [[severity, lowest, highest]]]]
    currency: str = ""                              # empty if the platform doesn't say
    unwanted: list = field(default_factory=list)    # [[what the program doesn't reward, details]]
    news: list = field(default_factory=list)        # [[title, text, day]], newest first
    weaknesses: list = field(default_factory=list)  # [[number, name]]
    questions: list = field(default_factory=list)   # what the program asks in a report: {id, label, kind, required, help, items}
    needs: list = field(default_factory=list)       # what else a report must name: asset, weakness


@dataclass
class Offer:
    """A host that is taken only if the hunter says so."""
    entry: str
    why: str
    lifts: list = field(default_factory=list)       # exclusions that would block it


@dataclass
class Plan:
    targets: dict = field(default_factory=dict)     # scope entry -> the program's note
    exclude: list = field(default_factory=list)
    offers: list = field(default_factory=list)
    unclear: list = field(default_factory=list)     # (text, why it was left out)
    others: list = field(default_factory=list)      # apps, source code and other things that are no hosts
    unchecked: list = field(default_factory=list)   # out of scope, but in words that Valcon can't check

    def choose(self, chosen):
        """The targets and exclusions for scope.toml, given the entries that the hunter kept."""
        taken = [o for o in self.offers if o.entry in chosen]
        targets = [t for t in self.targets if t in chosen] + [o.entry for o in taken]
        lifted = {e for o in taken for e in o.lifts}
        exclude = [e for e in self.exclude if e not in lifted]
        for t in self.targets:      # a name that was unticked must not come back through a wildcard
            if t not in chosen and not t.startswith("*.") and any(matches(parse_host(t), k) for k in targets):
                exclude.append(t)
        return targets, exclude


# Reading

def kind_of(text):
    return re.sub(r"[^a-z]", "", str(text).lower())


def read_csv(text):
    """The file that HackerOne offers on a program's scope page, or None if this is not one."""
    text = text.lstrip("\ufeff")
    head = text.split("\n", 1)[0]
    names = [n.strip().strip('"') for n in re.split(r"[,;\t]", head)]
    if "identifier" not in names:
        return None
    if not {"asset_type", "eligible_for_submission"} <= set(names):
        raise ScopeError("This file doesn't say which entries are out of scope. Download it again from the program's scope page.")
    found = []
    try:
        for row in csv.DictReader(io.StringIO(text), delimiter=next(c for c in ",;\t" if c in head), strict=True):
            if None in row or None in row.values():
                raise ScopeError("A line of this file is not complete, so nothing was taken from it.")
            if not row["identifier"].strip():
                continue
            # Only a plain "true" puts something in scope.
            found.append(Entry(row["identifier"], kind_of(row["asset_type"]), row["eligible_for_submission"].strip().lower() == "true",
                               row.get("instruction") or ""))
    except csv.Error as e:
        raise ScopeError(f"This file can't be read as a table: {e}") from None
    return found


def read_hackerone(items):
    """Structured scopes, as HackerOne's API returns them."""
    found = []
    for item in items:
        a = item["attributes"]
        found.append(Entry(str(a["asset_identifier"]), kind_of(a["asset_type"]), a["eligible_for_submission"] is True, str(a.get("instruction") or ""),
                           str(item.get("id") or ""), a.get("eligible_for_bounty") is True, line(a.get("max_severity") or "", 20).lower()))
    return found


def read_bugcrowd(data):
    """An engagement's scope, as Bugcrowd's API returns it."""
    found = [Entry(str(t["value"]), kind_of(t.get("type") or "other"), True,
                   "\n".join(str(t[k]) for k in ("target_group_name", "target_group_description", "description") if t.get(k))) for t in data["in_scope"]]
    found += [Entry(str(t["value"]), kind_of(t.get("type") or "other"), False, str(t.get("reason") or "")) for t in data["out_of_scope"]]
    if any(e.text.strip() == "REDACTED" for e in found):
        raise ScopeError("This program is paused, so Bugcrowd hides its targets. Nothing may be tested now.")
    return found


def read_text(inside, outside=""):
    """Text that the hunter pasted: a table from HackerOne, or one entry on each line."""
    if (found := read_csv(inside)) is None:
        found, now = [], True
        for text in inside.splitlines():
            if IN.match(text):
                now = True
                continue
            if OUT.search(text):
                now = False             # everything below such a heading is out, until one says "In scope"
                if not re.search(r"\w", re.sub(r"\b(targets?|list)\b", "", OUT.sub("", text), flags=re.I)):
                    continue
            if text.strip():
                found.append(Entry(text.strip(), "", now))
    return found + [Entry(t.strip(), "", False) for t in outside.splitlines() if t.strip()]


def read_file(path):
    with open(path, "rb") as f:
        data = f.read(LARGEST + 1)
    if len(data) > LARGEST:
        raise ScopeError("This file is too large to be a program's scope.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ScopeError("This is not a text file.") from None
    if text.lstrip().startswith("{"):
        try:
            return read_bugcrowd(json.loads(text))
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ScopeError("Valcon doesn't know this kind of file. Use the CSV file from HackerOne, or paste the targets.") from None
    if (found := read_csv(text)) is None:
        raise ScopeError("This is not a scope file from HackerOne. Paste the targets instead, so that you can say which are out of scope.")
    return found


# Sorting

@cache
def suffixes():
    try:
        return {t.strip() for t in SUFFIXES.read_text().splitlines() if t.strip() and not t.startswith("//")}
    except OSError:
        raise ScopeError("the list of shared domains is not installed, so a wildcard can't be checked") from None


def shared(name):
    """Whether many owners have names below this one, as with co.uk or github.io."""
    known, parent = suffixes(), name.partition(".")[2]
    return name in known or (f"*.{parent}" in known and f"!{name}" not in known)


def ascii_name(host):
    """The form of a name that DNS uses."""
    try:
        return host if host.isascii() else host.encode("idna").decode()
    except UnicodeError:
        return host


def split(text):
    """The host, port and path of one address, without its scheme."""
    text = text.strip().lower()
    m = re.match(r"([a-z][a-z0-9+.-]*)://", text)
    if m and m[1] not in ("http", "https"):
        raise ScopeError(f"it is a {line(m[1], 20)} address, which Recon doesn't test")
    host, path = re.fullmatch(r"([^/?#]*)(.*)", text[m.end():] if m else text, re.S).groups()
    port = ""
    if p := re.fullmatch(r"([^:]+):(\d{1,5}|\*)", host):
        host, port = p[1], p[2]
    return ascii_name(host), port if port not in ("80", "443", "*") else "", path.strip("/*")


def network(text):
    """The text as an address or a network, or None."""
    try:
        found = parse_host(text)
    except ScopeError:
        return None
    return found if is_net(found) else None


def target(text):
    """The scope entry that one in-scope address stands for. Raises ScopeError with the reason if it isn't plain."""
    net = network(text.strip())
    if net is None:
        host, port, path = split(text)
        if path:
            raise ScopeError("only a part of this website is in scope, and Recon tests whole hosts")
        if port:
            raise ScopeError(f"only port {port} is in scope, and Recon tests whole hosts")
        net = network(host)
    if net is not None:
        if (net.version == 4 and any(net.overlaps(n) for n in LOCAL)) or (net.version == 6 and not net.subnet_of(PUBLIC_6)):
            raise ScopeError("it has private addresses, which would be computers on your own network")
        return check_entry(str(net))
    if re.search(r"[*{}<>\[\]]", host.removeprefix("*.")):
        raise ScopeError("Valcon understands a * only at the start, as in *.example.com")
    name = host.removeprefix("*.").removesuffix(".")
    if not HOSTNAME.match(name) or not re.search(r"\.[a-z][a-z0-9-]*[a-z0-9]\Z", name):
        raise ScopeError("it is not a plain host name or address")
    if name in TAGS:
        raise ScopeError("it looks like the name of a programming tool")
    if host.startswith("*.") and shared(name):
        raise ScopeError(f"names below {name} belong to many different owners")
    return check_entry(host)


def targets(text):
    """All scope entries in one in-scope text. One that isn't plain makes the whole text unclear."""
    parts = [p for p in re.split(r"[\s,;]+", text.strip()) if p]
    if len(parts) > 1:
        try:
            return [target(p) for p in parts]
        except ScopeError:
            raise ScopeError("it says more than plain host names, so read it yourself") from None
    return [target(p) for p in parts]


def span(first, last):
    """The networks from one address to another, or None if these are no addresses."""
    try:
        a = ipaddress.ip_address(first)
        b = ipaddress.ip_address(first.rpartition(".")[0] + "." + last if last.isdigit() else last)
        return list(ipaddress.summarize_address_range(a, b))
    except (ValueError, TypeError):
        return None


def out_of(text):
    """What an out-of-scope text names: (exclusions, hosts of which a part is out, patterns, whether words are left over)."""
    exclude, parts, patterns, words = [], [], [], False
    text = clean(text).lower()

    def take(m):
        found = span(m[1], m[2])
        exclude.extend(str(n) for n in found or ())
        return " " if found else m[0]
    text = re.sub(r"([0-9a-f.:]*[0-9a-f])\s*(?:-|–|—|\bto\b)\s*([0-9a-f.:]*[0-9a-f])", take, text)
    text = re.sub(r"[<\[{(][^\s<>\[\](){}]*[>\])}](?=[.-]\w)", "*", text)        # a placeholder, as in <region>.example.com
    for token in re.split(r"[\s,;|()\"'`]+", text):
        token = token.strip("<>[]").lstrip("/").rstrip(".:!?")
        if not re.search(r"\w|\*", token):
            continue
        if (net := network(token)) is not None:
            exclude.append(str(net))
            continue
        if m := re.fullmatch(r"((?:\d{1,3}\.){1,3})(?:(?:\*|x+)\.?)+", token):
            fixed = m[1].rstrip(".").split(".")
            if (net := network(".".join(fixed + ["0"] * (4 - len(fixed))) + f"/{8 * len(fixed)}")) is not None:
                exclude.append(str(net))
                continue
        try:
            host, port, path = split(token)
        except ScopeError:
            host, port, path = split(token.partition("://")[2])
        host = host.rpartition("@")[2] if "://" in token else host
        host = host.lstrip(".") if re.match(r"\.\w", host) else host
        if "@" not in host and network(host) is None and re.search(r"\.[a-z]{2,}\Z", host):
            odd = r"[^a-z0-9._*-]"
            host = re.sub(f"{odd}.*{odd}|{odd}", "*", host)     # as in dev[0-9]+.example.com
        if (net := network(host)) is not None:
            (parts if port or path else exclude).append(str(net))
        elif re.search(r"[*{]", host.removeprefix("*.")) or (host.startswith("*.") and "." not in host[2:]):
            patterns.append(host)
        elif HOSTNAME.match(host.removeprefix("*.")) and re.search(r"\.[a-z][a-z0-9-]*[a-z0-9]\Z", host):
            wild = host.startswith("*.")
            (parts if (port or path) and not wild else exclude).append(host)
        else:
            words = True
    checked = []
    for x in exclude:
        try:
            checked.append(check_entry(x))
        except ScopeError:      # such as the whole internet
            words = True
    return checked, parts, patterns, words


def could_match(pattern, entry):
    """Whether a pattern such as dev-*.example.com can cover something that a scope entry covers."""
    base = entry.removeprefix("*.")
    if network(base) is not None:
        return not re.search(r"[a-z]", pattern)
    if not entry.startswith("*."):
        return bool(re.fullmatch(".*".join(re.escape(p) for p in re.split(r"\*+|\{[^}]*\}?", pattern)), base))
    end = re.split(r"[*}]", pattern)[-1]        # what every name that it covers ends with
    return f".{base}".endswith(end) or end.endswith(f".{base}")


def blocks(entry, by):
    """Whether an exclusion takes away everything that a scope entry covers."""
    if entry.startswith("*."):
        return network(by.removeprefix("*.")) is None and f".{entry[2:]}".endswith("." + by.removeprefix("*."))
    host, other = parse_host(entry), None if by.startswith("*.") else parse_host(by)
    if is_net(host):
        return other is not None and is_net(other) and matches(host, by)
    return Scope._excluded(host, by)


def sort_out(entries):
    """Decide what may be tested. An exclusion always wins, and anything in doubt is left out."""
    plan, offers, parts, patterns = Plan(), {}, [], []
    for e in entries:
        text, note = line(e.text, 300), clean(e.note).strip()[:2000]
        if e.kind in OTHERS:
            plan.others.append((text, e.inside, note))
        elif e.inside:
            try:
                found = targets(clean(e.text))
            except ScopeError as why:
                plan.unclear.append((text, str(why)))
                continue
            for t in found:
                if e.kind in HOSTS:
                    plan.targets[t] = "\n".join(filter(None, dict.fromkeys((plan.targets.get(t, ""), note))))
                else:
                    offers[t] = Offer(t, "The program lists it, but not as a website or network. Include it only if its page says that you may test it.")
        else:
            exclude, some, odd, words = out_of(e.text)
            plan.exclude += exclude
            parts += some
            patterns += odd
            if words:
                plan.unchecked.append(text)
    plan.exclude = list(dict.fromkeys(plan.exclude))
    offers = {t: o for t, o in offers.items() if t not in plan.targets}

    def leave(t, why):
        plan.targets.pop(t, None)
        offers.pop(t, None)
        plan.unclear.append((t, why))
    for t in [*plan.targets, *offers]:
        if odd := next((p for p in patterns if could_match(p, t)), None):
            leave(t, f"{line(odd, 100)} is out of scope, and Valcon can't check a * in that place")
    for host in dict.fromkeys(parts):
        same = check_entry(host)
        if same in plan.targets or same in offers:
            leave(same, "a part of it is out of scope, and Recon tests whole hosts")
        if any(matches(parse_host(host), t) for t in [*plan.targets, *offers]):
            plan.exclude.append(same)
    lifts = {}
    for t in [*plan.targets, *offers]:
        by = [x for x in plan.exclude if blocks(t, x)]
        if by and not t.startswith("*.") and all(x.startswith("*.") for x in by):
            lifts[t] = by
        elif by:
            leave(t, f"{by[0]} is out of scope, and that covers it")
    left = [t for t in [*plan.targets, *offers] if t not in lifts]
    for t, by in lifts.items():
        # The exclusion can be lifted for one named host only if no other target would then reach further.
        wide = [k for k in left if k.startswith("*.") and any(blocks("*." + x[2:], k) or blocks(k, x) for x in by)]
        if wide:
            leave(t, f"{by[0]} is out of scope, and that covers it")
        else:
            plan.targets.pop(t, None)
            offers[t] = Offer(t, f"The program lists it as in scope, but also {by[0]} as out of scope. Include it only if its page says that "
                                 "this one may be tested.", by)
    plan.offers = list(offers.values())
    plan.exclude = list(dict.fromkeys(plan.exclude))
    return plan


def important(rules):
    """The lines of the rules to read first, in the program's own words."""
    found = [line(t, 400) for t in clean(rules).splitlines() if KEY.search(t)]
    return list(dict.fromkeys(found))[:15]


def allowed_rate(rules):
    """The rate to start with: the lowest one that the rules name in figures, and never more than RATE."""
    found = [int(n.replace(",", "")) // (60 if unit.lower().startswith("m") else 1) for n, unit in PACE.findall(clean(rules))]
    return max(1, min([RATE, *found]))


# Keeping

def check_header(text):
    text = text.strip()
    if text and not HEADER.fullmatch(text):
        raise ScopeError("Write the header as Name: value, such as X-Bug-Bounty: your-name, without commas")
    return text


TEXTS = ("platform", "name", "link", "read", "rules", "key", "number", "currency")
PLAIN = ("alerts", "unchecked", "needs", "left")
TABLES = ("unclear", "others", "notes", "unwanted", "news", "weaknesses")


def load(folder):
    """What is known about the program that a client folder is for, or None if it isn't for one."""
    try:
        saved = json.loads((Path(folder) / FILE).read_text())
        rate = saved.get("rate")
        found = {k: str(saved.get(k) or "") for k in TEXTS}
        found["header"] = check_header(str(saved.get("header") or ""))
        found["rate"] = rate if type(rate) is int and 1 <= rate <= 1000 else RATE
        for k in PLAIN:
            found[k] = [str(x) for x in saved.get(k) or []]
        for k in TABLES:
            found[k] = [[str(x) for x in row] for row in saved.get(k) or []]
        found["entries"] = [Entry(**e) for e in saved.get("entries") or []]     # none in a folder from an earlier version
        found["rewards"] = [[str(name), [[str(s), int(low), int(high)] for s, low, high in amounts]] for name, amounts in saved.get("rewards") or []]
        found["questions"] = [{"id": str(q["id"]), "label": str(q["label"]), "kind": str(q["kind"]), "required": q["required"] is True,
                               "help": str(q["help"]), "items": [str(i) for i in q["items"]]} for q in saved.get("questions") or []]
        return found
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as e:
        raise ScopeError(f"The program's rules in {Path(folder) / FILE} can't be read: {line(e)}") from None


def changes(old, new):
    """How a program's scope differs from an earlier reading of it: [(what happened, entry)], the most useful first."""
    def sorted_out(entries):
        return {(e.kind, line(e.text, 300)): e.inside for e in entries}
    before, now, found = sorted_out(old), sorted_out(new), []
    for (kind, text), inside in now.items():
        was = before.get((kind, text))
        if was is None:
            found.append(("New in scope" if inside else "Newly out of scope", text))
        elif was != inside:
            found.append(("Now in scope" if inside else "Now out of scope", text))
    found += [("No longer in scope" if inside else "No longer listed as out of scope", text) for (kind, text), inside in before.items() if (kind, text) not in now]
    order = ("New in scope", "Now in scope", "Now out of scope", "Newly out of scope", "No longer in scope")
    return sorted(found, key=lambda c: order.index(c[0]) if c[0] in order else len(order))


def known(home, program):
    """What was saved about a program that the hunter has a workspace for, or None."""
    try:
        folder, there = place(home, program)
        return load(folder) | {"folder": folder} if there else None
    except ScopeError:
        return None


def mine(home):
    """The hunter's bug bounties, the one that was used last first: what load returns, with the folder and what is in it."""
    found = []
    for path in home.glob("*/" + FILE) if home.is_dir() else ():
        folder = path.parent
        try:
            p = load(folder)
        except ScopeError:
            continue
        if p is None or not (folder / "scope.toml").is_file():
            continue
        try:
            scan = json.loads((folder / "recon.json").read_text())
            hosts = sum(h["state"] == "live" for h in scan["hosts"].values())
            counts = {"hosts": hosts, "issues": len(scan["issues"]), "scanned": str(scan["started"])[:10]}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            counts = {"hosts": None, "issues": None, "scanned": ""}
        used = max((f.stat().st_mtime for n in (FILE, "recon.json", "reports") if (f := folder / n).exists()), default=0)
        found.append(p | counts | {"folder": folder, "used": used})
    return sorted(found, key=lambda p: p["used"], reverse=True)


def place(home, program):
    """The folder for a program: the one it already has, or a new name. Returns (folder, whether it exists)."""
    slug = re.sub(r"[^a-z0-9]+", "-", program.name.lower()).strip("-")[:40].strip("-") or "program"
    for n in range(1, 1000):
        folder = home / (slug if n == 1 else f"{slug}-{n}")
        if not folder.exists():
            return folder, False
        try:
            old = load(folder)
        except ScopeError:
            continue
        same = (old["key"], old["number"]) == (program.key, program.number) if old and old["number"] and program.number else \
            old and (old["platform"], old["name"], old["link"]) == (program.platform, program.name, program.link)
        if same:
            return folder, True
    raise ScopeError("There are too many folders with this name.")


def picked(plan, before):
    """The entries to tick at first. A program that the hunter knows keeps the choices that were made for it."""
    if not before:
        return set(plan.targets)
    try:
        taken = set(Scope.load(before["folder"] / "scope.toml").targets)
    except (ScopeError, OSError):
        taken = set()
    return {t for t in plan.targets if t not in before["left"]} | {o.entry for o in plan.offers if o.entry in taken}


def begin(home, program, plan, chosen, header="", rate=RATE):
    """Make the workspace for a program, or give the one it has the scope of today. Returns its folder."""
    chosen_targets, exclude = plan.choose(set(chosen))
    if not chosen_targets:
        raise ScopeError("Choose at least one target.")
    if not program.name.strip():
        raise ScopeError("Enter the program's page or name.")
    header, today = check_header(header), datetime.date.today().isoformat()
    source = " ".join(filter(None, (program.platform, "program", program.name)))
    permission = f"{source}, its published scope as read on {today}" + (f", {program.link}" if program.link else "")
    Scope(program.name, permission, chosen_targets, exclude)     # refuse a bad scope before anything changes
    folder, there = place(home, program)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = hold(folder / ".lock", f"{program.name} is open in Recon. Close it there first, so that its scope can change.")
    try:
        path, old = folder / "scope.toml", None
        if there and path.exists():
            old = folder / f"scope-until-{datetime.datetime.now():%Y-%m-%d-%H%M%S}.toml"
            path.rename(old)            # without a scope nothing can be tested
        rules = {"platform": program.platform, "name": program.name, "link": program.link, "read": today, "header": header, "rate": rate,
                 "rules": clean(program.rules)[:300_000], "alerts": program.alerts, "unchecked": plan.unchecked, "unclear": plan.unclear,
                 "others": [[t, "in scope" if inside else "out of scope", note] for t, inside, note in plan.others],
                 "notes": [[t, plan.targets[t]] for t in chosen_targets if plan.targets.get(t)],
                 "left": [t for t in plan.targets if t not in chosen_targets], "entries": [asdict(e) for e in program.entries],
                 **{k: getattr(program, k) for k in ("key", "number", "currency", "rewards", "unwanted", "news", "weaknesses", "questions", "needs")}}
        tmp = folder / (FILE + ".new")
        tmp.write_text(json.dumps(rules, indent=1, ensure_ascii=False))
        tmp.replace(folder / FILE)
        Engagement.create(folder, program.name, permission, chosen_targets, exclude).log(
            "scope read", program=source, link=program.link, targets=chosen_targets, exclude=exclude, before=old.name if old else None)
    finally:
        lock.close()
    return folder
