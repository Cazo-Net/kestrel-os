"""What a scan does and what it has found. No window code here.

A scan has two halves. The first looks names up, and touches only public sources and DNS.
Then the tester sees which hosts would be tested and approves the second half, which
connects to them. Every target passes the scope check again just before its command runs.
"""
import datetime
import functools
import ipaddress
import json
from dataclasses import dataclass

from valcon_ai.program import no_header, pace
from valcon_ai.scope import ScopeError, Target, is_net, matches, parse_host
from valcon_ai.text import clean, line

from . import bounty
from .space import TARGETS, nameservers

SEVERITIES = ["critical", "high", "medium", "low", "info"]
LARGEST_NETWORK = 1024     # addresses in one approved network
SHOWN_PORTS = 60           # a host with more open ports than this is a firewall that answers for all of them
NEVER = "dos,fuzz,intrusive,default-login,brute-force,bruteforce"  # checks that could cause harm or lock accounts


@dataclass(frozen=True)
class Stage:
    key: str
    title: str
    tool: str
    does: str


FIRST = [Stage("names", "Subdomains", "subfinder", "asks public sources for the domain's names"),
         Stage("dns", "DNS", "dnsx", "looks up the address of each name")]
SECOND = [Stage("ports", "Ports", "naabu", "connects to the most common ports of each host"),
          Stage("web", "Web", "httpx", "requests the front page of each open port, to find the web servers"),
          Stage("services", "Services", "fingerprintx", "exchanges a few messages with each port that isn't a web server"),
          Stage("checks", "Checks", "nuclei", "sends test requests for known weaknesses")]
STAGES = FIRST + SECOND
AGAIN = Stage("again", "DNS again", "dnsx", "looks the approved names up again, as they can point elsewhere by now")
CAZO = Stage("cazo", "CAZO EASM", "valcon", "scans the domain from CAZO's servers")
DEPTHS = {   # what the last stage tries
    "quick": ["-severity", "critical,high,medium", "-tags", "exposure,misconfig,kev"],
    "full": ["-severity", "critical,high,medium,low,info"]}


def without(network, excluded):
    """The parts of a network that remain when the excluded networks are taken out."""
    parts = [network]
    for out in excluded:
        kept = []
        for part in parts:
            if part.version != out.version or not part.overlaps(out):
                kept.append(part)
            elif out != part and out.subnet_of(part):
                kept += part.address_exclude(out)
        parts = kept
    return parts


@functools.lru_cache(1 << 16)     # the window sorts all hosts at every change
def sort_name(host):
    """Sort addresses by number and names by domain, then name."""
    try:
        return (0, ipaddress.ip_network(host, strict=False).version, int(ipaddress.ip_network(host, strict=False).network_address))
    except ValueError:
        return (1, 0, tuple(reversed(host.split("."))))


