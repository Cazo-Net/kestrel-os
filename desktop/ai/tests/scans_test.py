#!/usr/bin/env python3
"""Run every scan that Hakyon can suggest, with the real tools, against small servers of its own.

Everything happens in a sealed container that has no network. Run it as root in Debian 13 with Valcon's scan tools,
dnsmasq, iproute2, openssl and bubblewrap:

    docker run --rm --privileged --network none -v "$PWD/../../..:/src:ro" IMAGE /src/desktop/ai/tests/scans_test.py [TOOL ...]

Each tool runs without options, with each option, with each pair of options and with each kind of target, with and without
the rules of a bug bounty program. The servers note every request and connection. It takes about 25 minutes. Exit status
is 0 when every check passes. Where the kernel has no IPv6, those targets are left out. Subfinder needs the internet, so
only its options are tried.
"""
import itertools
import os
import pathlib
import re
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent / "includes"
sys.path.insert(0, str((ROOT if ROOT.is_dir() else pathlib.Path("/")) / "usr/lib/valcon-ai"))

from valcon_ai import program, tools  # noqa: E402
from valcon_ai.engagement import Engagement  # noqa: E402
from valcon_ai.scope import ScopeError  # noqa: E402

HEADER, RATE = "X-Bug-Bounty: valcon-test", 20
SITE, OTHER, PLAIN, BUSY, SIX = "10.77.0.10", "10.77.0.11", "10.77.0.13", "10.77.0.14", "fd77::10"      # BUSY turns everyone away
PUBLIC = ("1.1.1.1", "1.0.0.1", "8.8.8.8", "8.8.4.4")
HAS_SIX = os.path.exists("/proc/net/if_inet6")
PAGE = b"""<title>Lab</title><a href="/a/">a</a><a href="/away">b</a><a href="https://elsewhere.test/">c</a><script src="/app.js"></script>"""
PAGES = {"/": PAGE, "/a/": b'<title>A</title><a href="/a/b/">b</a>', "/a/b/": b"<title>B</title>", "/admin": b"<title>Admin</title>",
         "/index.php": b"<title>Index</title>made with PHP", "/app.js": b'fetch("/api/users");',
         "/.git/config": b"[core]\n\trepositoryformatversion = 0\n\tbare = false\n",
         "/many": b"<title>Many</title>" + b"".join(b'<a href="/many/%d">x</a>' % n for n in range(120))}
WORDS = "admin index a images backup config test old new login user users data api js css img static assets upload".split()

# For each option: a value, and what the result must then show.
OPTIONS = {
    "dnsx": {"cname": ("", r"\[CNAME\] \[www\.lab\.test\]"), "mx": ("", r"\[MX\] \[www\.lab\.test\]"), "txt": ("", r"\[TXT\] \[v=spf1"),
             "ns": ("", r"\[NS\] \[ns\.lab\.test\]"), "a": ("", rf"\[A\] \[{SITE}\]"), "aaaa": ("", rf"\[AAAA\] \[{SIX}\]")},
    "naabu": {"ports": ("22,8000-8100", r"lab\.test:22\b"), "top": ("100", r"lab\.test:443\b")},
    "httpx": {"ports": ("80,8443", r"https://lab\.test:8443 \[200\]"), "ip": ("", rf"\[{SITE}\]"), "cdn": ("", r"\[200\]")},
    "testssl": {"protocols": ("", r"TLS 1\.3 +offered"), "certificate": ("", r"Common Name \(CN\) +lab\.test"), "vulnerabilities": ("", "LUCKY13")},
    "katana": {"depth": ("1", r"lab\.test/a/"), "javascript": ("", "/api/users")},
    "ffuf": {"wordlist": ("files", r"(?m)^admin$"), "extensions": (".php,.bak", r"(?m)^index\.php$"), "status": ("200", r"(?m)^admin$")},
    "nuclei": {"severity": ("medium", ""), "tags": ("git", r"\[git-config\]"), "id": ("git-config", r"\[git-config\]")}}
