"""The tools that the assistant may suggest, and how their command lines are built.

The model names a tool, targets and options from this table. It never writes a command
line. Anything that is not listed here is refused, including options that write files,
load configuration, use a proxy, follow redirects or upload results.
"""
import ipaddress
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import program
from .scope import is_net, parse_host

WORDLISTS = {
    "small": "/usr/share/seclists/Discovery/Web-Content/common.txt",
    "medium": "/usr/share/seclists/Discovery/Web-Content/raft-medium-directories.txt",
    "files": "/usr/share/seclists/Discovery/Web-Content/raft-medium-files.txt",
}
PORTS = r"\d{1,5}(-\d{1,5})?(,\d{1,5}(-\d{1,5})?)*"
NAMES = r"[a-z0-9][a-z0-9_-]*(,[a-z0-9][a-z0-9_-]*)*"


class ToolError(Exception):
    """A request that this table does not allow."""


@dataclass
class Option:
    help: str
    flag: str
    value: str | dict | None = None  # a pattern, a table of choices, or None for a switch
    default: str | None = None


@dataclass
class Tool:
    purpose: str
    contact: str           # what the tester should know before approving
    args: list             # {list} {target} {rate} {dns} are filled in
    options: dict = field(default_factory=dict)
    targets: str = "any"   # any, domain, host, hostport or url
    single: bool = False
    passive: bool = False
    last: bool = False     # the target goes after the options
    path: str = ""         # added to a url target that lacks it
    web: str = ""          # the option that adds a header, for a tool that sends web requests

    def usage(self):
        parts = []
        for name, o in self.options.items():
            if isinstance(o.value, dict):
                name += "=" + "|".join(o.value)
            elif o.value:
                name += "=..."
            parts.append(f"{name} ({o.help})")
        return "; ".join(parts) or "none, so leave the list empty"


PD = ["-silent", "-nc", "-duc"]
DNS = ["-r", "{dns}"]

TOOLS = {
    "subfinder": Tool(
        "Find a domain's subdomains in public sources.",
        "Sends the domain name to public search services, not to the client.",
        ["-dL", "{list}", "-rl", "{rate}", *PD], targets="domain", passive=True),
    "dnsx": Tool(
        "Check which names exist in DNS, and read their records. It does not show web servers: httpx does.",
        "Sends DNS queries for these names.",
        ["-l", "{list}", "-rl", "{rate}", "-re", *DNS, *PD],
        {"cname": Option("CNAME records", "-cname"), "mx": Option("mail servers", "-mx"),
         "txt": Option("TXT records", "-txt"), "ns": Option("name servers", "-ns"),
         "a": Option("IPv4 addresses, the default", "-a"), "aaaa": Option("IPv6 addresses", "-aaaa")},
        targets="domain"),
    "naabu": Tool(
        "Find open TCP ports.",
        "Connects to many ports on each target. Firewalls and monitoring will notice.",
        ["-l", "{list}", "-s", "c", "-rate", "{rate}", *DNS, *PD],
        {"ports": Option("ports such as 80,443,8000-8100", "-p", PORTS),
         "top": Option("the most common ports, databases and control panels", "-top-ports", {"100": "100", "1000": "1000"})}, targets="host"),
    "fingerprintx": Tool(
        "Identify the service behind an open port. Targets are HOST:PORT.",
        "Connects to each port and exchanges a few messages.",
        ["-l", "{list}", "--json"], targets="hostport"),
    "httpx": Tool(
        "Find live web servers: status, title, server and technologies.",
        "Sends a few web requests to each target.",
        ["-l", "{list}", "-rl", "{rate}", "-sc", "-title", "-server", "-td", "-location", "-no-stdin", *DNS, *PD],
        {"ports": Option("ports to try", "-p", PORTS), "ip": Option("show the address", "-ip"),
         "cdn": Option("show the CDN or firewall", "-cdn")}, web="-H"),
    "testssl": Tool(
        "Check one server's encryption and certificate. Takes a few minutes.",
        "Opens many TLS connections to one server.",
        ["--color", "0", "--warnings", "batch"],
        {"protocols": Option("protocol versions only", "-p"),
         "certificate": Option("certificate and defaults only", "-S"),
         "vulnerabilities": Option("known TLS weaknesses only", "-U")}, single=True, last=True, web="--reqheader"),
    "katana": Tool(
        "Crawl a website and list its pages.",
        "Requests many pages. It stays on the same host name.",
        ["-list", "{list}", "-fs", "fqdn", "-dr", "-rl", "{rate}", *DNS, *PD],
        {"depth": Option("how deep, 1 to 5", "-d", r"[1-5]"),
         "javascript": Option("also read links in JavaScript", "-jc")}, targets="url", web="-H"),
    "ffuf": Tool(
        "Guess paths on one website from a wordlist. FUZZ marks the place in the address.",
        "Sends thousands of web requests to one site.",
        ["-u", "{target}", "-rate", "{rate}", "-ac", "-se", "-noninteractive", "-s"],
        {"wordlist": Option("which list", "-w", WORDLISTS, "small"),
         "extensions": Option("such as .php,.bak", "-e", r"\.[a-z0-9]{1,8}(,\.[a-z0-9]{1,8})*"),
         "status": Option("status codes to show", "-mc", r"\d{3}(,\d{3})*")},
        targets="url", single=True, path="/FUZZ", web="-H"),
    "nuclei": Tool(
        "Check web servers and services for known weaknesses. It follows no redirect, so give it the page that httpx shows one to as well.",
        "Sends test requests for known weaknesses. This is active testing.",
        ["-l", "{list}", "-rl", "{rate}", "-ni", "-dr", "-nc", "-duc"],   # -silent would hide which hosts it gave up on
        {"severity": Option("critical, high, medium, low or info", "-severity",
                            r"(critical|high|medium|low|info)(,(critical|high|medium|low|info))*"),
         "tags": Option("subjects such as cve,tls,exposure", "-tags", NAMES),
         "id": Option("one check, such as CVE-2021-44228", "-id", r"[A-Za-z0-9][A-Za-z0-9_-]*")}, web="-H"),
}

