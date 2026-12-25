#!/usr/bin/env python3
"""Check that every tool in tools.list works, against targets on this machine only.

Starts a small web server with known weaknesses, a TLS server and a DNS server on
127.0.0.1, runs each tool against them and checks what it finds. In Valcon OS, run it
with "valcon-tools test". It needs no network.

Exit status is 0 when every tool passes. With --results DIR it saves each tool's output.
"""
import argparse, html, http.server, json, os, pathlib, re, shutil, sqlite3, ssl, subprocess
import sys, tempfile, threading, time, urllib.parse

WEB, TLS, DNS = 8000, 8443, 5353
URL = f"http://127.0.0.1:{WEB}"
GIT_CONFIG = "[core]\n\trepositoryformatversion = 0\n\tbare = false\n"

db = sqlite3.connect(":memory:", check_same_thread=False)
db.executescript("CREATE TABLE item(id INTEGER, name TEXT); INSERT INTO item VALUES (1,'first'),(2,'second');")
lock = threading.Lock()


class Site(http.server.BaseHTTPRequestHandler):
    """A deliberately weak web site."""
    server_version, sys_version = "Apache/2.4.49", "(Unix)"

    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        status, kind, body = 200, "text/html", ""
        if url.path == "/":
            body = '<title>Valcon test site</title><h1>Test</h1><a href="/item?id=1">Item</a> <a href="/deep/page">Page</a>'
        elif url.path == "/deep/page":
            body = '<a href="/deep/hidden-by-link">More</a>'
        elif url.path in ("/admin", "/deep/hidden-by-link", "/login"):
            body = f"<h1>{url.path[1:]}</h1>"
        elif url.path == "/.git/config":
            kind, body = "text/plain", GIT_CONFIG
        elif url.path == "/item":
            try:
                with lock:   # the injection flaw that sqlmap has to find
                    rows = db.execute("SELECT name FROM item WHERE id = " + query.get("id", "0")).fetchall()
                body = "".join(f"<p>{html.escape(str(r[0]))}</p>" for r in rows) or "<p>No such item</p>"
            except sqlite3.Error as e:
                status, body = 500, f"sqlite3.OperationalError: {html.escape(str(e))}"
        elif url.path == "/echo":
            body = f"<div>{query.get('q', '')}</div>"   # reflects its input raw: the flaw dalfox finds
        else:
            status, body = 404, "<h1>Not found</h1>"
        data = f"<html><body>{body}</body></html>".encode() if kind == "text/html" else body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_HEAD = do_GET


