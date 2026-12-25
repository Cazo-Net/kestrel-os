"""What a scan does and what it has found. No window code here.

A scan has two halves. The first looks names up, and touches only public sources and DNS.
Then the tester sees which hosts would be tested and approves the second half, which
connects to them. Every target passes the scope check again just before its command runs.
"""
import collections
import datetime
import functools
import ipaddress
import json
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from valcon_ai.engagement import Damaged
from valcon_ai.program import EXPOSED, SKIPPED, SLOW, TEMPLATES, elsewhere, harmless, looks_behind, no_header, pace, tries_a_list
from valcon_ai.scope import ScopeError, Target, is_net, matches, parse_host
from valcon_ai.text import clean, line

from . import bounty, findings
from .findings import join
from .space import BLOCKED, TARGETS, nameservers, ways

SEVERITIES = ["critical", "high", "medium", "low", "info"]
ISSUE = {"id", "check", "title", "host", "port", "at", "about", "fix", "shown", "links", "run", "reported"}
MADE_UP = (".ipv4.invalid", ".ipv6.invalid")    # the end of a name that a scan gives to an address. No real name ends like this
LARGEST_NETWORK = 1024     # addresses in one approved network
SHOWN_PORTS = 60           # a host with more open ports than this is a firewall that answers for all of them
NO_ANSWER = "the DNS servers gave no answer"
REFUSED = "slowed or blocked the scan"
ANYWHERE = "192.0.2.1"      # an address that nobody has. The way to it is the way to the internet
CUT = "cut off, because Recon ended during it"
REFUSALS = (403, 406, 429, 503)     # what a server says to someone it turns away
# What subfinder says about each source, with its results, requests and errors.
SOURCE = re.compile(r"\s*[\w.-]+\s+[\d.]+[a-zµ][\w.µ]*\s+(\d+)\s+(\d+)\s+(\d+)\s*")
UNREACHED = re.compile(r'chain="(i/o timeout|no route to host|host is unreachable|network is unreachable)"')     # httpx got no connection. A server that is only silent reads otherwise
GAVE_UP = re.compile(r"gave up on (\S+)")       # what valcon_ai.program.EACH says

# What is usually behind a port. fingerprintx doesn't know several of these, and on others httpx sees only a web server without a title.
USUAL = {"1099": "Java RMI", "1521": "Oracle Database", "1883": "MQTT", "2049": "NFS", "2181": "ZooKeeper", "2375": "Docker", "2376": "Docker", "2379": "etcd",
         "4369": "Erlang's port mapper", "4848": "GlassFish", "5555": "Android Debug Bridge", "5601": "Kibana", "5672": "RabbitMQ", "5984": "CouchDB",
         "5985": "Windows Remote Management", "5986": "Windows Remote Management", "6000": "an X11 screen", "6066": "Spark", "6379": "Redis", "6443": "Kubernetes",
         "7001": "WebLogic", "7474": "Neo4j", "8086": "InfluxDB", "8089": "Splunk", "8123": "ClickHouse", "8161": "ActiveMQ", "8200": "Vault", "8291": "MikroTik",
         "8500": "Consul", "8834": "Nessus", "8983": "Solr", "9042": "Cassandra", "9090": "Prometheus", "9092": "Kafka", "9200": "Elasticsearch",
         "9300": "Elasticsearch", "10250": "Kubernetes (kubelet)", "10255": "Kubernetes (kubelet)", "11211": "memcached", "11434": "Ollama", "15672": "RabbitMQ",
         "27017": "MongoDB", "61616": "ActiveMQ"}


def asked_for(saved):
    """The ports and checks of a saved scan. An older Recon, after an undo, reads only the first two."""
    asked = saved.get("asked")
    return asked and [*asked[:2], *(["exposed"] if saved.get("exposed") else [])]


@dataclass(frozen=True)
class Stage:
    key: str
    title: str
    tool: str
    does: str


FIRST = [Stage("names", "Subdomains", "subfinder", "asks public sources for the domain's names"),
         Stage("dns", "DNS", "dnsx", "looks up the address of each name")]
SECOND = [Stage("ports", "Ports", "naabu", "connects to common ports of each host"),
          Stage("web", "Web", "httpx", "requests the front page of each open port, to find the web servers, and the page that it leads to"),
          Stage("services", "Services", "fingerprintx", "exchanges a few messages with each port that isn't a web server"),
          Stage("checks", "Checks", "nuclei", "sends test requests for known weaknesses, then asks for the front pages again to see if a server blocked the scan")]
