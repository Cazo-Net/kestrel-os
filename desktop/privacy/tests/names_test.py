"""Private name lookups, alone and together with the VPN and the block. run.sh starts this inside a virtual machine.

The lab's provider also has a stand-in for Quad9, with a certificate that this machine trusts.
"""
import pathlib
import sys
import time

import lab
from leak_test import FILES, as_user, check, finish, status, switch, until, web

PLAIN, ENCRYPTED = "port 53", "tcp port 853 and dst host (9.9.9.9 or 149.112.112.112)"
DIR = lab.DIR
SERVER = f"""server:
  interface: 9.9.9.9@853
  interface: 149.112.112.112@853
  interface: 1.1.1.1@853
  interface: 1.0.0.1@853
  tls-service-key: "{DIR}/quad9.key"
  tls-service-pem: "{DIR}/quad9.crt"
  access-control: 0.0.0.0/0 allow
  username: ""
  chroot: ""
  pidfile: "{DIR}/quad9.pid"
  use-syslog: no
  logfile: "{DIR}/quad9.log"
  log-queries: yes
  local-zone: "example." redirect
  local-data: "example. A {lab.WEB}"
  local-zone: "debian.org." static
  local-data: "debian.org. NS ns.debian.org."
remote-control:
  control-enable: no
"""


def service(action):
    if action == "stop":
        lab.sh(f"kill $(cat {DIR}/quad9.pid)")
    else:
        lab.sh(f"ip netns exec isp unbound -c {DIR}/quad9.conf")
    time.sleep(1)


def setup():
    lab.start()
    FILES.mkdir(exist_ok=True)
    lab.client_files(FILES)
    text = (FILES / "home.conf").read_text().replace("vpn.test", lab.VPN)   # Unbound never sends out names that end in .test
    (FILES / "home.conf").write_text(text)
    (FILES / "nodns.conf").write_text("".join(line for line in text.splitlines(True) if not line.startswith("DNS")))
    (FILES / "nodns.conf").chmod(0o644)
    for address in ("9.9.9.9", "149.112.112.112", "1.1.1.1", "1.0.0.1"):
        lab.sh(f"ip -n isp address add {address}/32 dev lo")
    lab.sh(f"cd {DIR} && echo subjectAltName=DNS:dns.quad9.net > ext && "
           "openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN=dns.quad9.net -keyout quad9.key -out quad9.csr && "
           "openssl x509 -req -in quad9.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 30 -extfile ext -out quad9.crt && "
           "cp ca.crt /usr/local/share/ca-certificates/lab.crt && update-ca-certificates")
    (DIR / "quad9.conf").write_text(SERVER)
    service("start")
    # The network's own server knows the same names.
    lab.sh(f"echo address=/example/{lab.WEB} >> {DIR}/dnsmasq-isp.conf; kill $(cat {DIR}/dnsmasq-isp.pid); sleep 0.5; "
           f"ip netns exec isp dnsmasq --user=root -C {DIR}/dnsmasq-isp.conf")
    for name in ("home", "nodns"):
        switch("import", str(FILES / f"{name}.conf"))


number = 0


def lookup(name=None):
    """Whether a new name, which nothing remembers, leads to the web site."""
    global number
    number += 1
    return lab.WEB in lab.sh(f"timeout 12 getent ahosts {name or f'n{number}.example'}", False)


def asked():
    return [line.split()[1] for line in pathlib.Path("/etc/resolv.conf").read_text().splitlines() if line.startswith("nameserver")]


def listening():
    return lab.sh("ss -Hlntu 'sport = :53' | awk '{print $5}' | sort -u").split()


def test_off_by_default():
    check("Off by default: nothing listens, and the network's server is asked",
          not listening() and set(asked()) <= {lab.ISP, lab.ISP6} and switch("names")[1] == "off", asked())
    with lab.Capture() as wire:
        found = lookup()
    check("The test sees an ordinary lookup on the cable", found and wire.packets(PLAIN))


