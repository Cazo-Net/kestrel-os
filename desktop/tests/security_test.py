#!/usr/bin/env python3
"""Turn security mode on and off on an installed system in QEMU, and attack it in between.

The live image forgets everything at shutdown, so this unpacks the ISO's own files onto a
virtual disk and starts that, which skips the installer. Every protection is tried for real:
a connection from outside, a USB stick, a second keyboard, an idle screen, a debugger and a
shell inside Firefox's isolation. The mode has to survive a restart, valcon.security=off
has to pause it, and turning it off has to leave the system as it was.

Needs root, to unpack the files with their owners. No host disk is touched.
"""
import argparse
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import desktop_test as desktop

SLOW = 1 if desktop.KVM else 6
PORT = 4444
LOCKED = "loginctl show-session $(loginctl | awk '/seat0/{print $1; exit}') -p LockedHint | grep "
# What security mode may change. Compared before and after.
SNAPSHOT = r"""nft -s list ruleset; sysctl kernel.yama.ptrace_scope kernel.kptr_restrict kernel.perf_event_paranoid \
kernel.io_uring_disabled dev.tty.ldisc_autoload; grep -H . /sys/module/usbcore/parameters/authorized_default \
/sys/bus/usb/devices/usb*/authorized_default; md5sum /etc/xdg/kscreenlockerrc; systemctl is-active bluetooth avahi-daemon; \
systemctl is-enabled bluetooth avahi-daemon; find /etc /usr/local /run/systemd/system -not -type d -not -name 'subscriptions.conf*'; \
ls -A /var/lib/valcon-security 2>/dev/null"""


# QEMU has no USB device that pretends to be a hub, and this disk is not encrypted, so these run on made-up ones.
UNIT = r"""import importlib.machinery, importlib.util, os, pathlib, tempfile
loader = importlib.machinery.SourceFileLoader("tool", "/usr/bin/valcon-security")
tool = importlib.util.module_from_spec(importlib.util.spec_from_loader("tool", loader))
loader.exec_module(tool)
folder = pathlib.Path(tempfile.mkdtemp())
def kind(*interfaces, end=b""):
    (folder / "bDeviceClass").write_text("09")
    (folder / "descriptors").write_bytes(bytes([18, 1] + [0] * 16 + [9, 2] + [0] * 7) + b"".join(
        bytes([9, 4, 0, 0, 1, *i, 0]) for i in interfaces) + end)
    return tool.usb_kind(folder)
assert kind((9, 0, 0)) == kind((9, 0, 1), (9, 0, 2)) == "hub"
assert "hub" not in (kind(), kind((9, 0, 0), (3, 1, 1)), kind((9, 0, 0), end=bytes([0, 9, 4])), kind((9, 0, 0), end=bytes([9, 4])))
(folder / "lsblk").write_text("#!/bin/sh\necho crypt\n")
(folder / "lsblk").chmod(0o755)
os.environ["PATH"] = f"{folder}:{os.environ['PATH']}"
disk = lambda: next(a["on"] for a in tool.always() if a["title"] == "Disk encryption")
tool.SHIPPED_KEY = folder / "key"
assert disk()
tool.SHIPPED_KEY.touch()
assert not disk()"""


def make_disk(iso, folder):
    """An installed Valcon: the image's files on a disk, with a user who has a password."""
    root = folder / "root"
    subprocess.run(["xorriso", "-osirrox", "on", "-indev", iso, "-extract", "/live", folder / "live"],
                   check=True, capture_output=True)
    for layer in sorted((folder / "live").glob("*.squashfs")):   # a second one lies over the first, as in a live start
        subprocess.run(["unsquashfs", "-q", "-n", "-f", "-d", root, layer], check=True)
    for name in ("vmlinuz", "initrd.img"):
        shutil.copy(folder / "live" / name, folder / name)
    (root / "etc/fstab").write_text("/dev/vda / ext4 defaults 0 1\n")
    (root / "etc/hostname").write_text("valcon\n")
    (root / "etc/hosts").write_text("127.0.0.1 localhost\n127.0.1.1 valcon\n")
    (root / "etc/sddm.conf").write_text("[Autologin]\nUser=valcon\nSession=plasma\n")
    # A stand-in for a service that shares something, under a name that security mode knows.
    (root / "usr/lib/systemd/system/avahi-daemon.service").write_text(
        "[Service]\nExecStart=/usr/bin/sleep infinity\n[Install]\nWantedBy=multi-user.target\n")
    subprocess.run(["chroot", root, "sh", "-ec", """
        useradd -m -s /bin/bash -c Valcon -G sudo,audio,video valcon
        echo valcon:valcon | chpasswd
        su valcon -c 'mkdir -p ~/.local/state/valcon && touch ~/.local/state/valcon/welcome-seen'  # no tour over the windows
        echo 'valcon ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/test
        systemctl enable avahi-daemon.service serial-getty@ttyS0.service
        systemctl disable live-config.service"""], check=True, capture_output=True)
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-d", root, folder / "disk.img", "9G"], check=True)
    shutil.rmtree(root)
    (folder / "live/filesystem.squashfs").unlink()