STAGES = FIRST + SECOND
AGAIN = Stage("again", "DNS again", "dnsx", "looks the approved names up again, as they can point elsewhere by now")
LISTS = Stage("lists", "Checks", "nuclei", "runs the checks that try a list")
BEHIND = Stage("behind", "Web", "httpx", "asks for the pages that front pages lead to")
PAGES = Stage("pages", "Checks", "nuclei", "runs the checks of a front page on the page that it leads to")
LOOK = Stage("look", "Blocked", "httpx", "asks for the front pages again, to see if a server blocked the scan")
AFTER = [AGAIN, *SECOND[:2], BEHIND, BEHIND, BEHIND, SECOND[2], LISTS, PAGES, SECOND[3], LOOK]     # a front page can lead on through three pages
CAZO = Stage("cazo", "CAZO EASM", "valcon", "scans the domain from CAZO's servers")
# Minutes that the valcon command waits for the server. Its own 90 are too few for a large domain. The window ends a tool after 8 hours
# (HOURS there), and this ends a little earlier, so that valcon itself says what became of the scan.
CAZO_WAIT = 470
SCAN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,99}")     # what the server calls a scan. Nothing else is handed back to valcon
# Checks for services that anyone can use without a login. Nuclei files them under other tags than "quick" asks for, or as low or info.
OPEN = ("couchdb-adminparty", "elasticsearch", "jenkins-script", "kafka-topics-list", "memcached-stats", "nfs-v3-exposed", "rsync-list-modules",
        "unauth-mqtt-broker", "unauthenticated-jenkins", "x11-unauth-access")
