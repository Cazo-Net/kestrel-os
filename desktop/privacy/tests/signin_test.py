"""Networks that want a sign-in first, alone and together with the VPN and the block. run.sh starts this inside a virtual machine.

Until the sign-in, the lab's provider answers every name with its own address, every web page with a page of
its own, and nothing else. That is what hotels do.
"""
import pathlib
import subprocess
import sys
import time

import lab
from leak_test import FILES, as_user, check, finish, status, switch, until, web

DIR = lab.DIR
DEBIAN = "203.0.113.90"
CONF = DIR / "dnsmasq-isp.conf"
# The same program is the hotel's page (port 81) and Debian's server (port 90).
PAGES = f"""
import http.server, socketserver, sys, threading
class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        with open("{DIR}/pages.log", "a") as log:
            log.write(f"{{self.server.server_port}} {{self.path}} {{self.headers.get('User-Agent', '')}}\\n")
        if self.server.server_port == 81 and self.path == "/hotel":
            code, text = 200, b"<title>Hotel</title>Welcome to the hotel"
        elif self.server.server_port == 81:
            code, text = 302, b""
        else:
            code, text = 200, b"Origin: Debian\\nLabel: Debian\\n"
        self.send_response(code)
        if code == 302:
            self.send_header("Location", "http://{lab.ISP}:81/hotel")
        self.send_header("Content-Length", str(len(text)))
        self.end_headers()
        self.wfile.write(text)
    def log_message(self, *_): pass
for port in 81, 90:
    server = http.server.ThreadingHTTPServer(("0.0.0.0", port), Page)
    threading.Thread(target=server.serve_forever).start()
"""


def hotel(closed):
    """Whether the network still wants the sign-in."""
    text = CONF.read_text().replace(f"address=/#/{lab.ISP}\n", "")
    CONF.write_text(text + (f"address=/#/{lab.ISP}\n" if closed else ""))
    lab.sh(f"kill $(cat {DIR}/dnsmasq-isp.pid); sleep 0.5; ip netns exec isp dnsmasq --user=root -C {CONF}")
    lab.sh("ip netns exec isp nft delete table ip hotel", False)
    rules = ("chain nat { type nat hook prerouting priority -100; iifname eth1 tcp dport 80 dnat to 10.44.0.1:81; }; "
             "chain stop { type filter hook forward priority 0; iifname eth1 drop; }; ") if closed else \
        f"chain nat {{ type nat hook prerouting priority -100; ip daddr {DEBIAN} tcp dport 80 dnat to 10.44.0.1:90; }}; "
    lab.sh(f"ip netns exec isp nft 'table ip hotel {{ {rules} }}'")


def pages():
    try:
        return (DIR / "pages.log").read_text().splitlines()
    except OSError:
        return []


