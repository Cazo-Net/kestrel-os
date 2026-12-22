#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and use Valcon Privacy as a person would.

The VPN server is a network namespace in the virtual machine. Leaks are tested in
privacy/tests/, which records the cable. The browser is opened without a Tor network, to see
its windows and start page.
"""
import argparse
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import desktop_test as desktop

SERVER = r"""
set -e
cd /tmp; umask 077
wg genkey > s.key; wg genkey > c.key
ip netns add vpn; ip link add v0 type veth peer name v0 netns vpn
ip address add 198.51.100.1/24 dev v0; ip link set v0 up
n="ip netns exec vpn"
$n ip link set lo up; $n ip address add 198.51.100.10/24 dev v0; $n ip link set v0 up
$n ip link add wg0 type wireguard; $n ip address add 10.77.0.1/24 dev wg0; $n ip address add fd77::1/64 dev wg0
$n wg set wg0 private-key s.key listen-port 51820 peer $(wg pubkey < c.key) allowed-ips 10.77.0.2/32,fd77::2/128
$n ip link set wg0 up
cat > /home/valcon/Home.conf <<END
[Interface]
PrivateKey = $(cat c.key)
Address = 10.77.0.2/24, fd77::2/64
DNS = 10.77.0.1
[Peer]
PublicKey = $(wg pubkey < s.key)
AllowedIPs = 0.0.0.0/0, ::/0
Endpoint = 198.51.100.10:51820
END
chown valcon /home/valcon/Home.conf
"""
BROWSER = """
import os, pathlib, socket, subprocess, sys
sys.path.insert(0, "/usr/lib/valcon-privacy")
import browse
f = pathlib.Path("/tmp/no-tor"); (f / "profile").mkdir(parents=True); browse.SAVED.mkdir(parents=True, exist_ok=True)
browse.write_preferences(f / "profile")
s = socket.socket(socket.AF_UNIX); s.bind(str(f / "socks"))
sys.exit(subprocess.run(browse.sandbox(f, [])).returncode)
"""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=desktop.TOP / f"output-desktop/valcon-desktop-{desktop.VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=desktop.HERE / "results-privacy")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    slow = 1 if desktop.KVM else 6
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    def wait_for(command, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if vm.run(command)[0] == 0:
                return True
            time.sleep(3)
        return False

    def as_desktop(command):
        """Run as a part of the desktop session. The serial console is not "at the computer" for polkit."""
        return vm.run(f"systemd-run --user --quiet --pipe --wait --collect {command}")

    def state():
        rc, out = vm.run("valcon-privacy status --json")
        return json.loads(out.splitlines()[-1]) if rc == 0 else {"state": out, "title": out, "block": ""}

    vm = desktop.VM(a.iso, a.results, None)
    try:
        for _ in range(5 if desktop.KVM else 16):
            time.sleep(1)
            vm.key("up")
        for k in ("home", "down", "down", "ret"):
            vm.key(k)
            time.sleep(0.5)
        vm.expect(r"valcon login:", 200 * slow)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"[Pp]assword:", 60 * slow)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * slow)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        check("Desktop starts", wait_for("pgrep -x plasmashell && ! pgrep -x ksplashqml", 300 * slow))
        time.sleep(10 * slow)
        vm.run("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE")
        rc, out = vm.run("systemctl is-enabled tor nftables; pgrep -x tor; sudo ss -tulnH; sudo nft list tables; systemctl --failed --no-legend --plain")
        check("Nothing runs before it is turned on", out.split() == ["disabled", "disabled"], out)
        check("Off after startup", state()["state"] == "off")

        vm.run(f"cat > /tmp/server.sh <<'EOF'\n{SERVER}\nEOF")
        rc, out = vm.run("sudo dmesg -n 1; sudo bash /tmp/server.sh")
        rc2, out2 = as_desktop("valcon-privacy import /home/valcon/Home.conf")
        check("A WireGuard file is added and stays off", rc == 0 and rc2 == 0 and state()["state"] == "off", out + out2)
        # The switch in the bar. The shortcut is only for this test, to open it without a mouse.
        rc, out = vm.run("qdbus6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript '"
                         'panels().forEach(p => p.widgets("com.cazonet.valcon.privacy").forEach(w => { w.globalShortcut = "Meta+F9"; print("found"); }))' "'")
        check("The switch is in the bar", out.count("found") == 1, out)
        on = "valcon-privacy status --json | grep -q '\"state\": \"on\"'"
        vm.key("shift")
        vm.key("meta_l", "f9")
        time.sleep(4 * slow)
        vm.screenshot("0-bar-off")
        vm.key("spc")
        ok = wait_for(on, 30 * slow)
        time.sleep(3 * slow)
        vm.screenshot("0-bar-on")
        vm.key("spc")
        check("The switch in the bar turns the VPN on and off", ok and wait_for("! " + on, 20 * slow), state()["title"])
        vm.key("esc")
        vm.settle(10 * slow)
        before = vm.rows()
        vm.run("(kstart -- valcon-privacy window >/dev/null 2>&1 &)")
        vm.wait_for_change(before, 60 * slow)
        vm.settle(20 * slow)
        vm.screenshot("1-off")
        vm.key("tab")
        time.sleep(1)
        vm.key("spc")
        ok = wait_for(on, 30 * slow)
        time.sleep(slow)
        check("The button in the window turns the VPN on", ok, state()["title"])
        vm.screenshot("2-on")
        as_desktop("valcon-privacy block on")
        rc, out = vm.run("ping -c1 -W5 10.77.0.1 >/dev/null && echo tunnel; ping -c1 -W2 10.0.2.2 >/dev/null 2>&1 && echo outside")
        check("With the block, only the VPN is reachable", out == "tunnel" and state()["block"] == "on", out)
        as_desktop("nmcli connection down Home")
        rc, out = vm.run("ping -c1 -W2 10.0.2.2 >/dev/null 2>&1 && echo outside")
        time.sleep(2 * slow)
        now = state()
        check("The VPN drops: blocked, and the switch says so", now["state"] == "blocked" and "outside" not in out.splitlines(), now["title"])
        vm.screenshot("3-blocked")
        as_desktop("valcon-privacy off")
        rc, out = vm.run("ping -c1 -W5 10.0.2.2 >/dev/null && echo outside; sudo nft list tables")
        check("Off again: the network works and the firewall is empty", out == "outside" and state()["state"] == "off", out)
        vm.run("pkill -f 'valcon-privacy window'")

        vm.key("shift")
        vm.run("(kstart -- valcon-privacy browse >/dev/null 2>&1 &)")
        ok = wait_for("pgrep -u valcon -x tor", 60 * slow)
        time.sleep(3 * slow)
        check("The private browser starts Tor and waits for it", ok and vm.run("pgrep firefox")[0] != 0)
        vm.screenshot("4-connecting")
        vm.key("alt", "f4")
        check("Closing that window stops Tor", wait_for("! pgrep -x tor", 20 * slow))
        vm.run(f"cat > /tmp/browser.py <<'EOF'\n{BROWSER}\nEOF")
        vm.run("(kstart -- python3 -B /tmp/browser.py >/tmp/browser.log 2>&1 &)")
        ok = wait_for("pgrep -f 'firefox-esr.*valcon-private-browser'", 30 * slow)
        time.sleep(20 * slow)
        vm.screenshot("5-browser")
        check("The browser opens in its sandbox", ok and vm.run("pgrep -f 'firefox-esr.*valcon-private-browser'")[0] == 0, vm.run("tail -3 /tmp/browser.log")[1])

        # An installed system logs in with a password, which also opens the wallet for VPN passwords.
        vm.run("pkill firefox; rm ~/.config/kwalletrc; sudo sed -i 's/^User=.*/User=/' /etc/sddm.conf; sudo systemctl restart sddm")
        wait_for("pgrep sddm-greeter", 60 * slow)
        time.sleep(5 * slow)
        for k in (*"valcon", "ret"):
            vm.key(k)
            time.sleep(0.3)
        wait_for("pgrep -x plasmashell && ! pgrep -x ksplashqml", 120 * slow)
        time.sleep(10 * slow)
        rc, out = as_desktop("valcon-privacy import /home/valcon/Home.conf Second")
        time.sleep(5 * slow)
        vm.screenshot("6-after-password-login")
        check("After a password login the wallet is open, and a VPN can be added", "Added Second" in out and
              vm.run("ls ~/.local/share/kwalletd/kdewallet.kwl")[0] == 0, out)
    except (TimeoutError, RuntimeError) as e:
        check("Test run completed", False, str(e))
        vm.screenshot("failure")
    finally:
        if vm.proc.poll() is None:
            vm.proc.kill()
        vm.log.close()
    (a.results / "results.json").write_text(json.dumps({"iso": a.iso.name, "accelerator": "kvm" if desktop.KVM else "tcg (no KVM)",
                                                        "checks": checks}, indent=2) + "\n")
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    return 0 if all(c["passed"] for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