DEPTHS = {   # what the last stage tries. -severity, -tags and -id would all have to fit at once, so "quick" is one condition
    "quick": ["-tc", "severity in ('critical','high','medium') && regex('[[ ](exposure|misconfig|kev)[] ]', tags)"      # tags look like [a b c] here
                     f" || id in ({','.join(map(repr, OPEN))})"],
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


def usual(port, p):
    """What is usually behind a port, if the scan could not tell what this one is. Only a hint."""
    known = p.get("title") or p.get("product") or p.get("tech") or p.get("service", "http") not in ("http", "https")
    return None if known else USUAL.get(port)


@functools.lru_cache(1 << 16)     # the window sorts all hosts at every change
def sort_name(host):
    """Sort addresses by number and names by domain, then name."""
    try:
        return (0, ipaddress.ip_network(host, strict=False).version, int(ipaddress.ip_network(host, strict=False).network_address))
    except ValueError:
        return (1, 0, tuple(reversed(host.split("."))))


def sound(saved):
    """Whether a saved scan has all that Recon reads from it."""
    try:
        if saved["started"] is not None:
            datetime.datetime.fromisoformat(saved["started"])
        hosts, issues = saved["hosts"], saved["issues"]
        return all(h["state"] in ("live", "found", "gone", "unknown", "private", "excluded", "large") and isinstance(h["chosen"], bool)
                   and isinstance(h["addresses"], list) and all(p.isdigit() and isinstance(x, dict) for p, x in h["ports"].items()) for h in hosts.values()) \
            and all(i["severity"] in SEVERITIES and i["host"] in hosts and i.keys() >= ISSUE for i in issues) \
            and all(isinstance(x, str) for x in [*saved["done"].values(), *saved["left_out"]])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


class Recon:
    """The state of one client's scan, kept in recon.json in the client's folder."""

    def __init__(self, space, rate=50):
        self.space = space
        self.several = set()      # kinds of results of which there was ever more than one at a time
        self.program = bounty.load(space.folder)      # the rules of a bug bounty program, if this is one
        self.rate = self.program["rate"] if self.program else rate
        self.path = space.folder / "recon.json"
        self.depth, self.ports = "quick", "100"
        self.clear()
        self.damaged = None     # where a saved scan that can't be read was put
        if self.path.exists():
            try:
                saved = json.loads(self.path.read_text())
            except (ValueError, RecursionError):
                saved = None
            if not sound(saved):
                self.damaged = space.folder / f"recon-damaged-{datetime.datetime.now():%Y-%m-%d-%H%M%S}.json"
                self.path.rename(self.damaged)
                return
            self.started, self.hosts, self.issues = saved["started"], saved["hosts"], saved["issues"]
            kinds = [tuple(findings.kind(i)) for i in self.issues]
            self.several = {k for k, n in collections.Counter(kinds).items() if n > 1}
            self.done, self.left_out = saved["done"], saved["left_out"]
            self.outside, self.looked_in = set(self.left_out), saved.get("looked_in")
            self.asked = asked_for(saved)

    def clear(self):
        self.started = None
        self.looked_in = None     # the approved targets when the scan began
        self.unsaved = False      # whether the file lacks something that is here
        self.asked = None     # the ports and checks of the approved half
        self.hosts = {}       # name -> state, addresses, ports
        self.issues = []      # what the checks reported; not confirmed by anyone
        self.done = {}        # stage -> result
        self.left_out = []    # names from public sources that the scope does not cover
        self.numbers = {}     # stage -> run number
        self.percent = None
        self.answered = set()  # names that were looked up again after the approval
        self.sources = []     # (requests, errors) of each public source
        self.outside = set()  # the same names as in left_out, which can be very many
        self.ways = {}        # address of a target -> this computer's own address on the way to it
        self.trouble = ""     # what went wrong with this computer during the stage
        self.lost = 0         # results of this stage that could not be read
        self.dropped = set()  # (host, port) that was open for naabu, and out of reach for httpx after it
        self.slow = []        # ports whose service did not end its answer
        self.stood = {}       # (a made-up name, port) -> the hosts that it stood for when fingerprintx was asked
        self.skipped = []     # web servers that stopped answering during the checks
        self.blocked = {}     # web server -> how many of the checks' requests it slowed or blocked
        self.ended = "done"   # how the checks ended
        self.first = "done"   # and the part of them that ran before
        self.doors = {}       # page that is asked for -> the ports whose front page leads to it
        self.asks = []        # the web servers whose front page is asked for again
        self.unseen = ""      # why that didn't work
        self.at = None        # address -> the hosts that have it, once a port is reported
        self.indexed = []     # the issues that index() has seen
        self.parents = None, {}     # the scope, and what each host belongs under in it
        self.before = None, None    # the files of earlier scans, and the one that news() compares with

    def save(self, during=None):
        """during is a stage that still runs. If nothing is saved after this, Recon has crashed, and the file says that the stage was cut off."""
        self.unsaved, done = True, self.done
        if during:
            done = done | {during.key: CUT}
            part_of = {"lists": "checks", "pages": "checks", "look": "checks", "behind": "web"}.get(during.key)
            if part_of:     # these are parts of another step, and only that one is shown
                done[part_of] = CUT if done.get(part_of, "done") == "done" else f"{done[part_of]}; {CUT}"
        tmp = self.path.with_suffix(".new")
        tmp.write_text(json.dumps({"started": self.started, "hosts": self.hosts, "issues": self.issues,
                                   "done": done, "left_out": self.left_out, "looked_in": self.looked_in, "asked": self.asked and self.asked[:2],
                                   "exposed": bool(self.asked) and "exposed" in self.asked}, indent=1, ensure_ascii=False))
        tmp.replace(self.path)
        self.unsaved = False

    # Starting

    def begin(self):
        """Start again from the scope. The previous result is kept under its own date."""
        self.space.reload_scope()
        self.space.scope.check_open()
        if self.unsaved:        # the disk was full when the last scan ended
            self.save()
        before = dict(vars(self))
        self.clear()
        self.started = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        self.looked_in = self.space.scope.targets
        for entry in self.space.scope.targets:
            if entry.startswith("*."):
                continue
            host = parse_host(entry)
            if is_net(host):
                self.add_network(host)
            else:
                self.add_host(entry)
        kept = None
        try:
            if before["started"] and self.path.exists():
                kept = self.path.rename(self.space.folder / f"recon-{before['started'].replace(':', '')}.json")
            self.save()
        except OSError:
            if kept:
                kept.rename(self.path)
            vars(self).update(before)
            raise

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
        self.space.pins, self.lost, self.trouble = {}, 0, ""
        header = ["-H", self.program["header"]] if self.program and self.program["header"] else []
        quiet = ["-silent", "-nc", "-duc"]
        dns = nameservers()
        ask = ["-r", ",".join(dns)] if dns else []
        if stage.key == "names":
            self.ways = {a: own for a, own in ways([ANYWHERE]).items() if own}
            # It ends with 0 also when no source could be reached. Only its statistics tell, and -silent would hide them.
            return (["subfinder", "-dL", TARGETS, "-json", "-cs", "-rl", rate, "-stats", "-nc", "-duc"],
                    [scope.check(d, passive=True).text for d in self.domains()])
        if stage.key in ("dns", "again"):
            names = [h for h in self.hosts if not is_net(parse_host(h)) and (stage.key == "dns" or self.testable(h))]
            # With -a -aaaa -cname it would say nothing about a name that the DNS servers refuse or fail to look up. This
            # asks for the same three records, and prints a line for each name that got any answer.
            return (["dnsx", "-l", TARGETS, "-json", "-or", "-recon", "-e", "ns,txt,srv,ptr,mx,soa,axfr,caa", "-rl", rate, *ask, *quiet],
                    [scope.check(n).text for n in names])
        for name, h in self.hosts.items():      # the scope may exclude an address since the name was looked up
            if self.testable(name) and not is_net(parse_host(name)):
                h["state"] = self.judge([ipaddress.ip_address(a) for a in h["addresses"]])
        if stage.key == "ports":
            self.look_for_ways()
        chosen = [h for h in sorted(self.hosts, key=sort_name) if self.testable(h)]
        self.space.pins = {h: self.hosts[h]["addresses"] for h in chosen if not is_net(parse_host(h))}
        if stage.key == "ports":
            return (["naabu", "-l", TARGETS, "-json", "-s", "c", "-rate", rate, "-top-ports", self.ports, "-p", EXPOSED, "-ec", *ask, *quiet],
                    [scope.check(h).text for h in chosen])
        open_ports = [(h, p) for h in chosen for p in self.hosts[h]["ports"]]
        if stage.tool == "httpx" and self.program:
            rate = str(max(1, self.rate // 2))      # after a pause it sends up to twice its limit in a second
        if stage.key == "look":
            fronts = {join(h, p): self.hosts[h]["ports"][p]["url"] for h, p in open_ports if "status" in self.hosts[h]["ports"][p]}
            self.asks = [w for w in fronts if w not in self.blocked and w not in self.skipped]
            return (["httpx", "-l", TARGETS, "-json", "-sc", "-pr", "http2", "-nfs", "-rl", rate, "-no-stdin", *header, *quiet],
                    [scope.check(fronts[w]).text for w in self.asks])
        if stage.key == "web":      # -pr http2 also finds servers that speak nothing else. All others still answer as before
            self.dropped = set()
            return (["httpx", "-l", TARGETS, "-json", "-probe", "-sc", "-title", "-server", "-td", "-pr", "http2", "-rl", rate, "-no-stdin", *header, *quiet],
                    [scope.check(join(h, p)).text for h, p in open_ports])
        if stage.key == "behind":
            self.doors = {}
            for h, p in open_ports:
                if (leads := self.hosts[h]["ports"][p].pop("leads", None)) and (page := self.onward(*leads)):
                    self.doors.setdefault(page, []).append((h, p))
            return (["httpx", "-l", TARGETS, "-json", "-sc", "-title", "-pr", "http2", "-nfs", "-rl", rate, "-no-stdin", *header, *quiet],
                    [scope.check(page).text for page in self.doors])
        web = [scope.check(self.hosts[h]["ports"][p]["url"]).text for h, p in open_ports if self.hosts[h]["ports"][p].get("url")]
        rest = [scope.check(join(h, p)).text for h, p in open_ports if not self.hosts[h]["ports"][p].get("url")]
        if stage.key == "services":
            # It passes over an IPv6 address without a word, so each gets a name here that exists only in the scan's hosts file.
            # And it tries only one address of a name, the one that this computer would take first. A port that is open at the
            # name's IPv4 address alone, or at its IPv6 address alone, is asked there, by such a name too.
            self.stood = {}
            for h, p in open_ports:
                if not self.hosts[h]["ports"][p].get("url") and (a := h if ":" in h else self.only_at(h, p)):
                    name = re.sub("[.:]", "-", ipaddress.ip_address(a).exploded) + MADE_UP[":" in a]
                    self.space.pins[name], rest = [a], [f"{name}:{p}" if t == join(h, p) else t for t in rest]
                    self.stood.setdefault((name, p), []).append(h)
            rest = list(dict.fromkeys(rest))        # two names can share the address
            # It can't send a program's header, so httpx finds the web servers before it. Space keeps it to the program's speed.
            return ["fingerprintx", "-l", TARGETS, "--json", *(["--fast"] if self.program and self.rate < SLOW else [])], rest
        # Without -silent, because that hides which hosts it gave up on. It ends with 0 then too.
        # Redirects stay off. With -fhr it compares them with the Host header that a check sends, which can name another machine.
        # -egm is for BLOCKED. A check that tries a list and stops at the first match would also stop at the first refusal, so
        # those run by themselves before it, without BLOCKED.
        lists = ",".join(tries_a_list())
        if stage.key == "lists":
            which, web, rest = ["-id", lists], web if lists else [], []
        elif stage.key == "pages":
            pages = dict.fromkeys(scope.check(x["page"]).text for x in (self.hosts[h]["ports"][p] for h, p in open_ports) if x.get("page"))
            behind = ",".join(looks_behind()) if pages else ""
            which, web, rest = ["-id", behind], list(pages) if behind else [], []
        else:
            which = [*(["-eid", lists] if lists else []), "-t", BLOCKED, "-egm"]
        return (["nuclei", "-l", TARGETS, "-jsonl", "-or", "-ot", *(pace(self.rate) if self.program else ["-rl", rate]), "-ni", "-dr", "-sr", "-sj", "-si", "5",
                 *harmless(), *DEPTHS[self.depth], *header, *(no_header() if header else []), *elsewhere(),
                 "-t", TEMPLATES, *which, "-nc", "-duc"], web + ([] if header else rest))     # it sends web requests without the header to the rest

    def only_at(self, name, port):
        """The address at which a port of a name is open, if it is not open at both the name's IPv4 and its IPv6 address. Else None."""
        h = self.hosts[name]
        found = [a for a in h["ports"][port].get("where", []) if a in h["addresses"]]
        return found[0] if {":" in a for a in found} != {":" in a for a in h["addresses"]} and found else None

    def look_for_ways(self):
        """Leave out hosts that this computer can't reach at all, such as those with only an IPv6 address where the tester has none.

        A scan of them finds nothing, and would look as if it had tested them. If there is no way to any host, the scan says so itself.
        """
        first = {}      # name -> one address of each kind that it has
        for name, h in self.hosts.items():
            h.pop("far", None)
            h.pop("half", None)
            if self.testable(name):
                host = parse_host(name)
                kinds = [sorted(a for a in h["addresses"] if (":" in a) == six) for six in (False, True)]
                first[name] = [str(host.network_address)] if is_net(host) else [found[0] for found in kinds if found]
        there = ways({a for found in first.values() for a in found})
        open_ways = {a: own for a, own in there.items() if own}
        for name, found in first.items():
            lost = [a for a in found if not there[a]]
            if open_ways and lost == found:      # a network too: its first address shows the way to all of it
                self.hosts[name].update(far=True, chosen=False)
            elif open_ways and lost:
                self.hosts[name]["half"] = "IPv6" if ":" in lost[0] else "IPv4"     # what is open only at such an address stays unseen
        self.ways = dict(list((open_ways or there).items())[:200])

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

    def cazo_command(self, domain, server, resume=None):
        """The approved scan of one domain. Only the domain's name is sent. With resume, no scan is started: it waits for that one."""
        self.space.scope.check_open()
        if domain not in self.cazo_domains():
            raise ScopeError(f"{domain} is not approved with all its subdomains")
        wait = ["--server", server, "--timeout", str(CAZO_WAIT)]
        if resume:
            if not SCAN_ID.fullmatch(resume):
                raise ScopeError("that is not the ID of a scan")
            return ["valcon", "scan", "--resume", resume, *wait, "--json"], [domain]
        return ["valcon", "scan", domain, "--type", "full", *wait, "--yes", "--json"], [domain]

    def cazo_left(self):
        """A scan that CAZO's server was asked for from here, and whose results never came: (its ID, the domain), or None.

        The server goes on when valcon stops waiting, is stopped or loses the connection. Only the last run counts, and
        not one that the server ended itself. The ID is read from what valcon wrote, so it is the server's word.
        """
        try:
            runs = [r for r in self.space.runs() if list(r["command"])[:2] == ["valcon", "scan"]]
            last = max(runs, key=lambda r: r["run"], default=None)
            if not last or last["result"] == "exit 0":
                return None
            output = self.space.output(last["run"])
        except (OSError, KeyError, TypeError):
            return None
        said = re.search(r"^Scan (\S+) of (\S+)$", output, re.M)
        if not said or re.search(r"^valcon: The scan ended as ", output, re.M):
            return None
        if not SCAN_ID.fullmatch(said[1]) or said[2] not in self.cazo_domains():
            return None
        return said[1], said[2]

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
        # It says so if CAZO tested only a part, or found more than it sent.
        self.done["cazo"] = "; ".join(line(n, 200) for n in found.get("notes") or [] if not str(n).startswith("The score")) or "done"
        self.save()
        return len(self.issues) - before

    def add_issue(self, issue):
        if issue["severity"] not in SEVERITIES:
            issue["severity"] = "info"
        self.index()
        if (issue["check"], issue["title"], issue["at"], tuple(issue["shown"])) not in self.known:
            self.issues.append({"id": len(self.issues) + 1, **issue, "reported": False})
            self.index()
            kind = findings.kind(issue)
            near = self.by_kind[tuple(kind)]
            if len(near) > 1:
                self.several.add(tuple(kind))
            if len(near) == 2:
                findings.several(self.space, kind)
            try:
                found = self.space.findings()
            except Damaged:     # the window says so. The scan's results are kept all the same
                return
            held = [i["id"] for f in found if "from" in f for i in findings.results(f, near)]       # confirmed after an earlier scan
            old = [i["id"] for f in found if "from" not in f for i in findings.results(f, near)] if any(i["reported"] for i in near) else []
            for i in near:      # a second result of a kind can change what the first one is
                i["reported"] = i["id"] in held or i["reported"] and i["id"] in old
        elif issue.get("matched"):      # one check can report each of its parts as a result of its own
            same = next(i for i in self.by_kind[tuple(findings.kind(issue))] if i["shown"] == issue["shown"])
            same["matched"] = list(dict.fromkeys([*same.get("matched", []), *issue["matched"]]))[:30]

    def index(self):
        """Sort the issues that are new by host. To look through all issues for each host takes seconds in a large company."""
        if self.indexed is not self.issues or len(self.issues) < self.count:
            self.indexed, self.count, self.by_host, self.by_kind, self.known = self.issues, 0, {}, {}, set()
        for i in self.issues[self.count:]:
            self.by_host.setdefault(i["host"], []).append(i)
            self.by_kind.setdefault(tuple(findings.kind(i)), []).append(i)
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
        self.asked = [ports, depth, "exposed"]    # a scan from before EXPOSED has no third entry, and is no measure for new ports
        self.space.log("approved", scan="active", targets=[n for n in self.hosts if self.testable(n)], depth=depth,
                       ports=f"top {ports}, databases and control panels", rate=self.rate)

    # Results

    def feed(self, stage, text):
        """Take one line of a tool's output. Returns the hosts that changed."""
        try:
            r = json.loads(text)
        except (ValueError, RecursionError):
            self.lost += text.startswith("{")
            if stage.key == "names" and (said := SOURCE.fullmatch(text)):
                self.sources.append((int(said[2]), int(said[3])))
            elif stage.key == "services" and (said := GAVE_UP.fullmatch(text)):
                host, _, port = said[1].rpartition(":")
                self.slow += [join(n, port) for n in self.stood.get((host, port), [])] or [said[1]]
            elif stage.tool == "nuclei" and (said := SKIPPED.match(text)):
                self.skip(said[1])
            return []
        if not isinstance(r, dict):
            return []
        try:
            return self.on_checks(r, stage.key) if stage in (LISTS, PAGES) else getattr(self, "on_" + stage.key)(r)
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError, ScopeError):
            return []  # a line that is not a result, or a host that is not approved

    def skip(self, where):
        """Nuclei leaves a host alone after too many failed requests. Only a web server is worth a word: it tries web requests on every port."""
        name, port = where.rsplit(":", 1)[0].strip("[]"), where.rsplit(":", 1)[-1]
        if self.hosts.get(name, {}).get("ports", {}).get(port, {}).get("url") and where not in self.skipped:
            self.skipped.append(where)

    def own(self, host):
        """The approved host that a result belongs to. Raises ScopeError for any other."""
        name = self.space.scope.check(str(host)).text
        if name not in self.hosts:
            net = parse_host(name)
            if not is_net(net) or not any(self.testable(n) and matches(net, n) for n in self.hosts if is_net(parse_host(n))):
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
            if name not in self.outside:
                self.outside.add(name)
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
        h["state"] = self.judge(found) if found or self.answers(r) else "unknown"
        h["chosen"] = h["state"] == "live"
        return [name]

    @staticmethod
    def answers(r):
        """Whether DNS said that a name has no address, and not that the lookup failed."""
        return r.get("status_code", "NOERROR") in ("NOERROR", "NXDOMAIN")

    def on_again(self, r):
        name = self.own(r["host"])
        if not self.testable(name) or not (r.get("a") or r.get("aaaa") or self.answers(r)):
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
        port, address = str(int(r["port"])), str(ipaddress.ip_address(r["ip"]))
        # Names are scanned by their address, those that share one only once.
        if self.at is None:
            self.at = {}
            for n, h in self.hosts.items():
                for a in h["addresses"]:
                    self.at.setdefault(a, []).append(n)
        same = [n for n in self.at.get(address, []) if self.testable(n)]
        if not same or address in self.hosts and self.testable(address):    # an address that is approved as such, not as part of a network
            same = list(dict.fromkeys([*same, self.own(address)]))
        for n in same:
            h = self.hosts[n]
            if len(h["ports"]) >= SHOWN_PORTS:
                h["many"] = True
                continue
            p = h["ports"].setdefault(port, {})
            if address in h["addresses"] and n != address:      # where fingerprintx has to ask
                p["where"] = sorted({*p.get("where", []), address})
            if r.get("cdn"):
                h["cdn"] = line(r.get("cdn-name") or "yes", 40)
        return same

    def on_services(self, r):
        host, port = r.get("host") or r["ip"], str(int(r["port"]))
        names = [self.own(n) for n in self.stood.get((host, port), [])] or [self.own(r["ip"] if host.endswith(MADE_UP) else host)]
        for name in names:
            p = self.hosts[name]["ports"][port]
            p["service"], p["tls"] = line(r["protocol"], 30), bool(r.get("tls"))
            meta = r.get("metadata") or {}
            p["product"] = line(r.get("version") or meta.get("banner") or "", 120)
            if p["service"] in ("http", "https"):
                secure = p["service"] == "https" or p["tls"]
                p["url"] = Target(f"{'https' if secure else 'http'}://{join(name, r['port'])}").text
        return names

    def on_web(self, r):
        t = Target(r["input"].split("://")[-1])
        if r.get("failed"):     # most often a port without a web server
            if UNREACHED.search(str(r.get("error"))):
                self.dropped.add((self.own(t.text.rsplit(":", 1)[0].strip("[]")), str(t.port)))
            return []
        if str(r.get("port") or t.port) != str(t.port):
            return []       # where 443 speaks no TLS, httpx asks port 80 instead, and the other way round
        name = self.own(t.text.rsplit(":", 1)[0].strip("[]"))
        p = self.hosts[name]["ports"][str(t.port)]
        p["service"] = "https" if r["scheme"] == "https" else "http"
        p["tls"] = p["service"] == "https"
        p["url"] = Target(f"{p['service']}://{join(name, t.port)}").text
        p["status"], p["title"] = int(r["status_code"]), line(r.get("title") or "", 160)
        p["product"] = line(r.get("webserver") or p.get("product") or "", 120)
        p["tech"] = [line(x, 60) for x in r.get("tech") or []][:20]
        if r.get("location"):
            p["leads"] = [p["url"] + "/", str(r["location"])[:2000]]
        return [name]

    def onward(self, page, location):
        """The page that another one leads to, if it is on a web server that this scan found and may test, else None.

        No tool follows a redirect by itself, because it can lead to a machine that nobody approved.
        """
        try:
            t = self.space.scope.check(urljoin(page, location).split("#")[0])
        except (ValueError, ScopeError):
            return None
        name = t.host if isinstance(t.host, str) else Target(str(t.host)).text
        url = urlsplit(t.text)
        front = self.hosts[name]["ports"].get(str(t.port or (443 if url.scheme == "https" else 80)), {}).get("url", "") if name in self.hosts and self.testable(name) else ""
        path = (url.path or "/") + (f"?{url.query}" if url.query else "")
        return front + path if front.startswith(url.scheme + ":") and path != "/" else None

    def on_behind(self, r):
        page = r["input"]
        fronts = self.doors.pop(page, [])
        for h, port in fronts:
            p = self.hosts[h]["ports"][port]
            if r.get("location"):
                p["leads"] = [page, str(r["location"])[:2000]]
            else:
                p["page"], p["inside"] = page, line(r.get("title") or "", 160)
        return [h for h, _ in fronts]

    def on_look(self, r):
        t = Target(r["input"].split("://")[-1])
        name = self.own(t.text.rsplit(":", 1)[0].strip("[]"))
        where, code = join(name, t.port), int(r["status_code"])
        if where in self.asks:
            self.asks.remove(where)
            if code in REFUSALS and code != self.hosts[name]["ports"][str(t.port)]["status"]:
                self.blocked[where] = 0
        return []

    def on_checks(self, r, key="checks"):
        if "percent" in r and "template-id" not in r:
            self.percent = min(100, int(r["percent"]))
            return []
        if r["template-id"] == "valcon-blocked":
            where = join(self.own(Target(r["host"].split("://")[-1]).host), r["port"])
            self.blocked[where] = self.blocked.get(where, 0) + 1
            return []
        info = r["info"]
        known = info.get("classification") or {}
        numbers = [line(x, 40).upper() for k in ("cve-id", "cwe-id") for x in known.get(k) or []][:6]
        if known.get("cvss-score"):
            numbers.append(line(f"CVSS {known['cvss-score']} {known.get('cvss-metrics') or ''}", 120))
        name = self.own(Target(r["host"].split("://")[-1]).host)      # an IPv6 address has no brackets here
        asked = clean(r.get("curl-command") or "").strip()      # with its line breaks, which are part of the request
        self.add_issue({
            "check": line(r["template-id"], 100), "title": line(info["name"], 200), "severity": str(info.get("severity", "")).lower(),
            "host": name, "port": str(r.get("port") or ""), "at": line(r.get("matched-at") or r["host"], 500),
            "about": clean(info.get("description") or "").strip()[:2000], "fix": clean(info.get("remediation") or "").strip()[:2000],
            "shown": [line(str(x)[:2000], 200) for x in (r.get("extracted-results") or [])[:5]],      # a hostile page can give 20,000, or a very long one
            "links": [u for u in info.get("reference") or [] if str(u).startswith("https://")][:5], "run": self.numbers.get(key),
            "matched": [line(r["matcher-name"], 100)] if r.get("matcher-name") else [], "numbers": numbers,
            "repeat": asked if len(asked) <= 4000 else asked[:3999] + "…"})
        return [name]

    def finish(self, stage, result):
        """A stage ended. result is "done", "nothing to do", "stopped" or a reason.

        The tools say that all went well when it did not, so "done" stays only if nothing here speaks against it.
        """
        self.percent = None
        names = [h for n, h in self.hosts.items() if not is_net(parse_host(n))]
        if stage.key == "dns" and result == "done":
            for h in names:
                if h["state"] == "found":
                    h["state"] = "unknown"
            if names and all(h["state"] == "unknown" for h in names):
                result = NO_ANSWER
        if stage.key == "again" and result == "done":
            silent = [h for n, h in self.hosts.items() if self.testable(n) and not is_net(parse_host(n)) and n not in self.answered]
            if silent and not self.answered:
                result = NO_ANSWER
            else:
                for h in silent:
                    h["state"], h["chosen"] = "unknown", False
        if result == "done" and stage.key == "names" and any(n for n, _ in self.sources) and all(errors >= n for n, errors in self.sources):
            result = "none of the public sources could be reached"
        if result == "done" and self.lost:
            result = f"{self.lost} result{'' if self.lost == 1 else 's'} could not be read"
        if result == "done" and stage.key == "services" and self.slow:
            result = f"these did not end their answer, so it is not known what they are: {line(', '.join(self.slow), 300)}"
        if stage.key == "web" and result == "done":
            # The internet connection broke, or a firewall turned the tester away. Then the scan of the ports missed some too.
            away = [n for n in sorted(self.hosts, key=sort_name) if (ports := self.hosts[n]["ports"]) and self.testable(n) and all((n, p) in self.dropped for p in ports)]
            if away:
                result = f"these had open ports and then could no longer be reached, so results can be missing: {line(', '.join(away), 300)}"
                if self.done.get("ports") == "done":
                    self.done["ports"] = result
        if stage.key == "cazo" and result == "stopped":
            result = "Recon no longer waits for it, but CAZO's servers may go on with the scan"
        if result == "done" and self.trouble and stage.key not in ("dns", "again"):     # these two count the names without an answer
            result = f"results can be missing, because {self.trouble}"
        if stage.key == "behind" and result not in ("done", "nothing to do") and self.done.get("web") == "done":
            self.done["web"] = result
        if stage.key in ("lists", "pages"):
            if stage is LISTS or result not in ("done", "nothing to do"):
                self.first = result
            if result not in ("done", "nothing to do"):
                self.done["checks"] = result
        if stage.key == "checks":
            self.ended = self.first if result == "done" and self.first != "nothing to do" else result
            result = self.checked()
        self.done[stage.key] = result
        if stage.key == "look":     # what it saw is about the checks
            if result == "done":
                self.skipped += self.asks
            elif result != "nothing to do":
                self.unseen = result
            self.done["checks"] = self.checked()
        self.save()

    def checked(self):
        """How the checks ended, with every reason why they are not complete."""
        if self.ended in ("stopped", "nothing to do"):
            return self.ended
        why = [] if self.ended == "done" else [self.ended]
        if self.skipped:
            why.append(f"not every check ran, because these stopped answering: {line(', '.join(self.skipped), 300)}")
        if self.blocked:
            most = sorted(self.blocked, key=lambda w: -self.blocked[w])
            shown = [w + (f" ({n} request{'' if n == 1 else 's'})" if (n := self.blocked[w]) else "") for w in most[:20]]
            why.append(f"these servers {REFUSED}, so weaknesses there can be missing: {', '.join(shown)}" + (f" and {len(most) - 20} more" if len(most) > 20 else ""))
        if self.unseen:
            why.append(f"it is not known if a server {REFUSED}: {self.unseen}")
        return "; ".join(why) or "done"

    def unfinished(self, running=False):
        """What this scan did not do, or only in part: [(step, why)]."""
        found = [(s.title, self.done.get(s.key, "not run")) for s in [*STAGES, CAZO] if s.key in self.done or s is not CAZO and not running]
        silent = sum(h["state"] == "unknown" for h in self.hosts.values())
        if silent and self.done.get("dns") == "done":
            found.insert(0, ("DNS", f"no answer for {silent} name{'' if silent == 1 else 's'}"))
        if far := [n for n, h in self.hosts.items() if h.get("far")]:
            found.append(("Ports", f"this computer has no way to these, so they were not tested: {line(', '.join(far), 300)}"))
        for kind in ("IPv4", "IPv6"):
            if half := [n for n, h in self.hosts.items() if h.get("half") in (kind, kind == "IPv6")]:      # True is what an older scan saved
                found.append(("Ports", f"this computer has no way to the {kind} addresses of these, so only their other addresses were tested: {line(', '.join(half), 300)}"))
        if many := sum(bool(h.get("many")) for h in self.hosts.values()):
            found.append(("Ports", f"only {SHOWN_PORTS} open ports of {many} host{'' if many == 1 else 's'} were looked at, because nearly every port answers"))
        return [(title, why) for title, why in found if why not in ("done", "nothing to do")]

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
        hosts, done, asked = old["hosts"], old["done"], asked_for(old)
        found = {}
        names = done.get("names") == self.done.get("names") in ("done", "nothing to do")
        looked_in = tuple("." + t.removeprefix("*.") for t in old.get("looked_in") or self.space.scope.targets)
        known = set(old["left_out"])
        same = {k: done.get(k) == "done" == self.done.get(k) and asked is not None and asked == self.asked for k in ("ports", "web", "checks")}
        issues = {(i["check"], i["title"], i["at"]) for i in old["issues"]}
        for name, h in self.hosts.items():
            before, new = hosts.get(name), []
            if h["state"] == "live" and names and not is_net(parse_host(name)) \
                    and (before["state"] == "gone" if before else name not in known and f".{name}".endswith(looked_in)):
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
                if sound(saved) and saved["done"].get("dns") == "done":
                    return saved
            except (OSError, ValueError, KeyError, TypeError, RecursionError):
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

    def same(self, issue):
        """The other issues that may be the same weakness: what the same check reported elsewhere, and what other checks reported about the same page."""
        page = lambda i: (i["host"], findings.path(i["at"]))
        return [i for i in self.issues if i is not issue and not i["reported"] and
                ((i["check"], i["title"]) == (issue["check"], issue["title"]) or page(i) == page(issue) and page(i)[1] not in ("", "/"))]

    def to_report(self, issue, title, severity, impact, fix, also=(), alone=False, **more):
        """Record an issue as a finding, in the tester's words, after they have confirmed it.

        also is where else they confirmed it. alone says whether it was the only one of its kind, for when a new scan has not found it yet.
        """
        output = self.space.output(issue["run"])
        if issue["at"] in output and "\x1b" not in output:      # to clean a large output takes seconds
            evidence = issue["at"]
        else:
            output = " ".join(clean(output).lower().split())
            evidence = next((e for e in (issue["at"], issue["check"]) if e.lower() in output), "")
        finding = self.space.check_finding({"title": title, "severity": severity, "target": join(issue["host"], issue["port"]),
                                            "run": issue["run"], "evidence": evidence})
        finding |= findings.words(more | {"impact": impact, "fix": fix})
        finding |= {k: more[k] for k in ("pictures", "fixed") if more.get(k)}
        finding["also"] = [at for at in dict.fromkeys(i["at"] for i in also) if at != issue["at"]]
        for i in also:
            self.space.scope.check(join(i["host"], i["port"]))
        here = any(findings.kind(i) == findings.kind(issue) for i in self.issues)
        finding["from"] = [findings.source(findings.origin(i), alone and tuple(findings.kind(i)) not in self.several if i is issue and not here else findings.alone(i, self.issues)) for i in (issue, *also)]
        self.space.add_finding(finding)
        self.space.log("finding added", finding=finding)
        for i in (issue, *also):
            i["reported"] = True
        self.confirmed(finding)

    def confirmed(self, finding):
        """Mark the issues of a finding. A new scan can have replaced the list since its form was opened."""
        for i in findings.results(finding, self.issues):
            i["reported"] = True
        self.save()

    def out_of_report(self, finding):
        """Its issues are leads again, and so is any other that no finding holds. finding is no longer in the list."""
        rest = self.space.findings()
        held = [i["id"] for f in rest for i in findings.results(f, self.issues)]
        for i in findings.results(finding, self.issues):
            if not any(i in findings.results(f, self.issues) and ("from" in f or f["title"] == i["title"]) for f in rest):
                i["reported"] = False
        for i in self.issues:
            i["reported"] = i["reported"] and i["id"] in held
        self.save()
