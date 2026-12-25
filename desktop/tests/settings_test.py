#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and check Valcon Settings in it.

Works the controls and asks the system whether they took effect (settings_session.py), tries
the firewall from outside, joins a simulated Wi-Fi network, answers a password prompt by typing,
opens the quick panel and Info Center's pages, and takes screenshots. Nothing here proves how
real Wi-Fi, Bluetooth, battery, backlight, printer or touchpad hardware behaves.
Results go to tests/results/settings/.
"""
import argparse, json, pathlib, socket, time

from desktop_test import DESKTOP_READY, KVM, TOP, VERSION, VM, HERE
from inspector_test import SESSION, SLOW, serve

HELPER = "/usr/lib/valcon-settings/admin"
# Info Center's pages and a word that each one shows when it works. A virtual machine has no energy data, no firmware data and no OpenCL.
TOOLS = {"glxinfo -B": "OpenGL", "eglinfo -B": "EGL", "vulkaninfo --summary": "Vulkan", "wayland-info": "wl_compositor", "aha --version": "version",
         "sudo -n dmidecode -t memory": "Memory Device", "clinfo --version": "clinfo", "fwupdmgr --version": "fwupd", "lsusb": "", "lspci": "VGA",
         "di-edid-decode --help 2>&1": ""}

# Only programs of the desktop session may change the network, not those of the serial console.
INSIDE = "systemd-run --user --quiet --pipe --wait"
ACCESS_POINT = b"""modprobe mac80211_hwsim radios=2; sleep 6; nmcli radio wifi on; nmcli device set wlan1 managed no; sleep 2
printf 'network={\\n ssid="Test-Network"\\n mode=2\\n frequency=2437\\n key_mgmt=WPA-PSK\\n proto=RSN\\n pairwise=CCMP\\n psk="correct-horse"\\n}\\n' > /run/ap.conf
wpa_supplicant -B -i wlan1 -c /run/ap.conf -D nl80211 > /dev/null; sleep 4
ip addr add 10.77.0.1/24 dev wlan1; firewall-cmd -q --zone=trusted --add-interface=wlan1
dnsmasq --interface=wlan1 --bind-interfaces --port=0 --dhcp-range=10.77.0.10,10.77.0.50 --conf-file=/dev/null
for i in 1 2 3 4 5 6; do
	nmcli device wifi rescan ifname wlan0; sleep 8
	nmcli -t -f SSID device wifi list ifname wlan0 | grep Test-Network && break
done
"""


# The screen would lock after five idle minutes, and then nothing here could be seen.
AWAKE = b"""import signal
from PySide6.QtCore import QCoreApplication
from PySide6.QtDBus import QDBusConnection, QDBusInterface
app = QCoreApplication([])
signal.signal(signal.SIGTERM, signal.SIG_DFL)
for service, path in (("org.freedesktop.ScreenSaver", "/ScreenSaver"), ("org.freedesktop.PowerManagement.Inhibit", "/org/freedesktop/PowerManagement/Inhibit")):
    print(QDBusInterface(service, path, service, QDBusConnection.sessionBus()).call("Inhibit", "test", "test").arguments(), flush=True)
app.exec()
"""


# A VPN whose server never answers. The switches must show it as on, with a warning, and turn it off again.
SILENT_VPN = b"""printf '[Interface]\\nPrivateKey = %s\\nAddress = 10.9.0.2/32\\n[Peer]\\nPublicKey = %s\\nAllowedIPs = 0.0.0.0/0\\nEndpoint = 192.0.2.1:51820\\n' \\
	"$(head -c32 /dev/urandom | base64)" "$(head -c32 /dev/urandom | base64)" > /tmp/silent.conf
valcon-privacy import /tmp/silent.conf > /dev/null
for state in on off; do
	python3 /usr/lib/valcon-settings/quick vpn $state | python3 -c 'import json, sys; vpn = json.load(sys.stdin)["vpn"]; print(vpn["on"], vpn["warn"])'
	nmcli -t -f NAME connection show --active | grep -c silent