def test_on():
    rc, _ = switch("names", "quad9")
    check("On", rc == 0 and switch("names")[1] == "quad9" and status()["names"] == "quad9" and asked() == ["127.0.0.54"], asked())
    with lab.Capture() as wire:
        found = lookup() and web("www.example")
        inside = lab.sh("getent ahosts printer.lan; getent ahosts dc01.corp", False)
    check("Names are found", found)
    check("Lookups are encrypted, and none is readable", wire.packets(ENCRYPTED) and not wire.packets(PLAIN), wire.packets(PLAIN)[:3])
    check("Names from inside a network are not sent out", not inside and "lan." not in (DIR / "quad9.log").read_text())
    check("Only this computer is answered", listening() == ["127.0.0.54:53"], listening())
    check("The loopback device keeps its addresses", lab.sh("ip -br address show lo").count("127.0.0.1/8") == 1 and "::1/128" in lab.sh("ip -br address show lo"),
          lab.sh("ip -br address show lo"))
    rc, out = as_user("gaming", "valcon-privacy", "names", "off")
    check("Another account can't turn it off", rc and asked() == ["127.0.0.54"], out)


def test_networks_change():
    with lab.Capture() as wire:
        lab.sh("nmcli device disconnect eth0; nmcli --wait 30 device connect eth0")
        found = [lookup() for _ in range(3)]
    check("Joining a network: no readable lookup, not even at first", any(found) and not wire.packets(PLAIN), wire.packets(PLAIN)[:3])
    with lab.Capture() as wire:
        lab.sh("systemctl restart valcon-names NetworkManager; nm-online -q -t 30")
        time.sleep(3)
        found = lookup()
    check("The services start again: it stays on", found and asked() == ["127.0.0.54"] and not wire.packets(PLAIN), wire.packets(PLAIN)[:3])
    lab.sh("pkill -9 -f [v]alcon-names.conf")
    time.sleep(3)
    check("Unbound crashes: it comes back", lookup())


def test_service_away():
    service("stop")
    with lab.Capture() as wire:
        found = lookup()
    check("The service is away: no name is found, and none is readable", not found and not wire.packets(PLAIN), wire.packets(PLAIN)[:3])
    service("start")
    end = time.time() + 30
    while not (found := lookup()) and time.time() < end:
        time.sleep(1)
    check("The service is back: names are found again", found)
    rc, out = switch("names", "cloudflare")
    check("A server with the wrong certificate is refused, and the choice stays", rc == 1 and "nothing was changed" in out
          and switch("names")[1] == "quad9" and lookup(), out)


def test_with_vpn():
    rc, _ = switch("on", "home")
    now = until("on")
    with lab.Capture() as wire:
        found = lookup("www.test")
    check("VPN on: it uses its own server", rc == 0 and found and asked() == ["10.77.0.1"] and now["routes"]["DNS"] == "vpn", (asked(), now["title"]))
    check("... and nothing goes outside", not wire.leaks(), wire.leaks()[:3])
    rc, _ = switch("on", "nodns")
    now = until("on")
    with lab.Capture() as wire:
        found = lookup()
    check("A VPN without a server of its own: private lookups go through it", found and now["state"] == "on" and asked() == ["127.0.0.54"]
          and not wire.leaks(), (asked(), now["title"], wire.leaks()[:3]))
    switch("off")
    with lab.Capture() as wire:
        found = lookup()
    check("VPN off: private lookups again", found and asked() == ["127.0.0.54"] and not wire.packets(PLAIN), asked())


def test_with_block():
    switch("on", "home")
    switch("block", "on")
    until("on")
    check("VPN and block on: names are found", lookup("www.test"))
    lab.sh("nmcli connection down home")
    until("blocked")
    with lab.Capture() as wire:
        found = lookup()
    check("The VPN drops behind the block: nothing leaks", not found and not wire.leaks(), wire.leaks()[:3])
    rc, _ = switch("on", "home")
    check("... and the VPN comes back", rc == 0 and until("on")["state"] == "on")
    switch("off")


def test_off_again():
    rc, _ = switch("names", "off")
    check("Off again: as before", rc == 0 and not listening() and lookup() and set(asked()) <= {lab.ISP, lab.ISP6} and switch("names")[1] == "off"
          and lab.sh("systemctl is-enabled valcon-names", False) == "disabled" and "::1/128" in lab.sh("ip -br address show lo"),
          (asked(), lab.sh("ip -br address show lo")))
    service("stop")
    rc, out = switch("names", "quad9")
    check("Where the service can't be reached, it stays off", rc == 1 and lookup() and switch("names")[1] == "off" and not listening(), out)
    service("start")


if __name__ == "__main__":
    sys.exit(finish(setup, (test_off_by_default, test_on, test_networks_change, test_service_away, test_with_vpn, test_with_block, test_off_again)))