class Installed(desktop.VM):
    """Starts the disk directly. Its keyboard and mouse are on USB, as on most desktops."""

    def __init__(self, folder, results, options=""):
        self.results, self.log = results, open(results / "serial.log", "ab")
        self.dir = tempfile.TemporaryDirectory()
        q, s = f"{self.dir.name}/qmp", f"{self.dir.name}/serial"
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        accel = ["-accel", "kvm", "-cpu", "host"] if desktop.KVM else ["-accel", "tcg,thread=multi", "-cpu", "Nehalem"]
        self.proc = subprocess.Popen([
            "qemu-system-x86_64", "-machine", "pc,i8042=off", *accel, "-m", "4G", "-smp", str(min(4, os.cpu_count() or 1)),
            "-display", "none", "-no-reboot", "-kernel", folder / "vmlinuz", "-initrd", folder / "initrd.img",
            "-append", f"root=/dev/vda rw quiet console=tty0 console=ttyS0 {options}",
            "-drive", f"file={folder}/disk.qcow2,if=virtio", "-device", "virtio-vga,xres=1920,yres=1080",
            "-device", "qemu-xhci,id=usb", "-device", "usb-kbd,bus=usb.0,id=keyboard", "-device", "usb-tablet,bus=usb.0",
            "-nic", f"user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:{self.port}-:{PORT}",
            "-qmp", f"unix:{q},server=on,wait=off", "-serial", f"unix:{s},server=on,wait=off"])
        self.qmp_file = self.connect(q).makefile("rw")
        self.qmp_file.readline()
        self.qmp("qmp_capabilities")
        self.serial = self.connect(s)
        self.buf = b""
        self.expect(r"valcon login:", 200 * SLOW)
        self.serial.sendall(b"valcon\n")
        self.expect(r"[Pp]assword:", 60 * SLOW)
        self.serial.sendall(b"valcon\n")
        self.expect(r"\$ ", 60 * SLOW)
        self.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        self.run("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE")
        if not self.wait_for(desktop.DESKTOP_READY, 100 * SLOW):
            raise RuntimeError("the desktop did not start")

    def wait_for(self, command, seconds):
        end = time.time() + seconds
        while time.time() < end:
            if self.run(command)[0] == 0:
                return True
            time.sleep(2)
        return False

    def click(self, x, y):
        self.qmp("input-send-event", events=[{"type": "abs", "data": {"axis": a, "value": v * 32767 // m}}
                                             for a, v, m in (("x", x, 1920), ("y", y, 1080))])
        time.sleep(0.5)
        for down in (True, False):
            self.qmp("input-send-event", events=[{"type": "btn", "data": {"down": down, "button": "left"}}])
            time.sleep(0.1)

    def type(self, text):
        for key in [*text, "ret"]:
            self.key(key)
            time.sleep(0.3)

    def wake(self):
        """Unlock the screen if it locked during earlier checks, which are slow without KVM."""
        self.key("shift")
        if self.run(LOCKED + "yes")[0] == 0:
            time.sleep(2 * SLOW)
            self.type("valcon")
            self.wait_for(LOCKED + "no", 10 * SLOW)

    def parts(self):
        """What the tool says about each part, and the whole report."""
        _, out = self.run("sudo valcon-security check --json")
        report = json.loads(out)
        return {p["id"]: p["state"] for p in report["parts"]}, report

    def reachable(self):
        """Whether a program outside the virtual machine gets an answer from a listener in it."""
        self.run(f"pkill -f 'http.server {PORT}'; (python3 -m http.server {PORT} --directory /usr/share/valcon "
                 ">/dev/null 2>&1 &); for i in $(seq 40); do ss -ltn | grep -q :%d && break; sleep 0.5; done" % PORT)
        try:
            # QEMU itself accepts the connection, so only an answer counts.
            with socket.create_connection(("127.0.0.1", self.port), 5) as c:
                c.settimeout(8)
                c.sendall(b"GET / HTTP/1.0\r\n\r\n")
                return c.recv(4) == b"HTTP"
        except OSError:
            return False

    def stop(self):
        self.serial.sendall(b"sudo systemctl poweroff\n")
        try:
            self.proc.wait(60 * SLOW)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path,
                   default=desktop.TOP / f"output-desktop/valcon-desktop-{desktop.VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=desktop.HERE / "results-security")
    p.add_argument("--work", type=pathlib.Path, default=desktop.TOP / "output-desktop/security-test",
                   help="where the virtual disk goes; it is kept for the next run")
    a = p.parse_args()
    a.work = a.work.resolve()
    a.results.mkdir(parents=True, exist_ok=True)
    (a.results / "serial.log").unlink(missing_ok=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    disk = a.work / "disk.img"
    if not disk.exists() or disk.stat().st_mtime < a.iso.stat().st_mtime:
        shutil.rmtree(a.work, ignore_errors=True)
        a.work.mkdir(parents=True)
        make_disk(a.iso, a.work)
    (a.work / "disk.qcow2").unlink(missing_ok=True)
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", disk, "-F", "raw", a.work / "disk.qcow2"], check=True)
    subprocess.run(["qemu-img", "create", "-q", "-f", "raw", a.work / "stick.img", "16M"], check=True)

    started = time.time()
    vm = Installed(a.work, a.results)
    try:
        attack(vm, check)
        vm.stop()
        vm = Installed(a.work, a.results)
        after_restart(vm, check)
        vm.stop()
        vm = Installed(a.work, a.results, "valcon.security=off")
        recovery(vm, check)
        vm.stop()
    except (TimeoutError, RuntimeError, ValueError) as e:
        check("Test run completed", False, repr(e))
        vm.screenshot("failure")
    finally:
        if vm.proc.poll() is None:
            vm.proc.kill()
        vm.log.close()
    (a.results / "results.json").write_text(json.dumps({
        "iso": a.iso.name, "version": desktop.VERSION, "accelerator": "kvm" if desktop.KVM else "tcg (no KVM)",
        "seconds": round(time.time() - started), "checks": checks}, indent=2) + "\n")
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    return 0 if all(c["passed"] for c in checks) else 1


def attack(vm, check):
    # Only root can read the two about addresses.
    _, out = vm.run("sudo sysctl -n kernel.yama.ptrace_scope kernel.kptr_restrict net.core.bpf_jit_harden dev.tty.ldisc_autoload "
                    "vm.mmap_rnd_bits vm.mmap_rnd_compat_bits; cat /proc/sys/net/ipv[46]/conf/*/accept_redirects | sort -u")
    check("Everyone has basic kernel protection", out.split() == ["1", "1", "1", "0", "32", "16", "0"], out.replace("\n", " "))
    _, out = vm.run("python3 -c 'import socket; socket.socket(33, 2, 2)' 2>&1 | tail -n 1; grep -c '^rxrpc ' /proc/modules")
    check("A program can't make Linux load a rare driver", "not supported" in out and out.split()[-1] == "0", out.replace("\n", " "))
    vm.run("mkdir -p ~/clients ~/Downloads; echo secret > ~/clients/report.txt; echo '<h1>Downloaded page</h1>' > ~/Downloads/page.html")
    # Open the port in the everyday firewall, where there is one.
    vm.run(f"command -v firewall-cmd && sudo firewall-cmd --add-port={PORT}/tcp")
    check("A listener can be reached while the mode is off", vm.reachable())
    vm.run(f"cat > /tmp/snapshot <<'END'\n{SNAPSHOT}\nEND")
    vm.run("sudo sh /tmp/snapshot > /tmp/before 2>&1")

    # The way a person does it: open the window and click once.
    vm.run("(kstart -- valcon-security window >/dev/null 2>&1 &)")
    start, seen = time.time(), False
    while not seen and time.time() < start + 90 * SLOW:   # its button is ivory, on a dark window
        time.sleep(2)
        x, y = BUTTON
        row = vm.rows(left=x - 80, top=y - 9, right=x + 80, bottom=y - 8)[0]   # above its words
        below = vm.rows(left=x - 80, top=y + 60, right=x + 80, bottom=y + 61)[0]   # not something else as bright
        seen = sum(row[i] > 215 and row[i + 2] > 180 for i in range(0, len(row) - 2, 3)) > 80 and max(below) < 60
    print(f"The window is there after {time.time() - start:.0f} s", vm.run("pgrep -a ksplash; uptime")[1], flush=True)
    time.sleep(2 * SLOW)
    vm.screenshot("1-off")
    vm.click(*BUTTON)
    on = vm.wait_for("test -e /run/valcon-security/resumed", 15 * SLOW)
    time.sleep(6 * SLOW)
    parts, report = vm.parts()
    check("One click turns it on, without a password", on and report["mode"] == "on")
    check("Every part is really on", set(parts.values()) == {"on"}, ", ".join(f"{k} {v}" for k, v in parts.items()))
    vm.screenshot("2-on")

    check("The listener can't be reached", not vm.reachable())
    rc, out = vm.run("ping -c 1 -W 5 10.0.2.2")
    check("Outgoing connections work", rc == 0, out[:120])

    vm.qmp("blockdev-add", **{"driver": "raw", "node-name": "stick",
                              "file": {"driver": "file", "filename": str(vm_path(vm, "stick.img"))}})
    vm.qmp("device_add", driver="usb-storage", bus="usb.0", drive="stick", id="stick")
    time.sleep(2 * SLOW)
    vm.screenshot("3-usb-blocked")
    _, disks = vm.run("ls /dev/sd*")
    _, report = vm.parts()
    blocked = report["blocked_usb"]
    check("A new USB stick stays off", "No such file" in disks and [b["kind"] for b in blocked] == ["storage"],
          ", ".join(b["name"] for b in blocked))
    vm.run(f"sudo valcon-security allow-usb {blocked[0]['id'] if blocked else 'none'}")
    check("It works once it is allowed", vm.wait_for("ls /dev/sda", 5 * SLOW))
    vm.qmp("device_add", driver="usb-kbd", bus="usb.0", id="second")
    time.sleep(2 * SLOW)
    _, report = vm.parts()
    check("A second keyboard stays off", [b["kind"] for b in report["blocked_usb"]] == ["keyboard"])
    vm.qmp("device_del", id="second")
    vm.qmp("device_del", id="keyboard")
    time.sleep(SLOW)
    vm.qmp("device_add", driver="usb-kbd", bus="usb.0", id="keyboard")
    time.sleep(2 * SLOW)
    vm.screenshot("4-keyboard-let-in")
    _, report = vm.parts()
    check("The last keyboard can be replaced", not report["blocked_usb"])

    rc, out = vm.run("systemctl is-active avahi-daemon; sudo systemctl start avahi-daemon bluetooth 2>&1")
    check("Sharing and Bluetooth are off and can't start", rc != 0 and out.startswith("inactive") and "masked" in out, out[:160])
    vm.run("cat > /tmp/trace.py <<'END'\nimport ctypes, os, time\npid = os.fork()\nif not pid: time.sleep(9)\n"
           "libc = ctypes.CDLL(None, use_errno=True)\nprint('allowed' if libc.ptrace(16, pid, 0, 0) == 0 else 'refused')\nos.kill(pid, 9)\nEND")
    _, out = vm.run("python3 /tmp/trace.py; sudo python3 /tmp/trace.py")
    check("Only an administrator can debug programs", out.split() == ["refused", "allowed"], out.replace("\n", " "))
    rc, _ = vm.run("bwrap --unshare-all --ro-bind / / --proc /proc --dev /dev true")
    check("Valcon's own sandboxes still work", rc == 0)

    rc, out = vm.run("flock -n /run/valcon-security.lock true 2>&1")
    check("Only an administrator can hold the tool's lock", rc != 0 and "denied" in out, out)
    vm.run(f"cat > /tmp/unit.py <<'END'\n{UNIT}\nEND")
    rc, out = vm.run("python3 -I /tmp/unit.py 2>&1")
    check("False hubs and an open disk are not trusted", rc == 0, out[-200:])

    firefox(vm, check)

    vm.wake()
    began = time.time()
    locked = vm.wait_for(LOCKED + "yes", 200)
    check("The screen locks after two idle minutes", locked and time.time() - began > 90, f"{time.time() - began:.0f} s")
    time.sleep(2 * SLOW)
    vm.key("shift")
    time.sleep(2 * SLOW)
    vm.screenshot("6-locked")
    vm.type("valcon")
    check("The owner's password opens it",
          vm.wait_for(LOCKED + "no", 10 * SLOW))

    vm.run("sudo nft delete table inet valcon_security")
    parts, report = vm.parts()
    check("The check notices a missing firewall", parts["firewall"] == "failed" and not report["works"])
    vm.run("sudo valcon-security use firewall")
    vm.run("sudo valcon-security skip kernel")
    parts, _ = vm.parts()
    check("One part can be repaired and another left out", (parts["firewall"], parts["kernel"]) == ("on", "skipped"))
    vm.run("sudo valcon-security use kernel")
    rc, out = vm.run("cp /bin/bash /tmp/sshd; sudo valcon-security off; sudo /tmp/sshd -c 'valcon-security on; true'")
    parts, _ = vm.parts()
    check("It refuses to shut out someone who is logged in remotely", "shut you out" in out and parts["firewall"] == "off", out[-160:])
    vm.run("sudo sh /tmp/snapshot > /tmp/after 2>&1")
    _, out = vm.run("diff /tmp/before /tmp/after")
    check("Turning it off puts everything back", not out, out[:400])
    check("The listener can be reached again", vm.reachable())
    vm.run("sudo valcon-security on")


def vm_path(vm, name):
    return pathlib.Path(vm.proc.args[vm.proc.args.index("-kernel") + 1]).parent / name


def firefox(vm, check):
    vm.wake()
    vm.run("pkill -f valcon-security/window.py; (kde-open ~/Downloads/page.html >/dev/null 2>&1 &)")
    inside = "p=$(pgrep -xo firefox-esr); sudo nsenter -t $p -a -S $(id -u) -G $(id -g) env HOME=$HOME DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus"
    ran = vm.wait_for("pgrep -x firefox-esr", 20 * SLOW)
    time.sleep(10 * SLOW)
    vm.key("shift")
    time.sleep(SLOW)
    vm.screenshot("5-firefox")
    parts, _ = vm.parts()
    check("Firefox starts locked in", ran and parts["browser"] == "on")
    _, out = vm.run(f"{inside} sh -c 'cat ~/clients/report.txt; ls /home/*; cat ~/Downloads/page.html'")
    check("It can't see client files, only downloads", "No such file" in out and "secret" not in out and "Downloaded page" in out,
          out.replace("\n", "; "))
    _, out = vm.run(f"{inside} busctl --address=unix:path=/run/user/$(id -u)/bus call org.freedesktop.systemd1 "
                    "/org/freedesktop/systemd1 org.freedesktop.systemd1.Manager GetDefaultTarget 2>&1; "
                    "busctl --user call org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager GetDefaultTarget")
    check("It can't ask systemd to start programs", 's "' not in out.split("\n")[0] and 's "' in out.split("\n")[-1], out.replace("\n", "; "))
    talk = "busctl --address=unix:path=/run/user/$(id -u)/bus call org.freedesktop.Notifications "
    note = talk + ("/org/freedesktop/Notifications org.freedesktop.Notifications Notify 'susssasa{sv}i' "
                   "Firefox 0 firefox-esr Test Test 0 0 3000 2>&1")
    # Plasma shows the notifications, and the same program runs scripts for whoever may talk to it.
    script = talk + "/PlasmaShell org.kde.PlasmaShell evaluateScript s 'print(6*7)' 2>&1"
    _, sent = vm.run(f"{inside} {note}")
    _, refused = vm.run(f"{inside} {script}")
    _, control = vm.run(script)
    check("It can show notifications, but not control the desktop",
          sent.startswith("u ") and "42" not in refused and "42" in control, "; ".join((sent, refused, control)))
    _, out = vm.run(f"{inside} sh -c 'cd /run/user/*; ls -d pipewire-0 pulse/native; pactl info | grep ^Server.Name' 2>&1")
    check("It has sound, but not PipeWire's own socket", "\npulse/native" in "\n" + out and "cannot access 'pipewire-0'" in out,
          out.replace("\n", "; "))
    vm.run("kde-open ~/Downloads/page.html >/dev/null 2>&1")
    time.sleep(3 * SLOW)
    vm.wait_for("[ $(pgrep -xc firefox-esr) = 1 ]", 20 * SLOW)   # what hands the link over ends by itself
    _, out = vm.run("pgrep -xc firefox-esr")
    check("A link opens in the same Firefox", out == "1", f"{out} running")
    vm.run("pkill -x firefox-esr; sleep 3; (CLIENT_KEY=hidden firefox >/dev/null 2>&1 &)")
    ran = vm.wait_for("pgrep -x firefox-esr", 20 * SLOW)
    time.sleep(SLOW)
    _, out = vm.run(f"{inside} sh -c 'cat /proc/[0-9]*/environ' 2>/dev/null | tr '\\0' '\\n' | sort -u")
    check("It gets no keys from the environment", ran and "WAYLAND_DISPLAY=" in out and "CLIENT_KEY" not in out,
          " ".join(line.split("=")[0] for line in out.split("\n")))
    vm.run("pkill -x firefox-esr; sleep 3; (/usr/lib/firefox-esr/firefox-esr >/dev/null 2>&1 &)")
    vm.wait_for("pgrep -x firefox-esr", 10 * SLOW)
    time.sleep(SLOW)
    parts, _ = vm.parts()
    check("The check notices a Firefox that is not locked in", parts["browser"] == "restart")
    vm.run("pkill -x firefox-esr")


def after_restart(vm, check):
    parts, _ = vm.parts()
    early = {k: v for k, v in parts.items() if k != "usb"}
    check("It is on again after a restart", set(early.values()) == {"on"}, ", ".join(f"{k} {v}" for k, v in parts.items()))
    check("New USB devices are refused after startup", vm.wait_for("grep -q 0 /sys/bus/usb/devices/usb1/authorized_default", 30 * SLOW)
          and not vm.parts()[1]["blocked_usb"])
    _, out = vm.run("systemctl is-active avahi-daemon; systemctl --failed --no-legend --plain")
    check("Sharing stayed off, and nothing failed", out == "inactive", out)
    check("The listener can't be reached after a restart", not vm.reachable())


def recovery(vm, check):
    parts, report = vm.parts()
    check("valcon.security=off pauses everything", report["mode"] == "paused" and "on" not in parts.values(),
          ", ".join(f"{k} {v}" for k, v in parts.items()))
    # Turn it off from the window, which asks for the password.
    vm.run("sudo valcon-security on; (kstart -- valcon-security window >/dev/null 2>&1 &)")
    time.sleep(8 * SLOW)
    vm.click(*BUTTON)
    time.sleep(6 * SLOW)
    vm.screenshot("7-password")
    _, report = vm.parts()
    asked = report["mode"] == "on"
    vm.type("valcon")
    off = vm.wait_for("! sudo test -e /var/lib/valcon-security/state.json", 10 * SLOW)
    check("Turning it off needs the password", asked and off)
    _, out = vm.run("systemctl is-active avahi-daemon")
    check("What was stopped runs again", out == "active", out)


# The main button, in the middle of a 1920x1080 screen where KWin puts the window. It stands some
# pixels lower while the mode is off, because its text is a line longer. This is on the button in both cases.
BUTTON = (667, 309)

if __name__ == "__main__":
    sys.exit(main())