# What testssl checks by itself, without BREACH: its request for that can't send a program's header.
WEAKNESSES = "-H -I -T -BB -SI -R -C -O -Z -W -A -L -WS -F -J -D -4".split()
EVERYTHING = ["-p", "-s", "-f", "-P", "-S", "-h", "-c", *WEAKNESSES]

# Installed in Valcon, but run by the tester. The assistant only explains them.
MANUAL = {
    "amass": "deeper domain and network mapping",
    "gowitness": "screenshots of web services",
    "gobuster": "guessing directories, DNS names and virtual hosts",
    "dirsearch": "guessing web paths with built-in lists",
    "bloodhound": "attack paths in Active Directory, when the permission covers internal systems",
    "zaproxy": "testing web applications by hand (ZAP)",
    "sqlmap": "confirming database injection",
    "msfconsole": "confirming that a weakness is exploitable (Metasploit)",
    "nmap": "finding hosts, open ports and services (run by hand, like sqlmap, for its licence)",
    "wireshark": "capturing and reading network traffic",
    "john": "recovering passwords from hashes on the processor",
    "hashcat": "recovering passwords from hashes with a graphics card or processor backend",
}


def installed(name):
    return shutil.which(name, path="/usr/local/bin:/usr/bin:/bin") is not None


def nameservers(path="/etc/resolv.conf"):
    """The system's DNS servers. Some tools would otherwise ask public ones, which learn a client's names and don't know the internal ones."""
    try:
        found = re.findall(r"^\s*nameserver\s+(\S+)", Path(path).read_text(), re.M)
    except OSError:
        return []
    return [a for a in found if "%" not in a and address(a)]  # the tools can't use fe80::1%eth0


def address(text):
    """An IP address, or None."""
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None