# What a tool gets when its options are tried, and what it shows without any.
USUAL = {"subfinder": (["lab.test"], ""), "dnsx": (["lab.test", "cdn.lab.test", "six.lab.test"], rf"lab\.test \[A\] \[{SITE}\]"),
         "naabu": (["lab.test"], r"lab\.test:443\b"), "fingerprintx": (["lab.test:22", f"{SITE}:443"], '"protocol":"ssh"(.|\n)*"protocol":"https"'),
         "httpx": (["lab.test"], r"https://lab\.test \[200\]"), "testssl": (["lab.test"], "Heartbleed"),
         "katana": (["https://lab.test"], r"lab\.test/a/b/"), "ffuf": (["https://lab.test"], r"(?m)^admin$"), "nuclei": (["https://lab.test"], "")}
KINDS = {"a name": "lab.test", "an address": SITE, "an IPv6 address": SIX, "HOST:PORT": "lab.test:443", "port 80": f"{PLAIN}:80",
         "port 8443": "lab.test:8443", "[IPv6]:PORT": f"[{SIX}]:443", "http://": f"http://{SITE}", "https://": "https://lab.test:8443/a/?x=1",
         "a network": f"{SITE}/31"}
PORTS = {"HOST:PORT", "port 80", "port 8443"}
# The targets that a tool must refuse. It runs with all others, and must then really reach them.
REFUSED = {"subfinder": set(KINDS) - {"a name"}, "dnsx": set(KINDS) - {"a name"}, "fingerprintx": set(KINDS) - PORTS,
           "testssl": {"http://", "a network"}, "katana": {"port 8443", "a network"}, "ffuf": {"port 8443", "a network"}}
NEEDS_URL = set(KINDS) - {"http://", "https://"}       # nuclei, where a program wants its header
LONG = {"nuclei": 60, "testssl": 400}                  # seconds after which a scan may be stopped, when it did nothing wrong
BAD = r"flag provided but not defined|unknown (flag|shorthand|option)|invalid (value|argument)|unrecognized option|^Usage|\[FTL\]|Fatal error"

contacts, requests, asked, failed = [], [], [], []


def check(name, ok, detail=""):
    failed.extend([] if ok else [name])
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f": {detail}"), flush=True)


class Web(socketserver.StreamRequestHandler):
    def handle(self):
        contacts.append(self.server.server_address[:2])
        try:
            self.request.settimeout(5)
            if self.server.tls:
                secure = self.server.tls.wrap_socket(self.request, server_side=True)
                self.rfile, self.wfile = secure.makefile("rb"), secure.makefile("wb", 0)
            unsized = False       # the last request had a body, but didn't say how long
            while (first := self.rfile.readline(65537)).strip():
                if unsized and not re.search(rb" HTTP/[0-9.]+\r?\n$", first):
                    return            # this is that body, not a request
                headers = [h.decode("latin1").strip() for h in iter(self.rfile.readline, b"\r\n") if h]
                requests.append((time.time(), first.decode("latin1").strip(), headers))
                values = dict(h.lower().split(": ", 1) for h in headers if ": " in h)
                if values.get("transfer-encoding") == "chunked":
                    while size := int(self.rfile.readline().split(b";")[0] or b"0", 16):
                        self.rfile.read(size + 2)
                    self.rfile.readline()
                self.rfile.read(int(values.get("content-length", 0)))
                unsized = first.startswith((b"POST ", b"PUT ", b"PATCH ")) and not {"content-length", "transfer-encoding"} & set(values)
                path = (first.split() + [b"", b""])[1].decode("latin1").split("?")[0]
                body = PAGES.get(path) or (b"<title>One</title>" + path.encode() if path.startswith("/many/") else None)
                status = "302 Found\r\nLocation: https://elsewhere.test/" if path == "/away" else "200 OK" if body else "404 Not Found"
                if self.server.server_address[0] == BUSY:
                    status, body = "429 Too Many Requests", None
                # Each page has other content, because katana leaves out one that it has seen
                body, kind = body or b"<title>Nothing here</title>" + status[:3].encode(), "application/javascript" if path.endswith(".js") else "text/html"
                self.wfile.write(f"HTTP/1.1 {status}\r\nServer: nginx/1.26.3\r\nContent-Type: {kind}\r\nContent-Length: {len(body)}\r\n\r\n".encode()
                                 + (b"" if first.startswith(b"HEAD") else body))
                if values.get("connection") == "close":
                    return
        except (OSError, ValueError):
            pass