def serve(directory):
    class Server(http.server.ThreadingHTTPServer):
        def handle_error(self, *args):
            pass   # scanners drop connections all the time
    cert = f"{directory}/cert.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj",
                    "/CN=test.valcon.internal", "-keyout", cert + ".key", "-out", cert], check=True, capture_output=True)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, cert + ".key")
    for port in (WEB, TLS):
        server = Server(("127.0.0.1", port), Site)
        if port == TLS:
            server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        threading.Thread(target=server.serve_forever, daemon=True).start()
    return subprocess.Popen([shutil.which("dnsmasq") or "/usr/sbin/dnsmasq", "--keep-in-foreground", "--no-resolv",
                             "--no-hosts", "--conf-file=/dev/null", f"--port={DNS}", "--listen-address=127.0.0.1",
                             "--bind-interfaces", "--address=/www.valcon.internal/127.0.0.1",
                             "--txt-record=www.valcon.internal,only-known-here", "--user="],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def tests(d):
    """Command, and the pattern that its output has to contain."""
    words = f"{d}/words"
    pathlib.Path(words).write_text("nothing\nadmin\nlogin\nabsent\n")
    pathlib.Path(f"{d}/names").write_text("www\nmissing\n")
    # Packaged checks, so the test covers the packaged templates as well.
    git_template = "/usr/share/nuclei-templates/http/exposures/configs/git-config.yaml"
    txt_template = "/usr/share/nuclei-templates/dns/txt-fingerprint.yaml"
    # The scanners have to ask this computer's DNS server, not public ones. So they run here with
    # the test's own server in resolv.conf, which is the only one that knows this name.
    pathlib.Path(f"{d}/resolv.conf").write_text(f"nameserver 127.0.0.1:{DNS}\n")
    own = f"bwrap --dev-bind / / --ro-bind {d}/resolv.conf {os.path.realpath('/etc/resolv.conf')} --"
    pathlib.Path(f"{d}/short.conf").write_text("search valcon.internal\nnameserver 127.0.0.1\n")
    dnsmasq = shutil.which("dnsmasq") or "/usr/sbin/dnsmasq"
    site = "www.valcon.internal"
    msf = f"use auxiliary/scanner/http/http_version; set RHOSTS 127.0.0.1; set RPORT {WEB}; run; exit"
    return {
        # These two only query public sources, so without a network they can only be started.
        # sealed_test.sh gives them a made-up internet and checks what they find.
        "amass": ("amass -version 2>&1; amass subs -h 2>&1", r"(?s)v5\.\d+\.\d+.*-names"),
        "subfinder": ("subfinder -version -duc 2>&1; subfinder -ls -duc 2>&1", r"(?s)v2\.\d+\.\d+.*crtsh"),
        "dnsx": (f"echo www.valcon.internal | {own} dnsx -duc -silent -a -resp", r"www\.valcon\.internal.*127\.0\.0\.1"),
        "naabu": (f"{own} naabu -duc -silent -host {site} -p {WEB},{TLS},9999 -s c | sort", rf"^{re.escape(site)}:{WEB}\n{re.escape(site)}:{TLS}\n$"),
        "fingerprintx": (f"fingerprintx -t 127.0.0.1:{WEB} --json", r'"protocol":\s*"http"'),
        "httpx": (f"echo http://{site}:{WEB} | {own} httpx -duc -silent -title -status-code -web-server -no-color; "
                  f"httpx -duc -silent -u {URL} -screenshot -screenshot-timeout 300s -srd {d}/httpx >&2; find {d}/httpx",
                  r"(?s)200.*Valcon test site.*Apache/2\.4\.49.*\.png"),
        # It opens pages that nobody trusts, so Chromium's own sandbox has to be on. Root can't have it.
        "gowitness": (f"cd {d} && printf '#!/bin/sh\\necho \"$@\" >> {d}/started\\nexec /usr/bin/chromium \"$@\"\\n' > browser && chmod +x browser; "
                      f"for i in 1 2 3; do ls {d}/shots/* 2>/dev/null && break; "   # the browser's first start can time out
                      f"gowitness scan single -u {URL} --timeout 300 --screenshot-path {d}/shots --chrome-path {d}/browser 2>&1; done; "
                      f"head -c 4 {d}/shots/* | od -An -tx1; [ $(id -u) = 0 ] || ! grep -oe --no-sandbox {d}/started || echo UNSAFE",
                      r"(?s)(ff d8 ff|89 50 4e 47)(?!.*UNSAFE)"),
        "testssl": (f"testssl --quiet --color 0 --protocols --server-defaults --ip 127.0.0.1 https://localhost:{TLS}", r"(?s)TLS 1\.3.*test\.valcon\.internal"),
        "katana": (f"{own} katana -duc -silent -u http://{site}:{WEB} -d 3", r"/deep/hidden-by-link"),
        "ffuf": (f"ffuf -s -u {URL}/FUZZ -w {words}", r"(?m)^admin\nlogin$|^login\nadmin$"),
        "gobuster": (f"gobuster dir -q --no-color -u {URL} -w {words} 2>&1; "
                     f"gobuster dns -q --no-color --domain valcon.internal --resolver 127.0.0.1:{DNS} -w {d}/names 2>&1", r"(?s)admin.*www\.valcon\.internal"),
        "dirsearch": (f"cd {d} && dirsearch -u {URL} -w {words} --no-color -q -o {d}/dirsearch.txt 2>&1; cat {d}/dirsearch.txt", r"/admin"),
        # Its web checks don't accept a DNS server with a port, so a DNS check asks for the name.
        # The last run gives a short name without http://, so nuclei first looks for a website, with
        # another client. That needs port 53, so it runs in a network of its own.
        "nuclei": (f"nuclei -no-color -silent -no-interactsh -u {URL} -t {git_template}; "
                   f"{own} nuclei -no-color -silent -no-interactsh -u {site} -t {txt_template}; "
                   f"bwrap --unshare-net --unshare-pid --unshare-user --cap-add CAP_NET_BIND_SERVICE --dev-bind / / "
                   f"--proc /proc --ro-bind {d}/short.conf {os.path.realpath('/etc/resolv.conf')} -- sh -c '"
                   f"{dnsmasq} --keep-in-foreground --no-resolv --no-hosts --conf-file=/dev/null --address=/{site}/127.0.0.1 --local=/valcon.internal/ --user= --group= --pid-file= & a=$!; "
                   f"python3 -m http.server {WEB} -d {d} >/dev/null 2>&1 & b=$!; sleep 1; "
                   f"nuclei -no-color -no-interactsh -u www:{WEB} -t {git_template} 2>&1; kill $a $b'",
                   r"(?s)\[git-config\].*\.git/config.*only-known-here.*Found 1 URL from httpx"),
        "zaproxy": (f"zaproxy -cmd -silent -dir {d}/zap -quickurl {URL}/item?id=1 -quickout {d}/zap.json 2>&1; cat {d}/zap.json", r"SQL Injection"),
        "sqlmap": (f"sqlmap --batch --disable-coloring --output-dir={d}/sqlmap -u '{URL}/item?id=1' --dbms=sqlite --dump -T item 2>&1", r"(?s)is vulnerable|injectable.*second"),
        # From a folder with a planted "lib", whose code must not run (see build-packages.sh).
        "msfconsole": (f"mkdir -p {d}/planted/lib/digest && cd {d}/planted && echo 'puts :PLANTED_CODE; exit!' > lib/digest/sha2.rb && "
                       f"msfconsole -q -n -x '{msf}' 2>&1", r"127\.0\.0\.1:8000 Apache/2\.4\.49"),
        # sealed_test.sh loads a made-up company into it.
        "bloodhound": ("test -s /usr/lib/bloodhound/config.json && /usr/lib/bloodhound/bhapi -version 2>&1", r"9\.\d+\.\d+"),
        "nmap": (f"nmap -sT -n -p {WEB},{TLS},9999 127.0.0.1", rf"{WEB}/tcp\s+open"),
        # Capture needs an interface and privilege, so the test only checks that tshark runs.
        "wireshark": ("tshark -v 2>&1", r"TShark"),
        # Crack a processor hash (md5crypt) that core John supports, from the small wordlist.
        "john": (f"h=$(openssl passwd -1 -salt vlcsalt admin); printf 'owner:%s\\n' \"$h\" > {d}/jh; "
                 f"john --wordlist={words} {d}/jh >/dev/null 2>&1; john --show {d}/jh 2>&1", r"owner:admin"),
        # Hashcat needs a backend to crack (a one-click install, or a graphics card); without
        # one the test only checks that the binary runs.
        "hashcat": ("hashcat --version 2>&1", r"v?6\."),
        # gau only queries public archives, so without a network it can only be started.
        "gau": ("gau --version 2>&1; gau --help 2>&1", r"(?i)wayback|providers|v2\.\d"),
        # A made-up key, put together here so that no scanner reports this file.
        "gitleaks": (f"rm -rf {d}/gl && git -c init.defaultBranch=main init -q {d}/gl && cd {d}/gl && "
                     f"printf 'aws_key = \"%s%s\"\\n' AKIA Q3EGRT5XWZ7HJKLM > creds.txt && git add creds.txt && "
                     f"git -c user.email=t@t -c user.name=t commit -q -m x && rm creds.txt && "
                     f"gitleaks git --no-banner --no-color -v 2>&1", r"(?s)aws-access-token.*leaks found: 1"),
        # whatweb is Ruby, so start it from a folder with a planted "lib" whose code must not run.
        "whatweb": (f"mkdir -p {d}/wplanted/lib/digest && cd {d}/wplanted && printf 'STDERR.puts :PLANTED_CODE; exit!\\n' > lib/digest/sha2.rb && "
                    f"whatweb --color=never {URL} 2>&1", r"(?i)apache"),
        # The test site has no web firewall, so wafw00f should report none.
        "wafw00f": (f"wafw00f {URL} 2>&1", r"(?i)no waf|generic|does not seem"),
        # /echo reflects its "q" input, which arjun spots among the decoy names.
        "arjun": (f"printf 'q\\nfoo\\nbar\\nbaz\\n' > {d}/pnames && arjun -m GET -u {URL}/echo -w {d}/pnames -t 3 2>&1", r"(?i)found: q|detected: q"),
        "dalfox": (f"dalfox url {URL}/echo?q=1 --no-color --no-spinner 2>&1", r"(?i)\[POC\]|triggered|\[V\]"),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--results", type=pathlib.Path, help="save the output of each tool here")
    p.add_argument("tool", nargs="*", help="test only these")
    a = p.parse_args()
    here = pathlib.Path(__file__).resolve().parent
    listed = [l.split("|")[1] for l in (here / "tools.list").read_text().splitlines()
              if re.match("[A-Z]", l) and not l.startswith("Data|")]
    failed, results = [], {}
    with tempfile.TemporaryDirectory() as d:
        dns = serve(d)
        time.sleep(1)
        commands = tests(d)
        assert set(commands) == set(listed), f"tests and tools.list differ: {set(commands) ^ set(listed)}"
        examples = {l.split("|")[0] for l in (here / "examples.list").read_text().splitlines() if l and l[0] != "#"}
        assert examples == set(listed), f"examples.list and tools.list differ: {examples ^ set(listed)}"
        env = {**os.environ, "HOME": d, "TERM": "dumb"}
        for name in a.tool or listed:
            command, pattern = commands[name]
            started = time.time()
            try:
                out = subprocess.run(command, shell=True, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                                     timeout=900).stdout.decode(errors="replace")
            except subprocess.TimeoutExpired as e:
                out = (e.stdout or b"").decode(errors="replace") + "\n(timed out)"
            ok = re.search(pattern, out) is not None and "(timed out)" not in out
            results[name] = {"passed": ok, "seconds": round(time.time() - started, 1)}
            print(f"{'PASS' if ok else 'FAIL'} {name} ({results[name]['seconds']} s)", flush=True)
            if not ok:
                failed.append(name)
                print("    " + "\n    ".join(out.strip().splitlines()[-15:]), flush=True)
            if a.results:
                a.results.mkdir(parents=True, exist_ok=True)
                (a.results / f"{name}.txt").write_text(f"$ {command}\n{out}".replace(d, "/tmp/test"))
        dns.terminate()
    if a.results:
        (a.results / "results.json").write_text(json.dumps(results, indent=2) + "\n")
    print(f"{len(results) - len(failed)} of {len(results)} tools passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
