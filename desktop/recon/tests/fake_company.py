#!/usr/bin/env python3
"""A made-up company, "Northwind", on addresses that exist only inside a sealed container.

company_test.py starts it. It changes the network settings, the DNS server and the subfinder
command of the machine it runs on, so it refuses to run outside a container.
"""
import http.server, os, pathlib, socketserver, ssl, subprocess, tempfile, threading, time

SERVERS = []
NAMES = {"northwind.test": "10.77.0.10", "www.northwind.test": "10.77.0.10", "api.northwind.test": "10.77.0.11",
         "dev.northwind.test": "10.77.0.12", "mail.northwind.test": "10.77.0.13", "shop.northwind.test": "10.77.0.14",
         "status.northwind.test": "10.77.0.15", "intranet.northwind.test": "192.168.50.9",
         "gateway.northwind.test": "10.77.0.9", "hr.northwind.test": "10.77.0.8",
         "payroll.northwind.test": "10.77.0.66"}   # payroll is the address that the client excluded
GIT = b"[core]\n\trepositoryformatversion = 0\n\tbare = false\n"
ENV = b"APP_ENV=production\nDB_HOST=db\nDB_USERNAME=shop\nDB_PASSWORD=lab-only-not-real\nAPP_KEY=base64:bGFiLW9ubHk=\n"
FOUND = [n.split(".")[0] for n in NAMES if n.count(".") == 2] + ["cdn", "old-shop"]
# subfinder asks public web services, which a sealed container cannot reach. This prints names in its format.
SUBFINDER = f"""#!/usr/bin/python3
import json, time
for host in [n + ".northwind.test" for n in {FOUND!r}] + ["northwind.partner.test"]:
    print(json.dumps({{"host": host, "input": "northwind.test", "sources": ["stand-in"]}}), flush=True)
    time.sleep(.1)
"""
PAGES = {   # address: (title, Server header, extra paths)
    "10.77.0.10": ("Northwind", "nginx/1.26.3", {}),
    "10.77.0.11": ("Northwind API", "nginx/1.26.3", {"/swagger.json": ("application/json", b'{"swagger":"2.0","info":{"title":"API"},"paths":{}}')}),
    "10.77.0.12": ("Developer preview", "Apache/2.4.49 (Unix)", {"/.git/config": ("text/plain", GIT)}),
    "10.77.0.14": ("Northwind shop", "Apache/2.4.66", {"/.env": ("text/plain", ENV)}),
    "10.77.0.15": ("Status", "Caddy", {}),
    "10.77.0.9": ("", "nginx", {"/ui/login": ("text/html", b"<title>Kong Manager OSS</title>")}), "10.77.0.8": ("", "nginx", {}),
    "10.77.0.66": ("Payroll", "nginx", {}), "192.168.50.9": ("Intranet", "nginx", {})}
LEADS = {"10.77.0.9": {"/": "/ui", "/ui": "https://gateway.northwind.test/ui/login"},     # where these pages lead, the second one to the excluded address
         "10.77.0.8": {"/": "http://payroll.northwind.test/login"}}
PORTS = {"10.77.0.12": [(8080, 0)], "10.77.0.15": [(80, 0)]}
seen = open("/tmp/contacted.txt", "a", buffering=1)   # which addresses anything connected to
requests = open("/tmp/requests.txt", "a", buffering=1)   # the bug bounty header of each web request, and its path


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def version_string(self):
        return PAGES[self.server.server_address[0]][1]

    def do_GET(self):
        title, _, extra = PAGES[self.server.server_address[0]]
        print(self.headers.get("X-Bug-Bounty", "-"), self.path, file=requests)
        if to := LEADS.get(self.server.server_address[0], {}).get(self.path):
            self.send_response(302)
            self.send_header("Location", to)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        kind, body = extra.get(self.path.split("?")[0], ("text/html", None))
        found = body is not None or self.path.split("?")[0] == "/"
        body = body or (f"<title>{title}</title><h1>{title}</h1>" if found else "<h1>Not found</h1>").encode()
        self.send_response(200 if found else 404)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_HEAD = do_POST = do_GET


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128

    def get_request(self):
        got = super().get_request()
        print(self.server_address[0], file=seen)
        return got

    def handle_error(self, *a):
        pass


class Banner(socketserver.BaseRequestHandler):
    def handle(self):
        print(self.server.server_address[0], file=seen)
        try:
            self.request.sendall({22: b"SSH-2.0-OpenSSH_10.0p2 Debian-7\r\n", 25: b"220 mail.northwind.test ESMTP Postfix\r\n"}[self.server.server_address[1]])
            self.request.settimeout(5)
            while self.request.recv(1024):
                self.request.sendall(b"250 mail.northwind.test\r\n" if self.server.server_address[1] == 25 else b"")
        except OSError:
            pass


def start():
    if not os.path.exists("/.dockerenv") or len(os.listdir("/sys/class/net")) > 1:
        raise SystemExit("Run this in a container that has no network")
    pathlib.Path("/usr/bin/subfinder").write_text(SUBFINDER)
    os.chmod("/usr/bin/subfinder", 0o755)
    d = tempfile.mkdtemp()
    run = lambda *a: subprocess.run(a, check=True, capture_output=True)
    run("ip", "link", "set", "lo", "up")
    for a in sorted(set(NAMES.values())):
        run("ip", "address", "add", a + "/32", "dev", "lo")
    pathlib.Path("/etc/resolv.conf").write_text("nameserver 10.77.0.10\n")
    run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=northwind.test",
        "-addext", "subjectAltName=DNS:northwind.test,DNS:*.northwind.test", "-keyout", d + "/k", "-out", d + "/c")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(d + "/c", d + "/k")
    for a in PAGES:
        for port, secure in PORTS.get(a, [(80, 0), (443, 1)]):
            s = Server((a, port), Site)
            if secure:
                s.socket = tls.wrap_socket(s.socket, server_side=True, do_handshake_on_connect=False)
            threading.Thread(target=s.serve_forever, daemon=True).start()
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    for a, port in (("10.77.0.13", 25), ("10.77.0.13", 22), ("10.77.0.12", 22)):
        threading.Thread(target=socketserver.ThreadingTCPServer((a, port), Banner).serve_forever, daemon=True).start()
    answer(NAMES)


def answer(names):
    """Start the company's DNS server, or start it again with other addresses."""
    for old in SERVERS:
        old.terminate()
        old.wait()
    SERVERS[:] = [subprocess.Popen(["dnsmasq", "--keep-in-foreground", "--no-resolv", "--no-hosts", "--conf-file=/dev/null", "--user=",
                      "--listen-address=10.77.0.10", "--bind-interfaces", "--local=/test/",
                      *[f"--host-record={n},{a}" for n, a in names.items()], "--cname=cdn.northwind.test,www.northwind.test"])]
    time.sleep(.5)