class Ssh(socketserver.BaseRequestHandler):
    def handle(self):
        contacts.append(self.server.server_address[:2])
        try:
            self.request.sendall(b"SSH-2.0-OpenSSH_10.0p2 Debian-7\r\n")
            self.request.settimeout(3)
            while self.request.recv(1024):
                pass
        except OSError:
            pass


class PublicDns(socketserver.BaseRequestHandler):
    """One of the public DNS servers that some tools ask. It doesn't know the client's names."""
    def handle(self):
        question, sock = self.request
        end = question.index(b"\0", 12) + 5
        asked.append(re.sub(rb"[^a-z0-9_-]", b".", question[13:end - 5].lower()).decode())
        sock.sendto(question[:2] + b"\x81\x83" + question[4:6] + bytes(6) + question[12:end], self.client_address)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True
    request_queue_size = 128
    tls = None

    def handle_error(self, *a):
        pass


class ServerSix(Server):
    address_family = socket.AF_INET6


def start():
    if not os.path.exists("/.dockerenv") or len(os.listdir("/sys/class/net")) > 1:
        raise SystemExit("Run this in a container that has no network")
    d = tempfile.mkdtemp()
    if ROOT.is_dir():      # nuclei reads these from the system, where they can be older than the tree or missing
        for name, source in ((program.BLOCKED, ROOT.parent.parent / "recon/includes"), (program.LEFT_OUT, ROOT)):
            os.makedirs(os.path.dirname(name), exist_ok=True)
            shutil.copyfile(f"{source}{name}", name)

    def run(*a):
        subprocess.run(a, check=True, capture_output=True)
    run("ip", "link", "set", "lo", "up")
    for a in (SITE, OTHER, PLAIN, BUSY, "10.77.0.53", *PUBLIC):
        run("ip", "address", "add", a + "/32", "dev", "lo")
    if HAS_SIX:
        for part in ("all", "lo"):
            pathlib.Path(f"/proc/sys/net/ipv6/conf/{part}/disable_ipv6").write_text("0")
        run("ip", "-6", "address", "add", SIX + "/128", "dev", "lo", "nodad")
    pathlib.Path("/etc/resolv.conf").write_text("nameserver 10.77.0.53\n")
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=lab.test",
        "-addext", "subjectAltName=DNS:lab.test,DNS:*.lab.test", "-keyout", d + "/k", "-out", d + "/c")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(d + "/c", d + "/k")
    ports = [(a, p) for a in (SITE, OTHER, *([SIX] if HAS_SIX else [])) for p in (22, 80, 443, 8443)] + [(PLAIN, 80), (BUSY, 80)]
    servers = [(ServerSix if ":" in a else Server)((a, p), Ssh if p == 22 else Web) for a, p in ports]
    for s in servers:
        s.tls = tls if s.server_address[1] in (443, 8443) else None
    servers += [socketserver.ThreadingUDPServer((a, 53), PublicDns) for a in PUBLIC]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    subprocess.Popen(["dnsmasq", "--keep-in-foreground", "--no-resolv", "--no-hosts", "--conf-file=/dev/null", "--user=", "--local=/test/",
                      "--listen-address=10.77.0.53", "--bind-interfaces", f"--host-record=lab.test,{SITE}", f"--host-record=www.lab.test,{SITE}",
                      f"--host-record=six.lab.test,{SIX}", f"--host-record=plain.lab.test,{PLAIN}", f"--address=/many.lab.test/{SITE}",
                      "--cname=cdn.lab.test,www.lab.test", "--mx-host=lab.test,www.lab.test,10", "--txt-record=lab.test,v=spf1 -all",
                      "--dns-rr=lab.test,2,026e73036c6162047465737400"])
    for name, path in tools.WORDLISTS.items():
        check(f"The wordlist {name} is there", os.path.getsize(path) > 10000)
        tools.WORDLISTS[name] = f"{d}/{name}"      # a short one, to save time
        pathlib.Path(d, name).write_text("\n".join(WORDS) + "\n")
    os.chmod(d, 0o755)
    time.sleep(.6)
    os.makedirs("/home/tester", exist_ok=True)     # as an ordinary user, like the assistant
    os.chown("/home/tester", 1000, 1000)
    os.setgroups([])
    os.setgid(1000)
    os.setuid(1000)
    os.environ.update(HOME="/home/tester", USER="tester", LANG="C.UTF-8")