def build(name, targets, options, scope, list_file, rate, rules=None):
    """Check a request and return (argument list, targets). Writes nothing.

    rules are those of the bug bounty program that the client folder is for: its header goes with every web request.

    Raises ToolError or ScopeError if anything about it is not allowed.
    """
    tool = TOOLS.get(name)
    if not tool:
        hint = " The tester runs it by hand." if name in MANUAL else ""
        raise ToolError(f"{name!r} is not a tool that can be run here.{hint}")
    if not targets:
        raise ToolError('no targets were given. Give approved targets, or ["run 1"] for all hosts that run 1 printed')
    if tool.single and len(targets) > 1:
        raise ToolError(f"{name} takes one target at a time")
    header = rules.header if rules else ""
    if header and name == "fingerprintx":
        raise ToolError("fingerprintx can't send the header that this program asks for. Use httpx to find web servers")
    if rules:
        rate = min(rate, rules.rate)
        if name in ("httpx", "katana"):  # after a pause they send up to twice their limit in a second
            rate = max(1, rate // 2)
        if name == "ffuf":  # it repeats a request that failed without counting it, and sends the two requests of -acc at once
            rate = max(1, (rate - 2) // 2)
    scope.check_open()
    checked = [scope.check(t, passive=tool.passive) for t in dict.fromkeys(targets)]

    for i, t in enumerate(checked):
        is_name = isinstance(t.host, str)
        six = not is_name and t.host.version == 6
        if tool.targets == "domain" and (not is_name or t.port or t.is_url):
            raise ToolError(f"{name} needs plain domain names, not {t.text}")
        if tool.targets == "hostport" and (t.is_url or not t.port):
            raise ToolError(f"{name} needs HOST:PORT, not {t.text}")
        if (tool.single or tool.targets == "url") and not is_name and t.host.num_addresses > 1:
            raise ToolError(f"{name} needs one server, not the network {t.text}. httpx finds the web servers in it")
        if name == "testssl" and t.text.startswith("http://"):
            raise ToolError(f"{t.text} has no encryption to check. Give the https:// address or HOST:PORT")
        if name == "nuclei" and header and not t.is_url:  # it looks for a web server first, and that request can't send the header
            raise ToolError(f"nuclei needs web addresses in this program, such as those that httpx prints, not {t.text}")
        if tool.targets == "host":
            checked[i] = scope.check(str(t.host))
        if six and name == "httpx" and t.host.num_addresses > 1:
            raise ToolError(f"httpx can't take the IPv6 network {t.text}. naabu finds the open ports in it")
        if six and name == "httpx" and not t.port and not t.is_url:
            t.text = f"[{t.text}]"  # it skips the address without brackets
        if six and not t.port and not t.is_url and (tool.single or tool.targets == "url"):
            t = checked[i] = scope.check(f"[{t.text}]:443")
        if name == "fingerprintx" and six:  # it skips these and says nothing
            raise ToolError(f"fingerprintx can't take the IPv6 address {t.text}. Use the host's name")
        if tool.targets == "url" and not t.is_url:
            if t.port not in (None, 80, 443):
                raise ToolError(f"{t.text} can be http or https. Give {name} the web address, such as the one that httpx prints")
            checked[i] = t = scope.check(f"http{'' if t.port == 80 else 's'}://{t.text}")
        if tool.path and "FUZZ" not in t.text:
            checked[i] = scope.check(t.text.partition("?")[0].rstrip("/") + tool.path)

    chosen = {}
    for text in options:
        key, _, value = str(text).strip().lstrip("-").partition("=")
        if key.lower() in ("", "none") and not value:  # the model's way of saying that it wants no option
            continue
        if key not in tool.options:
            raise ToolError(f"{name} has no option {key!r} here. It has: {tool.usage()}")
        chosen[key] = value.strip()
    fill = {"{list}": str(list_file), "{target}": checked[0].text, "{rate}": str(rate)}
    argv = [name, *(fill.get(a, a) for a in tool.args)]
    if "{dns}" in argv:
        at, servers = argv.index("{dns}"), nameservers()
        argv[at - 1:at + 1] = ["-r", ",".join(servers)] if servers else []
    excluded = [e for e in scope.exclude if not e.startswith("*.") and is_net(parse_host(e))]
    if name == "naabu" and excluded:
        argv += ["-eh", ",".join(excluded)]
    if name == "naabu" and any(is_net(t.host) and t.host.version == 6 for t in checked):
        argv.append("-json")  # or it prints fd00::1:80, which reads as another address
    if name == "httpx" and "ports" not in chosen:  # or it tries https first for an http:// address. With ports it would skip them
        argv.append("-nfs")
    if name == "testssl" and is_net(checked[0].host) and checked[0].host.version == 6:
        argv.append("-6")
    for key, o in tool.options.items():
        value = chosen.get(key, o.default)
        if value is None:
            continue
        if o.value is None:
            argv.append(o.flag)
        elif isinstance(o.value, dict):
            if value not in o.value:
                raise ToolError(f"{key} must be one of: {', '.join(o.value)}")
            argv += [o.flag, o.value[value]]
        elif re.fullmatch(o.value, value):
            argv += [o.flag, value]
        else:
            raise ToolError(f"{value!r} is not a valid value for {key}")
    if name == "naabu" and "ports" not in chosen:
        argv += [*([] if "top" in chosen else ["-top-ports", "100"]), "-p", program.EXPOSED]
    if rules and name == "ffuf":  # -ac sends six requests at once, whatever the limit is
        at = argv.index("-ac")
        argv[at:at + 1] = ["-acc", "valcon-7c1e", "-acc", "valcon-not-here-93b5d0"]
    if rules and name == "katana":  # it doesn't count a request that it repeats either
        argv += ["-retry", "0"]
    if rules and name == "fingerprintx" and rate < program.SLOW:
        argv.append("--fast")
    if rules and name == "nuclei":
        at = argv.index("-rl")
        argv[at:at + 2] = program.pace(rate)
    if name == "nuclei":
        argv += [*program.harmless(), *program.elsewhere()]
        if kind := program.left_out(chosen.get("id", "")):
            raise ToolError(f"Valcon doesn't run the check {chosen['id']}, because it {kind}. The tester can run it by hand, "
                            "if the client agrees to that")
        if Path(program.BLOCKED).is_file():
            argv = seeing_refusals(argv)
    if header and tool.web:
        if name == "nuclei":
            argv += program.no_header()
        if name == "testssl":
            argv = [b for a in argv for b in (WEAKNESSES if a == "-U" else [a])] + ([] if chosen else EVERYTHING)
        argv += [tool.web, header]
    if tool.last:
        argv.append(checked[0].text)
    return argv, list(dict.fromkeys(t.text for t in checked))


def seeing_refusals(argv):
    """Nuclei's command, so that it also reports each answer of a server that slows or blocks it. That sends no request more."""
    for flag in ("-tags", "-id"):
        if flag in argv:
            argv[argv.index(flag) + 1] += f",{program.BLOCKING}"
    if "-severity" in argv:     # all of nuclei's filters must fit at once, and this one has no name for it
        at = argv.index("-severity")
        argv[at:at + 2] = ["-tc", f"severity in ({','.join(map(repr, argv[at + 1].split(',')))}) || id == '{program.BLOCKING}'"]
    return [*argv, "-t", program.TEMPLATES, "-t", program.BLOCKED, "-egm"]


def service(row):
    """HOST:PORT from a line of fingerprintx, which gives the two apart."""
    try:
        found = json.loads(row[0])
        return " ".join(f"[{h}]:{found['port']}" if ":" in h else f"{h}:{found['port']}" for h in (found.get("host"), found.get("ip")) if h)
    except (ValueError, KeyError, TypeError):
        return row[0]


def hosts_in(output):
    """Host names, addresses and HOST:PORT pairs that a tool printed, in order. A version number such as 2.4.49 is none."""
    output = re.sub(r'^\{"(?:host|ip)":".*\}$', service, output, flags=re.M)
    found = []
    for url, six, port, name, end in re.findall(
            r"(https?://(?:\[[0-9a-f:.]+\]|[^\s\"'<>\[\],])[^\s\"'<>\[\],]*)|\[([0-9a-f:.]*:[0-9a-f:.]*)\](:\d{1,5}\b)?"
            r"|\b((?:[a-z0-9_-]+\.)+([a-z0-9-]+)(?::\d{1,5})?)\b", output, re.I):
        if url:
            scheme, host, rest = re.fullmatch(r"(https?://)([^/]*)(.*)", url.rstrip("."), re.I).groups()
            # httpx leaves the brackets of an IPv6 address out
            found.append(scheme + (f"[{host}]" if ":" in host and address(host) else host) + (rest if rest != "/" else ""))
        elif six and address(six):
            found.append(f"[{six}]{port}" if port else six)
        elif name and (end[0].isalpha() or address(name.partition(":")[0])):
            found.append(name)
    return list(dict.fromkeys(found))