def sign_in(seconds, *command, pause=600):
    """Work on the sign-in page with a program in place of the browser. After some seconds the hotel lets the computer in."""
    shell = "import sys, time; sys.path.insert(0, '/usr/lib/valcon-privacy'); import signin; " + f"signin.PAUSE = {pause}; "
    p = subprocess.Popen(["systemd-run", "-q", "--wait", "--pipe", "-p", "PAMName=login", "-E", "XDG_SEAT=seat0", "-E", "XDG_VTNR=1", "-E", "XDG_SESSION_CLASS=user",
                          "--uid=valcon", "python3", "-B", "-c", shell + f"print('said', signin.open_page({list(command)!r}))"],
                         text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    time.sleep(seconds)
    return p


def setup():
    lab.start()
    FILES.mkdir(exist_ok=True)
    lab.client_files(FILES)
    CONF.write_text(CONF.read_text() + f"address=/deb.debian.org/{DEBIAN}\n")
    (DIR / "pages.py").write_text(PAGES)
    subprocess.Popen(["ip", "netns", "exec", "isp", "python3", str(DIR / "pages.py")], start_new_session=True)
    hotel(False)
    switch("import", str(FILES / "home.conf"))


def test_check():
    check("An ordinary network needs no sign-in", switch("signin", "--check")[1] == "yes")
    hotel(True)
    check("A hotel's network is noticed", switch("signin", "--check")[1] == "portal")
    switch("on", "home")
    check("With the VPN on, nothing is sent to find out", switch("signin", "--check")[1] == "")
    switch("off")


def test_browser():
    before = len(pages())
    rc, out = as_user("valcon", "env", "VALCON_DEBUG=1", "timeout", "100", "python3", "-B", "-c",
                      "import sys; sys.path.insert(0, '/usr/lib/valcon-privacy'); import signin; "
                      "print('said', signin.open_page(['/usr/bin/firefox-esr', '--headless', '--no-remote', '--profile', str(signin.browse.HOME / 'profile'), "
                      "'--screenshot', '/tmp/page.png', f'http://{signin.SERVER}/']))")
    seen = [line for line in pages()[before:] if line.startswith("81 /hotel") and "Firefox" in line]
    check("Firefox shows the hotel's page", seen, out[-300:] if not seen else "")
    left = lab.sh("ls /run/user/*/ | grep valcon-signin-", False)
    check("Nothing of it is left", not left, left)


def test_apart():
    p = sign_in(0, "/bin/sh", "-c", "ls -a /home/valcon; ls /etc/NetworkManager/system-connections; env; cat /etc/resolv.conf; id; ls /run/user/*/bus")
    out = p.communicate(timeout=90)[0]
    check("The page's window sees no files, and ends by itself", "said" in out and ".bashrc" not in out, out)


def test_behind_the_block():
    switch("on", "home")
    switch("block", "on")
    until("on")
    hotel(True)
    lab.sh("nmcli connection down home")
    until("blocked")
    p = sign_in(12, "/usr/bin/sleep", "60")
    now = status()
    check("The block rests while the page is open, and the switch says so", now["block"] == "paused" and "rests" in now["title"], now["title"])
    hotel(False)
    out = p.communicate(timeout=90)[0]
    now = status()
    check("Signed in: the page closes and the block is back", "said yes" in out and now["block"] == "on" and not web(), (out, now["title"]))
    hotel(True)
    switch("on", "home")
    time.sleep(3)
    p = sign_in(15, "/usr/bin/sleep", "60")
    check("The VPN rests too", status()["vpn"] is None)
    hotel(False)
    out = p.communicate(timeout=120)[0]
    now = until("on")
    check("Signed in: the VPN and the block are back", "said yes" in out and now["state"] == "on" and now["block"] == "on" and web(), (out, now["title"]))


def test_killed():
    lab.sh("nmcli connection down home")
    hotel(True)
    p = sign_in(12, "/usr/bin/sleep", "300")
    paused = status()["block"] == "paused"
    lab.sh("pkill -TERM -f '[s]ignin.open_page'")
    p.communicate(timeout=60)
    check("The sign-in is ended from outside: the block is back", paused and status()["block"] == "on")
    p = sign_in(12, "/usr/bin/sleep", "300")
    paused = status()["block"] == "paused"
    lab.sh("pkill -KILL -f '[s]ignin.open_page'", False)
    p.communicate(timeout=60)
    still = status()["block"]
    now = float(lab.sh("cut -d' ' -f1 /proc/uptime"))
    until_ = float(pathlib.Path("/run/valcon-privacy/paused").read_text())
    pathlib.Path("/run/valcon-privacy/paused").write_text(str(now - 1))   # as if the ten minutes were over
    time.sleep(6)
    check("It is killed: the block comes back by itself after ten minutes at most", paused and still == "paused" and 0 < until_ - now <= 600
          and status()["block"] == "on" and not web(), (paused, still, until_ - now))
    started = time.monotonic()
    p = sign_in(12, "/usr/bin/sleep", "300", pause=40)
    paused = status()["block"] == "paused"
    out = p.communicate(timeout=200)[0]
    check("The page is forgotten: it closes, and the block is back", paused and time.monotonic() - started < 150 and "said portal" in out
          and status()["block"] == "on" and not web(), out)
    rc, _ = as_user("gaming", "pkexec", "/usr/libexec/valcon-privacy-block", "pause")
    check("Another account can't pause the block", rc and status()["block"] == "on")
    switch("off")


NOTICE = "#!/bin/sh\necho \"$@\" >> /tmp/notices\nsleep 40\n"


def test_notice():
    """What the user's service does. A script stands in for the message on the desktop."""
    lab.sh("mkdir -p /usr/local/bin; rm -f /tmp/notices")
    pathlib.Path("/usr/local/bin/notify-send").write_text(NOTICE)
    lab.sh("chmod 755 /usr/local/bin/notify-send; rm -f /run/user/*/valcon-signin; loginctl enable-linger valcon")
    user = "systemctl --user -M valcon@ "
    said = pathlib.Path("/tmp/notices")

    def notices(seconds):
        end = time.time() + seconds
        while time.time() < end and not said.exists():
            time.sleep(1)
        found = said.read_text() if said.exists() else ""
        said.unlink(missing_ok=True)
        return found
    hotel(False)
    lab.sh(user + "start valcon-signin.path; " + user + "start valcon-signin.service")
    check("No message in an ordinary network", not notices(15))
    lab.sh("nmcli device disconnect eth0")
    time.sleep(4)
    hotel(True)
    lab.sh("nmcli --wait 30 device connect eth0")
    found = notices(40)
    check("A message after joining a hotel's network", "wants you to sign in" in found and "cable" in found.lower() or "Wired" in found, found)
    lab.sh("nmcli device disconnect eth0")
    time.sleep(8)
    check("It goes away with the network", not lab.sh("pgrep -f [n]otify-send", False))
    lab.sh("mkdir -p /home/valcon/.config/valcon-privacy; touch /home/valcon/.config/valcon-privacy/no-signin-check; chown -R valcon: /home/valcon/.config; "
           "nmcli --wait 30 device connect eth0")
    check("Turned off: no message", not notices(15))
    hotel(False)


if __name__ == "__main__":
    sys.exit(finish(setup, (test_check, test_browser, test_apart, test_behind_the_block, test_killed, test_notice)))