def fastest():
    """The most web requests in one second."""
    times = sorted(t for t, *_ in requests)
    return max((sum(t <= u < t + 1 for u in times[i:i + 1000]) for i, t in enumerate(times)), default=0)


def scan(e, name, targets, options=(), rules=None, shows="", pins=None, allowed=(SITE,), limit=60):
    """Build and run one scan, and check what it did. Returns its output."""
    title = f"{name} {' '.join(targets[:3])} {' '.join(options)}{' in a program' if rules else ''}{' with pins' if pins else ''}"
    number = e.next_run()
    argv, targets = tools.build(name, targets, options, e.scope, e.list_file(number), 200, rules)
    for seen in (contacts, requests, asked):
        seen.clear()
    record = e.run(number, argv, targets, LONG.get(name, limit), pins)
    output, wrong = e.output(number), []
    stopped = record["result"] == "timed out" and name in LONG
    if record["result"] != "exit 0" and not stopped:
        wrong.append(record["result"])
    if m := re.search(BAD, output, re.M):
        wrong.append(m[0])
    if not re.search(shows, output) and not stopped:
        wrong.append(f"it does not show {shows}")
    if away := {a for a, _ in contacts} - set(allowed):
        wrong.append(f"it contacted {away}")
    if asked and name not in ("nuclei", "subfinder"):   # nuclei's own DNS checks ask public servers
        wrong.append(f"it asked public DNS servers about {asked[:3]}")
    if rules:
        if bare := [r[1:] for r in requests if rules.header and HEADER not in r[2]]:
            wrong.append(f"{len(bare)} of {len(requests)} requests without the header, such as {bare[0]}")
        if name != "testssl" and fastest() > RATE * 1.15:   # a little room for a busy computer
            wrong.append(f"{fastest()} requests in a second")
    check(title, not wrong, f"{'; '.join(wrong)}\n  {' '.join(argv)[:300]}\n  {output[-600:]}")
    return output


def kinds(e, name, rules):
    """Each kind of target is either refused or really reached."""
    refused = NEEDS_URL if rules and name == "nuclei" else REFUSED.get(name, set())
    for kind, target in KINDS.items():
        if SIX in target and not HAS_SIX or (name, kind) == ("testssl", "port 80"):   # there testssl itself says that it isn't TLS
            continue
        options = ["id=git-config"] if name == "nuclei" else ["protocols"] if name == "testssl" else ["ports=22,80,443"] if name == "naabu" else []
        try:
            allowed = (SITE, OTHER, PLAIN, SIX)
            scan(e, name, [target], options, rules, allowed=allowed)
        except tools.ToolError as error:
            check(f"{name} refuses {kind}{' in a program' if rules else ''}", kind in refused, str(error))
            continue
        check("  and reaches it", kind not in refused and (contacts or name in ("dnsx", "subfinder")), f"{kind}: {contacts[:3]}")


def every_option(e, name, rules):
    known = tools.TOOLS[name].options
    check(f"The options of {name} are all tried", set(known) == set(OPTIONS.get(name, {})), str(list(known)))
    targets, shows = USUAL[name]
    scan(e, name, targets, [], rules, shows)
    values = {key: (f"{key}={value}" if value else key, pattern) for key, (value, pattern) in OPTIONS.get(name, {}).items()}
    for keys in [(k,) for k in values] + list(itertools.combinations(values, 2)):
        if name == "nuclei" and keys == ("severity",) and rules:
            continue   # the same as no option, for long
        both = [values[k] for k in keys]
        output = scan(e, name, targets, [text for text, _ in both], rules, both[0][1])
        for _, pattern in both[1:]:
            check(f"  and shows {pattern}", re.search(pattern, output) or name in LONG and not output.strip(), output[-300:])


