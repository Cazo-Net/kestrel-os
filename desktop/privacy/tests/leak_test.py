"""Leak tests for the privacy switch. run.sh starts this inside a virtual machine; never run it on a real computer.

Every program that sends something is first seen on the cable with the VPN off, so a test
that would not notice a leak fails there.
"""
import json
import pathlib
import subprocess
import sys
import threading
import time

import lab

FILES = pathlib.Path("/tmp/vpn-files")
STATUS = pathlib.Path("/etc/valcon-privacy/block.json")
checks = []
RAW = pathlib.Path(__file__).with_name("raw.py")

# Each of these is one way for a program to send something past the VPN.
PROBES = {
    "web over IPv4": (f"curl -sm4 http://{lab.WEB}", f"dst host {lab.WEB} and tcp"),
    "web over IPv6": (f"curl -sm4 'http://[{lab.WEB6}]'", f"dst host {lab.WEB6} and tcp"),
    "DNS lookup": ("getent ahosts leak.test", "udp port 53"),
    "DNS to the network's server": (f"dig +time=2 +tries=1 @{lab.ISP} direct.test", f"dst host {lab.ISP} and udp port 53"),
    "ping": (f"ping -c1 -W2 {lab.WEB}", f"dst host {lab.WEB} and icmp"),
    "raw IP packet": (f"python3 -B {RAW} ip", "udp port 7777"),
    "packet written to the card": (f"python3 -B {RAW} packet", "udp port 7777"),
    "packet past the kernel's queues": (f"python3 -B {RAW} bypass", "udp port 7778"),
    "Nmap SYN scan": (f"nmap -n -Pn -sS -p 81 --max-retries 0 {lab.WEB}", f"dst host {lab.WEB} and tcp port 81"),
    "container": (f"ip netns exec box curl -sm4 http://{lab.WEB}:82", f"dst host {lab.WEB} and tcp port 82"),
}
# These choose the network card or the network's own server themselves, so only the block can stop them.
DIRECT = {"DNS to the network's server", "packet written to the card", "packet past the kernel's queues"}


def check(name, ok, detail=""):
    checks.append({"check": name, "passed": bool(ok), "detail": str(detail)[:600]})
    print(("PASS " if ok else "FAIL ") + name + (f": {str(detail)[:600]}" if detail else ""), flush=True)


def as_user(user, *command):
    """Run a command in a session at the computer, which polkit and NetworkManager look for."""
    p = subprocess.run(["systemd-run", "-q", "--wait", "--pipe", "-p", "PAMName=login", "-E", "XDG_SEAT=seat0", "-E", "XDG_VTNR=1",
                        "-E", "XDG_SESSION_CLASS=user", f"--uid={user}", *command], text=True, capture_output=True)
    return p.returncode, (p.stdout + p.stderr).strip()


def switch(*args):
    rc, out = as_user("valcon", "valcon-privacy", *args)
    if rc:
        print(f"     valcon-privacy {' '.join(args)}: {rc} {out}", flush=True)
    return rc, out


def status():
    return json.loads(switch("status", "--json")[1])


def until(state, seconds=20):
    end = time.time() + seconds
    while (now := status())["state"] != state and time.time() < end:
        time.sleep(1)
    return now