done
valcon-privacy remove silent
"""


class Done(Exception):
    """The part that was asked for is over."""


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def reached(port):
    """Whether a program in the virtual machine answers. QEMU itself accepts the connection in any case."""
    try:
        with socket.create_connection(("127.0.0.1", port), 5) as s:
            s.settimeout(8 if SLOW == 1 else 40)
            s.sendall(b"GET / HTTP/1.0\r\n\r\n")
            return s.recv(20).startswith(b"HTTP")
    except OSError:
        return False


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results/settings")
    p.add_argument("--quick", action="store_true", help="only the firewall, the password prompt and Wi-Fi")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    outside = free_port()
    session = serve((HERE / "settings_session.py").read_bytes())
    vm = VM(a.iso, a.results, None, "5G", ["-nic", f"user,model=e1000,net=10.0.9.0/24,hostfwd=tcp:127.0.0.1:{outside}-:4444",
                                           "-audiodev", "none,id=a", "-device", "intel-hda", "-device", "hda-duplex,audiodev=a"])
    try:
        vm.serial_console()
        vm.expect(r"valcon login:", 200 * SLOW)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * SLOW)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        vm.wait(DESKTOP_READY, 300 * SLOW)
        vm.run(SESSION)
        vm.run("export $(systemctl --user show-environment | grep -E '^(DISPLAY|XAUTHORITY|VALCON_GRAPHICS)=')")
        vm.run(f"curl -sf http://10.0.2.2:{serve(AWAKE)}/ > /tmp/awake.py; systemd-run --user --quiet --unit=awake python3 /tmp/awake.py")
        time.sleep(5 * SLOW)

        # Firewall: a program listens, another computer tries to reach it.
        vm.run("(cd /tmp && python3 -m http.server 4444 >/dev/null 2>&1 &)")
        rc, out = vm.wait("systemctl is-active firewalld", 60 * SLOW)
        check("The firewall runs", rc == 0, out if rc == 0 else vm.run("sudo -n journalctl -b -u firewalld -o short-monotonic --no-pager | tail -15")[1])
        rc, out = vm.wait("ss -tlnH | grep 4444", 20 * SLOW)
        check("Firewall refuses a connection from outside", rc == 0 and not reached(outside))
        rc, out = vm.run(f"sudo -n {HELPER} port allow 4444/tcp")
        check("An opened port can be reached", rc == 0 and reached(outside), out)
        rc, out = vm.run(f"sudo -n {HELPER} port remove 4444/tcp")
        check("A closed port can't be reached any more", rc == 0 and not reached(outside), out)
        rc, out = vm.run(f"sudo -n {HELPER} port allow '4444/tcp --panic-on'; sudo -n {HELPER} port allow 99999/tcp; sudo -n {HELPER} firewall maybe")
        check("The administrator's helper refuses anything else", rc != 0 and out.count("A port is a number") == 2, out.replace("\n", "; ")[:200])

        # The password prompt, answered as a user does. The live user has no password, an installed one does.
        vm.run("echo valcon:valcon | sudo -n chpasswd")
        vm.run("sudo -n rm -f /usr/share/polkit-1/rules.d/sudo_on_live.rules; sudo -n systemctl restart polkit; systemctl --user restart plasma-polkit-agent")
        time.sleep(5 * SLOW)
        vm.key("shift")
        before = vm.rows()
        vm.run("rm -f /tmp/done; (systemd-run --user --quiet sh -c 'pkexec " + HELPER + " port allow 4445/tcp; echo $? > /tmp/done' &)")
        shown = vm.wait_for_change(before, 60 * SLOW)
        time.sleep(3 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot("password")
        rc, _ = vm.run("test -e /tmp/done")
        for _ in range(2):   # a slow computer can take one key press for two
            for k in (*"valcon", "ret"):
                vm.key(k)
                time.sleep(0.5)
            rc2, out = vm.wait("grep -q 0 /tmp/done && sudo -n firewall-cmd --list-ports | grep 4445", 20 * SLOW)
            if rc2 == 0:
                break
            vm.screenshot("password-again")
            vm.key("ctrl", "a")
        check("Opening a port asks for the password first", shown and rc != 0 and rc2 == 0, out)
        vm.run(f"sudo -n {HELPER} port remove 4445/tcp")

        vm.run("sudo -n dmesg -n 1")   # the kernel writes about each network into this console
        # Wi-Fi, with radios that the kernel simulates. The second one is the access point.
        rc, out = vm.run(f"curl -sf http://10.0.2.2:{serve(ACCESS_POINT)}/ > /tmp/ap.sh; sudo -n sh /tmp/ap.sh 2>&1 | tail -3", 120 * SLOW)
        check("A simulated Wi-Fi network is in range", "Test-Network" in out, out.replace("\n", "; ")[-200:])
        join = "import sys; sys.path[:0] = [\"/usr/lib/valcon-settings\", \"/usr/lib/valcon\"]; from pages.network import *; join(\"Test-Network\", \"%s\")"
        rc, out = vm.run(f"{INSIDE} python3 -c '{join % 'wrong-password'}' 2>&1 | tail -1", 120 * SLOW)
        rc2, out2 = vm.run("nmcli -t -f NAME connection show | grep -c Test-Network")
        check("A wrong Wi-Fi password is reported and not kept", "Check the password" in out and out2 == "0", out[-200:])
        rc, out = vm.run(f"{INSIDE} python3 -c '{join % 'correct-horse'}' 2>&1 | tail -1; nmcli -t -f DEVICE,STATE,CONNECTION device | grep wlan0", 120 * SLOW)
        check("Joins the Wi-Fi network with the right password", "connected:Test-Network" in out, out[-200:])

        vm.run(f"curl -sf http://10.0.2.2:{serve(SILENT_VPN)}/ > /tmp/vpn.sh")
        rc, out = vm.run(f"{INSIDE} sh /tmp/vpn.sh 2>&1", 60 * SLOW)
        check("A VPN that doesn't answer shows a warning and can be turned off", out.split() == ["True", "True", "1", "False", "False", "0"],
              out.replace("\n", "; ")[-200:])

        if a.quick:
            raise Done
        vm.run(f"curl -sf http://10.0.2.2:{session}/ > /tmp/session.py")
        vm.key("shift")
        vm.run("(systemd-run --user --quiet --unit=session sh -c 'python3 /tmp/session.py > /tmp/session.log 2> /tmp/session.err' &)")
        for _ in range(60 * SLOW):
            time.sleep(5)
            vm.key("shift")   # the screen locks after five idle minutes
            if vm.run("systemctl --user is-active session")[1] != "active":
                break
        rc, out = vm.run("cat /tmp/session.log")
        for line in out.splitlines():
            if line.startswith("{"):
                found = json.loads(line)
                check(found["check"], found["passed"], found["detail"])
        rc, out = vm.run("grep -v 'kf\\.\\|qt\\.' /tmp/session.err | tail -4")
        check("Valcon Settings reports no errors", "Traceback" not in out and "Error" not in out, out[-300:])

        rc, out = vm.run("sudo -n journalctl -b -u polkit --no-pager -o cat | grep 'FAILED to authenticate' | sed 's/.*for action //; s/ for .*//' | sort -u")
        check("No page asks for the password only to show itself", not out, out.replace("\n", ", "))

        vm.run("(systemd-run --user --quiet valcon-settings overview &)")
        time.sleep(6 * SLOW)
        vm.settle(20 * SLOW)
        for page in ("overview", "look", "network", "sound", "display", "energy", "security", "about"):
            vm.key("shift")   # the screen locks after five idle minutes
            vm.run(f"timeout 20 valcon-settings {page}")
            time.sleep(2 * SLOW)
            vm.settle(15 * SLOW)
            vm.screenshot(page)
        rc, out = vm.run("pgrep -fc /usr/lib/valcon-settings/main.py")
        check("A second start uses the open window", out == "1", f"{out} running")
        vm.run("pkill -f valcon-settings/main.py; sleep 3")

        before = vm.rows()
        vm.key("meta_l", "x")
        opened = vm.wait_for_change(before, 30 * SLOW)
        rc, out = vm.run("busctl --user call org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver GetActive")
        check("Meta+X opens the quick panel", opened and out == "b false", "" if out == "b false" else f"the screen is locked: {out}")
        vm.settle(15 * SLOW)
        vm.screenshot("quick-panel")
        # Its pages, opened as with the keyboard: the first switch is Wi-Fi, and without Bluetooth the second is the VPN.
        for name, steps in (("networks", ("tab", "right")), ("vpn", ("esc", "tab", "right"))):
            for step in steps:
                vm.key(step)
                time.sleep(1 * SLOW)
            vm.settle(15 * SLOW)
            vm.screenshot(f"quick-panel-{name}")
        vm.key("esc")
        vm.key("esc")
        rc, out = vm.run("journalctl --user -b --no-pager -o cat | grep -E 'valcon.controls.*(Error|not a type|not installed|Unable)'")
        check("No errors from the quick panel", rc != 0, out[:300])

        missing = []
        for tool, word in TOOLS.items():
            vm.key("shift")
            rc, out = vm.run(f"{tool} 2>&1 | head -200", 60 * SLOW)
            if "not found" in out or word.lower() not in out.lower():
                missing.append(tool)
        check("Info Center's pages have the programs they need", not missing, ", ".join(missing))
        vm.serial.sendall(b"sudo systemctl poweroff\n")
        vm.proc.wait(90 * SLOW)
    except Done:
        pass
    except (TimeoutError, RuntimeError) as e:
        check("Test run completed", False, str(e))
        vm.screenshot("failure")
    finally:
        vm.proc.kill()
        (a.results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    return 0 if checks and all(c["passed"] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