def next_tool(e):
    """The hosts that a tool prints can go to the next one as "run N"."""
    def after(name, targets, options=()):
        found = []
        for host in tools.hosts_in(scan(e, name, targets, options, allowed=(SITE, PLAIN))):
            try:
                found.append(e.scope.check(host).text)
            except ScopeError:
                pass
        return found
    for name, targets, options, wanted in (
            ("dnsx", ["lab.test", "cdn.lab.test"], [], {"lab.test", "cdn.lab.test", SITE}),
            ("naabu", ["lab.test", "https://www.lab.test/x"], ["ports=22,8443"], {"lab.test:22", "lab.test:8443", "www.lab.test:22", "www.lab.test:8443"}),
            ("httpx", ["lab.test:22", "lab.test:8443", "http://plain.lab.test/"], [], {"https://lab.test:8443", "http://plain.lab.test"}),
            ("fingerprintx", ["lab.test:22", "lab.test:8443"], [], {"lab.test:22", "lab.test:8443", f"{SITE}:22", f"{SITE}:8443"})):
        check(f"  {name}'s hosts are read rightly", set(found := after(name, targets, options)) == wanted, str(found))
    found = after("katana", ["http://lab.test/a/"])
    check("  katana's pages keep their addresses", "http://lab.test/a/b/" in found, str(found))


def blocked(e):
    """A server that turns nuclei away is named, whatever was chosen, and one that doesn't is not."""
    for options in (["id=git-config"], ["tags=git"], ["severity=medium", "tags=git"]):
        output = scan(e, "nuclei", [f"http://{BUSY}", f"http://{SITE}"], options, shows=r"\[git-config\]", allowed=(SITE, BUSY))
        said = e.runs()[-1]["blocked"]
        check("  and names the server that blocked it", f"slowed or blocked the scan: http://{BUSY} (" in said and SITE not in said and program.BLOCKING not in output, said)


def held(e):
    """With pins, a scan only contacts those addresses. DNS answers with another one here."""
    one, two = {"lab.test": [OTHER]}, {"lab.test": [OTHER, "10.77.0.12"]}
    for pins in (one, two):
        for name, target, options in (("naabu", "lab.test", ["ports=22,443"]), ("httpx", "lab.test", []), ("katana", "lab.test", []), ("ffuf", "lab.test", []),
                                      ("fingerprintx", "lab.test:443", []), ("testssl", "lab.test", ["protocols"]), ("nuclei", "lab.test", ["id=git-config"])):
            scan(e, name, [target], options, pins=pins, allowed=(OTHER,))
            check("  and reaches the pinned one", contacts, "nothing was contacted")
    names = [f"n{n}.many.lab.test" for n in range(4200)]    # some tools read only 4096 lines of the hosts file
    scan(e, "httpx", names, ["ports=80"], pins={n: [OTHER] for n in names}, allowed=(OTHER,))


def long(e):
    """The addresses still hold when a scan runs for more than 5 minutes."""
    names = [f"n{n}.many.lab.test" for n in range(420)]
    scan(e, "httpx", names, ["ports=80"], program.Rules("", 2), pins={n: [OTHER] for n in names}, allowed=(OTHER,), limit=900)


def main():
    chosen = sys.argv[1:] or [*tools.TOOLS, "next", "blocked", "pins", "long", "speed"]
    start()
    e = Engagement.create("/home/tester/lab", "Lab", "PO-1", ["lab.test", "*.lab.test", "10.77.0.0/24", "fd77::/64"], [])
    rules = program.Rules(HEADER, RATE)
    for name in chosen:
        if name in tools.TOOLS:
            for r in (None, rules) if name != "fingerprintx" else (None, program.Rules("", RATE)):
                every_option(e, name, r)
                kinds(e, name, r)
    if "next" in chosen:
        next_tool(e)
    if "blocked" in chosen:
        blocked(e)
    if "pins" in chosen:
        held(e)
    if "long" in chosen:
        long(e)
    if "speed" in chosen:      # enough to do to go faster than the limit, if a tool can
        scan(e, "httpx", [f"n{n}.many.lab.test" for n in range(120)], [], rules)
        scan(e, "katana", ["http://lab.test/many"], [], rules)
    print(f"{len(failed)} checks failed" if failed else "Every check passed")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