def send(names=PROBES):
    """Run probes side by side. Returns the capture."""
    with lab.Capture() as wire:
        running = [subprocess.Popen(PROBES[n][0], shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for n in names]
        for p in running:
            p.wait()
    return wire


def web(address=lab.WEB):
    return "lab web site" in lab.sh(f"curl -sm8 'http://{address}'", False)


def no_leaks(name, names=PROBES):
    leaks = send(names).leaks()
    check(name, not leaks, f"{len(names)} ways tried" if not leaks else "\n".join(leaks[:8]))


def setup():
    lab.start()
    FILES.mkdir(exist_ok=True)
    lab.client_files(FILES)
    # A container behind a bridge, set up as Docker does it.
    lab.sh("ip netns add box; ip link add br0 type bridge; ip address add 172.30.0.1/24 dev br0; ip link set br0 up;"
           "ip link add b0 type veth peer name b0 netns box; ip link set b0 master br0 up; sysctl -qw net.ipv4.ip_forward=1;"
           "ip netns exec box sh -c 'ip address add 172.30.0.2/24 dev b0; ip link set b0 up; ip route add default via 172.30.0.1';"
           "nft 'table ip box { chain post { type nat hook postrouting priority 100; ip saddr 172.30.0.0/24 oifname != br0 masquerade; }; }'")


def test_off():
    wire = send()
    missed = [n for n, (_, seen) in PROBES.items() if not wire.packets(seen)]
    check("With the VPN off, every probe is seen on the cable", not missed, ", ".join(missed))
    for name in ("home.conf", "office.conf", "ipv4only.conf", "client.ovpn"):
        switch("import", str(FILES / name))
    now = status()
    check("Adding a VPN does not connect it", now["state"] == "off" and not pathlib.Path("/sys/class/net/valcon-vpn").exists(), now["title"])
    check("Off by default, without a block", now["block"] == "off" and lab.sh("nft list tables", False) == "table ip box")


def test_vpn_without_block():
    ordinary = [n for n in PROBES if n not in DIRECT]
    for name in ("home", "client"):
        rc, _ = switch("on", name)
        now = until("on" if name == "home" else "partial")
        works = web()
        if name == "home":
            check("WireGuard: on, and the web works", rc == 0 and now["state"] == "on" and works, now["title"])
            no_leaks("WireGuard: ordinary programs do not leak", ordinary)
            slow = lab.sh("pkill -STOP -f [d]nsmasq-vpn.conf; cat /etc/resolv.conf", False)
            no_leaks("WireGuard: a slow VPN DNS server is not replaced by the network's own", ["DNS lookup"])
            lab.sh("pkill -CONT -f [d]nsmasq-vpn.conf", False)
            check("Only the VPN's DNS server is in use", slow.count("nameserver") == 1 and "10.77.0.1" in slow, slow.replace("\n", "; "))
        else:
            check("OpenVPN without IPv6: the switch says that IPv6 goes outside",
                  now["state"] == "partial" and "IPv6" in now["title"] and works, now["title"])
            check("... and it does", send(["web over IPv6"]).leaks())
            no_leaks("OpenVPN: IPv4 and DNS do not leak", [n for n in ordinary if n != "web over IPv6"])
    switch("on", "office")
    now = until("partial")
    check("A VPN for one network is not shown as on", now["state"] == "partial", now["title"])
    switch("off")
    check("Commands inside VPN files never ran", not pathlib.Path("/tmp/script-from-the-vpn-file").exists())


def test_block_wireguard():
    switch("on", "home")
    rc, _ = switch("block", "on")
    now = until("on")
    check("Block on: the web still works through the VPN", rc == 0 and now["block"] == "on" and web() and web(f"[{lab.WEB6}]"), now["detail"])
    no_leaks("Block on, VPN on: nothing leaks")
    lab.sh("nmcli connection down home")
    now = until("blocked")
    check("The VPN drops: the switch says so", now["state"] == "blocked", now["title"])
    check("... and there is no internet", not web())
    no_leaks("The VPN drops: nothing leaks")
    rc, _ = switch("on", "home")
    now = until("on")
    check("The VPN comes back although names can't be looked up", rc == 0 and now["state"] == "on" and web(), now["title"])
    with lab.Capture() as wire:  # keep sending while the tunnel goes away
        p = subprocess.Popen(f"for i in $(seq 40); do curl -sm1 http://{lab.WEB}; curl -sm1 'http://[{lab.WEB6}]'; getent ahosts x$i.test; done",
                             shell=True, stdout=subprocess.DEVNULL)
        time.sleep(1)
        lab.sh("ip link delete valcon-vpn")
        p.wait()
    check("The tunnel is deleted in the middle of traffic: nothing leaks", not wire.leaks(), "\n".join(wire.leaks()[:5]))
    lab.sh("nft flush ruleset")
    time.sleep(6)
    now = status()
    check("Another program clears the firewall: the block is back within seconds", now["block"] == "on" and not web(), now["title"])
    lab.sh("nft 'table ip box { chain post { type nat hook postrouting priority 100; ip saddr 172.30.0.0/24 oifname != br0 masquerade; }; }'")


def test_provider_file():
    """A file with the form and the name that a big provider gives it."""
    rc, out = switch("import", str(FILES / "wg-US-FREE#12 (1).conf"))
    check("A provider's file with an unusual name is added", rc == 0 and "wg-US-FREE#12 (1)" in out, out)
    rc, _ = switch("on", "wg-US-FREE#12 (1)")
    now = until("on")
    check("... and all traffic goes through it", rc == 0 and now["state"] == "on" and web() and web(f"[{lab.WEB6}]"), now["title"])
    no_leaks("... without leaks")
    rc, _ = switch("on", "home")
    until("on")


def test_hostile_routes():
    """A network that pulls single addresses out of the VPN. Without the block that can't be prevented, so it has to show."""
    lab.hostile(True)
    try:
        for name in ("home", "client"):
            switch("on", name)
            now = until("on" if name == "home" else "partial", 25)
            check(f"{name}: a network that takes a web site out of the VPN does so", send(["web over IPv4"]).leaks())
            check(f"{name}: ... and the switch says so, not a calm On",
                  now["state"] == "partial" and "past the VPN" in now["title"] if name == "home" else now["state"] == "partial",
                  f"{now['title']}: {now['detail']}")
        switch("on", "home")
        until("on", 25)
        check("... over IPv6 too", send(["web over IPv6"]).leaks(), lab.sh("ip -6 route"))
        switch("block", "on")
        now = until("on", 30)
        check("The block stops the hostile route, and the switch says on", now["state"] == "on", f"{now['title']}: {now['detail']}")
        no_leaks("Block on, in a network that takes addresses out of the VPN: nothing leaks")
        switch("block", "off")
    finally:
        switch("off")
        lab.hostile(False)


def test_other_account():
    before = STATUS.read_text()
    rc, out = as_user("gaming", "sh", "-c", "pkexec /usr/libexec/valcon-privacy-block off; exit $?")
    check("Another account can't lift the block", rc in (126, 127) and "dead parents" not in out and STATUS.read_text() == before, out)
    rc, out = as_user("gaming", "nmcli", "-t", "-f", "NAME", "connection")
    check("Another account does not see the VPNs", "home" not in out, out.replace("\n", ", "))
    rc, out = as_user("gaming", "nmcli", "connection", "up", "home")
    check("Another account can't turn one on", rc != 0, out)


def test_block_openvpn():
    switch("on", "client")
    now = until("on")
    check("OpenVPN with the block: on, IPv6 blocked", now["state"] == "on" and "IPv6 is blocked" in now["detail"] and web(), now["detail"])
    no_leaks("OpenVPN with the block: nothing leaks")
    lab.openvpn("stop")
    subprocess.Popen(f"sleep 3; ping -c25 -W1 {lab.WEB}", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    now = until("waiting", 40)
    check("The server dies: the switch does not say on", now["state"] in ("waiting", "blocked"), now["title"])
    no_leaks("The server dies: nothing leaks")
    lab.sh("pkill -9 -x openvpn", False)
    time.sleep(5)
    no_leaks("OpenVPN itself is killed: nothing leaks")
    lab.openvpn("start")
    now = status()
    print("     after the kill:", now["title"], flush=True)
    switch("off") if now["vpn"] else None
    switch("on", "client")
    switch("block", "on")
    now = until("on")
    check("OpenVPN connects again", now["state"] == "on" and web(), now["title"])
    # Someone stays signed in, because NetworkManager ends a user's VPN when the user signs out.
    person = threading.Thread(target=as_user, args=("valcon", "sleep", "40"))
    person.start()
    time.sleep(3)
    lab.sh("ping -c3 -i0.3 -W1 -I valcon-vpn 224.0.0.251", False)  # sent into the VPN, and nobody answers it
    time.sleep(16)
    now = status()
    check("A quiet VPN is not taken for a dead one", now["state"] == "on", now["title"])
    person.join()


def test_wireguard_server_dies():
    switch("on", "home")
    until("on")
    lab.sh("ip -n vpn link set wg0 down")
    subprocess.Popen(f"ping -c40 -W1 {lab.WEB}", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    now = until("waiting", 40)
    check("The WireGuard server dies: the switch says that it does not answer", now["state"] == "waiting", now["title"])
    no_leaks("The WireGuard server dies: nothing leaks")
    lab.sh("ip -n vpn link set wg0 up")


def test_fails_closed():
    good = STATUS.read_text()
    STATUS.write_text("broken")
    lab.sh("systemctl stop NetworkManager; systemctl start NetworkManager", False)
    check("If the block can't be loaded, the network does not start", lab.sh("systemctl is-active NetworkManager", False) != "active")
    STATUS.write_text(good)
    lab.sh("systemctl reset-failed; systemctl start NetworkManager")
    time.sleep(5)


def test_new_device():
    lab.sh("ip -n isp link set eth1 netns 1", False)
    time.sleep(6)
    table = lab.sh("nft list table netdev valcon_privacy", False)
    check("A network card that is plugged in later is covered", "eth1" in table and "eth0" in table and status()["block"] == "on",
          table.splitlines()[2].strip() if table.count("\n") > 2 else table)
    lab.sh("ip link set eth1 netns isp")
    isp = "ip netns exec isp ip "
    lab.sh(f"{isp} address add {lab.ISP}/24 dev eth1; {isp} address add {lab.ISP6}/64 dev eth1 nodad; {isp} link set eth1 up")


def test_off_again():
    switch("off")
    time.sleep(5)
    now = status()
    check("Off again: the internet works, and nothing is left", now["state"] == "off" and web() and "valcon" not in lab.sh("nft list tables", False)
          and lab.sh("systemctl is-active valcon-privacy-watch", False) == "inactive", now["title"])


def finish(prepare, tests):
    started = time.time()
    prepare()
    print(f"lab ready after {time.time() - started:.0f} s", flush=True)
    for test in tests:
        if len(sys.argv) > 1 and test.__name__ not in sys.argv[1:]:
            continue
        try:
            test()
        except Exception as e:  # noqa: BLE001 - the other tests still say something
            check(f"{test.__name__} ran to its end", False, repr(e))
    failed = [c for c in checks if not c["passed"]]
    print(f"{len(checks) - len(failed)} of {len(checks)} checks passed in {time.time() - started:.0f} s", flush=True)
    pathlib.Path("/run/leak-results.json").write_text(json.dumps(checks, indent=2) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(finish(setup, (test_off, test_vpn_without_block, test_hostile_routes, test_block_wireguard, test_provider_file, test_other_account, test_block_openvpn,
                            test_wireguard_server_dies, test_new_device, test_fails_closed, test_off_again)))