class Recon:
    """The state of one client's scan, kept in recon.json in the client's folder."""

    def __init__(self, space, rate=50):
        self.space = space
        self.program = bounty.load(space.folder)      # the rules of a bug bounty program, if this is one
        self.rate = self.program["rate"] if self.program else rate
        self.path = space.folder / "recon.json"
        self.depth, self.ports = "quick", "100"
        self.clear()
        if self.path.exists():
            saved = json.loads(self.path.read_text())
            self.started, self.hosts, self.issues = saved["started"], saved["hosts"], saved["issues"]
            self.done, self.left_out = saved["done"], saved["left_out"]
            self.asked = saved.get("asked")

    def clear(self):
        self.started = None
        self.asked = None     # the ports and checks of the approved half
        self.hosts = {}       # name -> state, addresses, ports
        self.issues = []      # what the checks reported; not confirmed by anyone
        self.done = {}        # stage -> result
        self.left_out = []    # names from public sources that the scope does not cover
        self.numbers = {}     # stage -> run number
        self.percent = None
        self.answered = set()  # names that were looked up again after the approval
        self.at = None        # address -> the hosts that have it, once a port is reported
        self.indexed = []     # the issues that index() has seen
        self.parents = None, {}     # the scope, and what each host belongs under in it
        self.before = None, None    # the files of earlier scans, and the one that news() compares with

    def save(self):
        tmp = self.path.with_suffix(".new")
        tmp.write_text(json.dumps({"started": self.started, "hosts": self.hosts, "issues": self.issues,
                                   "done": self.done, "left_out": self.left_out, "asked": self.asked}, indent=1, ensure_ascii=False))
        tmp.replace(self.path)

    # Starting

    def begin(self):
        """Start again from the scope. The previous result is kept under its own date."""
        self.space.reload_scope()
        self.space.scope.check_open()
        if self.started and self.path.exists():
            self.path.rename(self.space.folder / f"recon-{self.started.replace(':', '')}.json")
        self.clear()
        self.started = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        for entry in self.space.scope.targets:
            if entry.startswith("*."):
                continue
            host = parse_host(entry)
            if is_net(host):
                self.add_network(host)
            else:
                self.add_host(entry)

    def add_network(self, network):
        scope = self.space.scope
        out = [n for n in map(lambda e: None if e.startswith("*.") else parse_host(e), scope.exclude) if n and is_net(n)]
        for part in without(network, out):
            name = Target(str(part)).text
            large = part.num_addresses > LARGEST_NETWORK
            self.hosts[name] = {"state": "large" if large else "live", "addresses": [], "ports": {}, "chosen": not large,
                                "network": part.num_addresses > 1}

    def add_host(self, name):
        if name not in self.hosts:
            self.hosts[name] = {"state": "found", "addresses": [], "ports": {}, "chosen": False}
        return self.hosts[name]

    def domains(self):
        """The domains to look up in public sources."""
        found = []
        for entry in self.space.scope.targets:
            if entry.startswith("*."):
                found.append(entry[2:])
        return found

    def command(self, stage):
        """Return (argument list, targets) for a stage. No targets means that there is nothing to do.

        Raises ScopeError if anything is not approved now.
        """
        scope, rate = self.space.scope, str(self.rate)
        scope.check_open()
        self.space.pins = {}
        header = ["-H", self.program["header"]] if self.program and self.program["header"] else []
        quiet = ["-silent", "-nc", "-duc"]
        dns = nameservers()
        ask = ["-r", ",".join(dns)] if dns else []
        if stage.key == "names":
            return (["subfinder", "-dL", TARGETS, "-json", "-cs", "-rl", rate, *quiet],
                    [scope.check(d, passive=True).text for d in self.domains()])
        if stage.key in ("dns", "again"):
            names = [h for h in self.hosts if not is_net(parse_host(h)) and (stage.key == "dns" or self.testable(h))]
            return (["dnsx", "-l", TARGETS, "-json", "-or", "-a", "-aaaa", "-cname", "-rl", rate, *ask, *quiet],
                    [scope.check(n).text for n in names])
        chosen = [h for h in sorted(self.hosts, key=sort_name) if self.testable(h)]
        self.space.pins = {h: self.hosts[h]["addresses"] for h in chosen if not is_net(parse_host(h))}
        if stage.key == "ports":
            return (["naabu", "-l", TARGETS, "-json", "-s", "c", "-rate", rate, "-top-ports", self.ports, "-ec", *ask, *quiet],
                    [scope.check(h).text for h in chosen])
        open_ports = [(h, p) for h in chosen for p in self.hosts[h]["ports"]]
        if stage.key == "web":
            return (["httpx", "-l", TARGETS, "-json", "-sc", "-title", "-server", "-td", "-rl", rate, "-no-stdin", *header, *quiet],
                    [scope.check(join(h, p)).text for h, p in open_ports])
        web = [scope.check(self.hosts[h]["ports"][p]["url"]).text for h, p in open_ports if self.hosts[h]["ports"][p].get("url")]
        rest = [scope.check(join(h, p)).text for h, p in open_ports if not self.hosts[h]["ports"][p].get("url")]
        if stage.key == "services":
            # It can't send a program's header and has no speed limit, so httpx finds the web servers before it. It opens one
            # connection after the other. Where the rules ask for less than that, it only tries what usually is on a port.
            return ["fingerprintx", "-l", TARGETS, "--json", *(["--fast"] if self.program and self.rate < 10 else [])], rest
        return (["nuclei", "-l", TARGETS, "-jsonl", "-or", "-ot", *(pace(self.rate) if self.program else ["-rl", rate]), "-ni", "-dr", "-sr", "-sj", "-si", "5",
                 "-etags", NEVER, *DEPTHS[self.depth], *header, *(no_header() if header else []), *quiet], web + rest)

    # CAZO EASM

    def cazo_domains(self):
        """Domains that CAZO's server may scan. It takes only a domain, and tests all of it.

        So the client must have approved the domain and its subdomains, and excluded none of them. A bug bounty
        program approves the hunter's own tests, with its own header and speed, which that server doesn't know.
        """
        if self.program:
            return []
        scope, found = self.space.scope, []
        for d in self.domains():
            inside = [e for e in scope.exclude if (e.removeprefix("*.") + ".").startswith(d + ".") or e.endswith("." + d)]
            if d in scope.targets and not inside:
                found.append(d)
        return found

    def cazo_command(self, domain, server):
        """The approved scan of one domain. Only the domain's name is sent."""
        self.space.scope.check_open()
        if domain not in self.cazo_domains():
            raise ScopeError(f"{domain} is not approved with all its subdomains")
        return ["valcon", "scan", domain, "--type", "full", "--server", server, "--yes", "--json"], [domain]

    def take_cazo(self, number):
        """Add the findings of a finished scan by CAZO. Returns how many were new."""
        output = self.space.output(number)
        found = json.loads(output[0 if output.startswith("{") else output.index("\n{"):])   # progress lines come first
        before = len(self.issues)
        for f in found["findings"]:
            try:
                name = self.space.scope.check(str(f["host"]).split("://")[-1].split("/")[0]).text
            except ScopeError:
                continue
            host = Target(name).host
            name = host if isinstance(host, str) else Target(str(host)).text
            self.add_host(name)
            severity = str(f.get("severity")).lower()
            self.add_issue({"check": "CAZO EASM", "title": line(f["name"], 200), "severity": severity, "host": name, "port": "",
                            "at": line(f["host"], 500), "about": "", "fix": "", "shown": [], "links": [], "run": number})
        self.done["cazo"] = "done"
        self.save()
        return len(self.issues) - before

    def add_issue(self, issue):
        if issue["severity"] not in SEVERITIES:
            issue["severity"] = "info"
        self.index()
        if (issue["check"], issue["title"], issue["at"], tuple(issue["shown"])) not in self.known:
            self.issues.append({"id": len(self.issues) + 1, **issue, "reported": False})

    def index(self):
        """Sort the issues that are new by host. To look through all issues for each host takes seconds in a large company."""
        if self.indexed is not self.issues:
            self.indexed, self.count, self.by_host, self.known = self.issues, 0, {}, set()
        for i in self.issues[self.count:]:
            self.by_host.setdefault(i["host"], []).append(i)
            self.known.add((i["check"], i["title"], i["at"], tuple(i["shown"])))
        self.count = len(self.issues)

    def issues_of(self, name):
        self.index()
        return self.by_host.get(name, [])

    def testable(self, name):
        h = self.hosts[name]
        return h["chosen"] and h["state"] == "live"

    def approve(self, names, depth, ports):
        """Record what the tester approved for the second half."""
        for name, h in self.hosts.items():
            h["chosen"] = name in names and h["state"] == "live"
        self.depth, self.ports, self.answered = depth, ports, set()
        self.asked = [ports, depth]
        self.space.log("approved", scan="active", targets=[n for n in self.hosts if self.testable(n)], depth=depth,
                       ports=f"top {ports}", rate=self.rate)

    # Results

    def feed(self, stage, text):
        """Take one line of a tool's output. Returns the hosts that changed."""
        try:
            r = json.loads(text)
        except ValueError:
            return []
        if not isinstance(r, dict):
            return []
        try:
            return getattr(self, "on_" + stage.key)(r)
        except (KeyError, TypeError, ValueError, AttributeError, ScopeError):
            return []  # a line that is not a result, or a host that is not approved

    def own(self, host):
        """The approved host that a result belongs to. Raises ScopeError for any other."""
        name = self.space.scope.check(str(host)).text
        if name not in self.hosts:
            if not is_net(parse_host(name)):
                raise ScopeError(name)
            self.hosts[name] = {"state": "live", "addresses": [name], "ports": {}, "chosen": True}  # found in a network
            if self.at is not None:
                self.at.setdefault(name, []).append(name)
        return name

    def on_names(self, r):
        name = Target(r["host"]).text
        try:
            self.space.scope.check(name)
        except ScopeError:
            if name not in self.left_out:
                self.left_out.append(name)
            return []
        sources = [line(s, 30) for s in r.get("sources") or []]
        self.add_host(name)["sources"] = sorted(sources)
        return [name]

    def on_dns(self, r):
        name = self.own(r["host"])
        h = self.hosts[name]
        found = [ipaddress.ip_address(a) for a in (r.get("a") or []) + (r.get("aaaa") or [])]
        h["addresses"], self.at = [str(a) for a in found], None
        h["cname"] = [line(c, 253) for c in r.get("cname") or []]
        h["state"] = self.judge(found)
        h["chosen"] = h["state"] == "live"
        return [name]

    def on_again(self, r):
        name = self.own(r["host"])
        if not self.testable(name):
            return []
        self.answered.add(name)
        return self.on_dns(r)

    def judge(self, addresses):
        """Whether a name may be tested, given where it points.

        The name is approved, but it can point to an address that the client excluded, or
        to a private address, which would be a machine on the tester's own network.
        """
        scope = self.space.scope
        if not addresses:
            return "gone"
        for a in addresses:
            net = ipaddress.ip_network(a)
            if any(scope._excluded(net, e) for e in scope.exclude):
                return "excluded"
        for a in addresses:
            net = ipaddress.ip_network(a)
            if not a.is_global and not any(matches(net, e) for e in scope.targets):
                return "private"
        return "live"

    def on_ports(self, r):
        name = self.own(r.get("host") or r["ip"])
        port = str(int(r["port"]))
        # Names that share an address are scanned once, and the result carries only one of them.
        if self.at is None:
            self.at = {}
            for n, h in self.hosts.items():
                for a in h["addresses"]:
                    self.at.setdefault(a, []).append(n)
        same = [n for n in self.at.get(str(r.get("ip")), []) if self.testable(n)]
        changed = list(dict.fromkeys([name, *same]))
        for n in changed:
            h = self.hosts[n]
            if len(h["ports"]) >= SHOWN_PORTS:
                h["many"] = True
                continue
            h["ports"].setdefault(port, {})
            if r.get("cdn"):
                h["cdn"] = line(r.get("cdn-name") or "yes", 40)
        return changed

    def on_services(self, r):
        name = self.own(r.get("host") or r["ip"])
        p = self.hosts[name]["ports"][str(int(r["port"]))]
        p["service"], p["tls"] = line(r["protocol"], 30), bool(r.get("tls"))
        meta = r.get("metadata") or {}
        p["product"] = line(r.get("version") or meta.get("banner") or "", 120)
        if p["service"] in ("http", "https"):
            secure = p["service"] == "https" or p["tls"]
            p["url"] = Target(f"{'https' if secure else 'http'}://{join(name, r['port'])}").text
        return [name]

    def on_web(self, r):
        t = Target(r["input"].split("://")[-1])
        name = self.own(t.text.rsplit(":", 1)[0].strip("[]"))
        p = self.hosts[name]["ports"][str(t.port)]
        p["service"] = "https" if r["scheme"] == "https" else "http"
        p["tls"] = p["service"] == "https"
        p["url"] = Target(f"{p['service']}://{join(name, t.port)}").text
        p["status"], p["title"] = int(r["status_code"]), line(r.get("title") or "", 160)
        p["product"] = line(r.get("webserver") or p.get("product") or "", 120)
        p["tech"] = [line(x, 60) for x in r.get("tech") or []][:20]
        return [name]

    def on_checks(self, r):
        if "percent" in r and "template-id" not in r:
            self.percent = min(100, int(r["percent"]))
            return []
        info = r["info"]
        name = self.own(r["host"].split("://")[-1].rsplit(":", 1)[0].strip("[]") if ":" in r["host"] else r["host"])
        self.add_issue({
            "check": line(r["template-id"], 100), "title": line(info["name"], 200), "severity": str(info.get("severity", "")).lower(),
            "host": name, "port": str(r.get("port") or ""), "at": line(r.get("matched-at") or r["host"], 500),
            "about": clean(info.get("description") or "").strip()[:2000], "fix": clean(info.get("remediation") or "").strip()[:2000],
            "shown": [line(x, 200) for x in r.get("extracted-results") or []][:5],
            "links": [u for u in info.get("reference") or [] if str(u).startswith("https://")][:5], "run": self.numbers.get("checks")})
        return [name]

    def finish(self, stage, result):
        """A stage ended. result is "done", "nothing to do", "stopped" or a reason."""
        self.done[stage.key] = result
        self.percent = None
        if stage.key == "dns" and result == "done":
            for h in self.hosts.values():
                if h["state"] == "found":
                    h["state"] = "gone"
        if stage.key == "again" and result == "done":
            for name, h in self.hosts.items():
                if self.testable(name) and not is_net(parse_host(name)) and name not in self.answered:
                    h["state"], h["chosen"] = "gone", False
        self.save()

    # Looking at the result

    def news(self):
        """What this scan found that the one before it did not: {host: [what is new]}, and the day of that one.

        Only what both scans looked for in the same way is compared. Otherwise everything that the earlier scan
        didn't look for would seem to be new.
        """
        files = sorted(((p, p.stat().st_mtime_ns) for p in self.space.folder.glob("recon-2*.json")), reverse=True)
        if self.before[0] != files:     # the window asks at every change, and to read a large scan takes a while
            self.before = files, self.earlier(p for p, _ in files)
        old = self.before[1]
        if not old or self.done.get("dns") != "done":
            return {}, ""
        hosts, done, asked = old["hosts"], old["done"], old.get("asked")
        found = {}
        names = done.get("names") == self.done.get("names")
        same = {k: done.get(k) == "done" == self.done.get(k) and asked is not None and asked == self.asked for k in ("ports", "web", "checks")}
        issues = {(i["check"], i["title"], i["at"]) for i in old["issues"]}
        for name, h in self.hosts.items():
            before, new = hosts.get(name), []
            if h["state"] == "live" and names and not is_net(parse_host(name)) and (before is None or before["state"] == "gone"):
                new.append("New host" if before is None else "Has an address again")
            elif before and before["state"] == h["state"] == "live" and before["chosen"] and h["chosen"]:
                if same["ports"] and not h.get("many") and not before.get("many"):
                    new += [f"Port {p} is open now" for p in sorted(h["ports"], key=int) if p not in before["ports"]]
                if same["web"]:
                    new += [f"New title: {p['title']}" for n, p in h["ports"].items()
                            if p.get("title") and "title" in before["ports"].get(n, {}) and before["ports"][n]["title"] != p["title"]]
                if same["checks"]:
                    new += [f"New: {i['title']}" for i in self.issues_of(name) if i["check"] != "CAZO EASM" and (i["check"], i["title"], i["at"]) not in issues]
            if new:
                found[name] = new
        return found, str(old["started"])[:10]

    @staticmethod
    def earlier(paths):
        """The first of these scans that can be read and has looked up all its names."""
        for path in paths:
            try:
                saved = json.loads(path.read_text())
                saved["hosts"], saved["done"] = dict(saved["hosts"]), dict(saved["done"])
                if saved["done"].get("dns") == "done":
                    return saved
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return None

    def severity(self, name):
        """The most serious severity reported for a host, or None."""
        ranks = [SEVERITIES.index(i["severity"]) for i in self.issues_of(name)]
        return SEVERITIES[min(ranks)] if ranks else None

    def parent(self, name):
        """The approved domain or network that a host belongs under."""
        if self.parents[0] is not self.space.scope:
            self.parents = self.space.scope, {}
        if name in self.parents[1]:
            return self.parents[1][name]
        host, best = parse_host(name), None
        for entry in self.space.scope.targets:
            base = entry.removeprefix("*.")
            if matches(host, entry) or (isinstance(host, str) and host == base):
                if best is None or len(base) < len(best):
                    best = base
        self.parents[1][name] = best or name
        return best or name

    def counts(self):
        ports = [p for h in self.hosts.values() for p in h["ports"].values()]
        return {"names": len(self.hosts), "dns": sum(h["state"] == "live" for h in self.hosts.values()), "ports": len(ports),
                "services": sum("service" in p for p in ports), "web": sum("status" in p for p in ports), "checks": len(self.issues)}

    def to_report(self, issue, title, severity, impact, fix):
        """Record an issue as a finding, in the tester's words, after they have confirmed it."""
        output = " ".join(clean(self.space.output(issue["run"])).lower().split())
        evidence = next((e for e in (issue["at"], issue["check"]) if e.lower() in output), "")
        finding = self.space.check_finding({"title": title, "severity": severity, "target": join(issue["host"], issue["port"]),
                                            "run": issue["run"], "evidence": evidence, "impact": impact, "fix": fix})
        self.space.add_finding(finding)
        self.space.log("finding added", finding=finding)
        issue["reported"] = True
        self.save()


def join(host, port):
    if not port:
        return host
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
