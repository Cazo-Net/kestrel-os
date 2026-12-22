#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU, add gaming, use its account, and remove it again.

It works as a person would: from the applications menu, by keyboard, with the passwords typed
where they are asked for. What a game may not do is tried in the gaming account's own desktop.
The work account does the same things first, to show that they work where they are allowed.

The live image keeps changes in memory, so the virtual machine gets 12 GB. Games and real
graphics are not tested: QEMU has no graphics card to run them on. APT_PROXY is an optional
HTTP proxy for the guest's package downloads; the host is 10.0.2.2 there.
"""
import argparse
import json
import os
import pathlib
import re
import shlex
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import desktop_test as desktop

SLOW = 1 if desktop.KVM else 6
PASSWORD = "correct horse"

# Make the live session behave like an installed system: a disk boot, where administrators type
# their password. The screen may not dim or lock by itself, so that a lock is the add-on's doing.
# KDE's password store may not ask for a password of its own when a VPN is used.
# Then save two VPNs, connect one of them, and prepare the USB drive.
SETUP = """(set -e
sed s/boot=live/boot=disk/ /proc/cmdline > /tmp/cmdline
sudo mount --bind /tmp/cmdline /proc/cmdline
sudo rm /usr/share/polkit-1/rules.d/sudo_on_live.rules
systemd-run --user --quiet kde-inhibit --power --screenSaver sleep infinity
kwriteconfig6 --file kwalletrc --group Wallet --key Enabled false
for vpn in office client; do
    sudo nmcli connection add type wireguard con-name $vpn-vpn ifname $vpn autoconnect no \
        ipv4.method manual ipv4.addresses 10.99.${#vpn}.$((n += 2))/32 ipv6.method disabled \
        wireguard.private-key $(head -c 32 /dev/urandom | base64)
done
sudo nmcli connection up office-vpn
sudo mkfs.ext4 -q -F -L CLIENT -E root_owner=1000:1000 $(lsblk -ndo PATH,TRAN | awk '$2 == "usb" {print $1}')
sudo udevadm settle)"""
DRIVE = "/dev/disk/by-label/CLIENT"
# What a game may not do: the command, and how the work account undoes it.
FORBIDDEN = {
    "switch off the network": ("nmcli networking off", "nmcli networking on && nm-online -q && nmcli connection up office-vpn"),
    "disconnect the VPN in use": ("nmcli connection down office-vpn", "nmcli connection up office-vpn"),
    "connect a saved VPN": ("nmcli connection up client-vpn", "nmcli connection down client-vpn"),
    "open a plugged-in drive": (f"udisksctl mount --no-user-interaction -b {DRIVE}", f"udisksctl unmount -b {DRIVE}"),
    "schedule a job": ("echo '@daily true' | crontab -", "crontab -r"),
    "stay running after logout": ("loginctl enable-linger", "loginctl disable-linger"),
}
# Actions that would bring up a password prompt in an account's desktop: pkcheck exits with 2 for those.
PROMPTS = """sudo sh -c 'P=$(pgrep -u {} -x plasmashell); for a in {}; do
    pkcheck --action-id $a --process $P >/dev/null 2>&1; [ $? = 2 ] && echo $a; done'"""
# What the power buttons offer: "yes", "no", or "challenge" for a password.
POWER = "; ".join(f"busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager Can{action}"
                  for action in ("PowerOff", "Reboot", "Suspend"))
REFUSED = re.compile("not authorized|not allowed|denied", re.I)  # nmcli can say this and still exit with 0
LOCKED = "loginctl show-session $(loginctl show-user $USER -p Display --value) -p LockedHint --value"
SCREEN = "cat /sys/class/tty/tty0/active"
PACKAGES = "dpkg-query -W -f '${binary:Package} ${Version} ${db:Status-Abbrev}\\n' | sha256sum"
SIZE = r"""P=$(python3 -c "import json; print(*json.load(open('/var/lib/valcon-gaming/state.json'))['packages'])")
MB='{s += $NF} END {printf "%.0f MB", s * unit / 1000000}'
echo "$(echo $P | wc -w) packages, $(apt-cache show --no-all-versions $P | grep ^Size: | awk -v unit=1 "$MB") to download," \
    "$(dpkg-query -W -f '${Installed-Size}\n' $P | awk -v unit=1024 "$MB") on disk"
"""
# Everything the add-on puts outside the account and the packages. Prints what is there.
FILES = """sudo sh -c 'ls -d /home/gaming /usr/games/steam /var/lib/valcon-gaming /etc/cron.deny /etc/apt/*.d/valcon-gaming* \
    /etc/polkit-1/rules.d/*gaming* /etc/systemd/logind.conf.d/*gaming* /usr/local/share/applications/steam.desktop' 2>/dev/null
busctl get-property org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager KillOnlyUsers"""
AS_GAMING = ("U=$(id -u gaming); sudo runuser -u gaming -- env XDG_RUNTIME_DIR=/run/user/$U "
             "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$U/bus ")
# Leave a process behind in the login session, as Proton's helpers can. By default it outlives the logout.
LEAVE_PROCESS = """S=$(loginctl show-session $(loginctl show-user gaming -p Display --value) -p Scope --value)
sudo setsid runuser -u gaming -- sleep infinity >/dev/null 2>&1 &
sleep 2; pgrep -u gaming -x sleep | sudo tee /sys/fs/cgroup/user.slice/user-$(id -u gaming).slice/$S/cgroup.procs"""


class Person:
    """Someone at the virtual machine's keyboard, with a serial console to check the result."""

    def __init__(self, vm):
        self.vm = vm

    def run(self, command, seconds=60):
        return self.vm.run(command, seconds * SLOW)

    def wait(self, command, seconds=60):
        end = time.time() + seconds * SLOW
        while self.vm.run(command)[0]:
            if time.time() > end:
                return False
            time.sleep(1)
        return True

    def press(self, *keys):
        for key in keys:
            self.vm.key(*key.split("+"))
            time.sleep(0.3)

    def write(self, text):
        self.press(*("spc" if character == " " else character for character in text))

    def picture(self):
        """What the virtual display shows, in rows of pixels."""
        with tempfile.NamedTemporaryFile(suffix=".ppm") as file:
            self.vm.qmp("screendump", filename=file.name, format="ppm")
            data = file.read()
        width = 3 * int(data.split(None, 2)[1])
        return [data[i:i + width] for i in range(0, len(data), width)]

    def look(self, since=None):
        """Wait until the display is on and stands still, and differs from an earlier picture if one is given.

        A few rows may keep changing, as a blinking cursor makes them.
        """
        def differ(a, b):
            return sum(x != y for x, y in zip(a, b))
        end, last = time.time() + 10 * SLOW, self.picture()
        while time.time() < end:
            time.sleep(SLOW / 3)
            now = self.picture()
            lit = sum(row.count(0) < len(row) for row in now)
            if lit > len(now) / 2 and differ(last, now) < 50 and (since is None or differ(since, now) > 100):
                return
            last = now

    def window(self, title):
        """Wait until the work desktop shows a window with this title."""
        match = f"busctl --user call org.kde.KWin /WindowsRunner org.kde.krunner1 Match s {shlex.quote(title)}"
        found = self.wait(f"{match} | grep -qF {shlex.quote(title)}")
        self.look()
        return found

    def open(self, name):
        """Open something from the applications menu."""
        before = self.picture()
        self.press("meta_l")
        self.look(since=before)
        before = self.picture()
        self.write(name)
        self.look(since=before)
        self.press("ret")

    def work(self, command):
        """Run a command in the work desktop, as a program started there would."""
        return self.run(f"systemd-run --user --quiet --pipe --wait --collect sh -c {shlex.quote(command)} 2>&1")

    def game(self, command):
        """Run a command in the gaming account's desktop, as a game would."""
        return self.run(f"{AS_GAMING} systemd-run --user --quiet --pipe --wait --collect sh -c {shlex.quote(command)} 2>&1")

    def log_in_to_gaming(self):
        self.wait("pgrep sddm-greeter")
        self.look()
        self.press("shift+tab", "ctrl+a")
        self.write("gaming")
        self.press("tab")
        self.write(PASSWORD)
        self.press("ret")
        return self.wait("pgrep -u gaming -x plasmashell", 120)

    def unlock(self):
        for _ in range(3):  # a key pressed while the display wakes can be lost
            self.press("ctrl")
            self.look()
            self.press("ctrl+a")
            self.write("valcon")
            self.press("ret")
            if self.wait(f'test "$({LOCKED})" = no', 10):
                self.look()
                return True
        return False


def exercise(vm, check):
    me = Person(vm)
    rc, out = me.run("valcon-gaming status; id gaming; dpkg --print-foreign-architectures; "
                     "cat /etc/apt/sources.list /etc/apt/sources.list.d/*")
    none = (out.startswith("not installed") and "no such user" in out and not re.search("i386|contrib", out)
            and me.run(FILES)[1] == "as 0")
    check("Nothing is added before it is chosen", none, "" if none else out)
    rc, out = me.run(f"echo '{PASSWORD}' | sudo valcon-gaming install")
    check("The live image refuses the add-on", rc != 0 and "Install Valcon on this computer first" in out, out)

    rc, out = me.run(SETUP)
    if rc:
        raise RuntimeError(f"cannot prepare the test: {out[-400:]}")
    if proxy := os.environ.get("APT_PROXY"):
        me.run(f"echo 'Acquire::http::Proxy \"{proxy}\";' | sudo tee /etc/apt/apt.conf.d/99proxy")
    packages, desk = me.run(PACKAGES)[1], me.run(SCREEN)[1]
    broken = []
    for what, (command, undo) in FORBIDDEN.items():
        rc, out = me.work(f"{command} && {undo}")
        if rc or REFUSED.search(out):
            broken.append(f"cannot {what}: {out[-200:]}")
    check("The work account can do all that games may not", not broken, "; ".join(broken))
    offered = me.work(POWER)[1]
    me.work(f"udisksctl mount -b {DRIVE} && echo secret > /media/$USER/CLIENT/client.txt")
    me.run("systemd-run --user --quiet --unit=scan sleep infinity")  # client work that is still running

    me.open("valcon gaming")
    me.window("Valcon Gaming")
    me.write(PASSWORD)
    me.press("tab")
    me.write(PASSWORD)
    me.press("tab", "spc", "tab")
    me.look()
    vm.screenshot("1-add-gaming")
    me.press("spc")
    asked = me.window("Authentication Required")
    vm.screenshot("2-password")
    rc, out = me.run("valcon-gaming status; id gaming; dpkg --print-foreign-architectures")
    check("Adding gaming first asks for the administrator's password",
          asked and out.startswith("not installed") and "no such user" in out and "i386" not in out)
    started = time.time()
    me.write("valcon")
    me.press("ret")
    added = me.wait("grep -q '\"finished\": true' /var/lib/valcon-gaming/state.json", 900)
    check("Gaming installs from its window", added, f"{time.time() - started:.0f} s; {me.run(SIZE)[1]}")
    rc, out = me.run("systemctl --failed --no-legend --plain; dpkg --audit; sudo apt-get check >/dev/null && echo ok")
    check("No failed services or broken packages", out == "ok", out)
    me.press("alt+f4")

    before = me.run(LOCKED)[1]
    me.open("steam")
    shown = me.wait("pgrep sddm-greeter")
    after = me.run(LOCKED)[1]
    check("Choosing Steam locks the work desktop and opens the login screen", shown and (before, after) == ("no", "yes"),
          f"locked before: {before}, after: {after}")
    check("The gaming account logs in", me.log_in_to_gaming())
    asked = me.wait("pgrep -u gaming -x zenity", 120)
    time.sleep(2 * SLOW)
    me.look()
    vm.screenshot("3-gaming-account")
    rc, out = me.run("sudo find /home/gaming/.steam -type f")
    check("Steam asks before it downloads anything", asked and not out, out)

    for folder in ("/home/valcon", "/media/valcon/CLIENT"):
        rc, out = me.game(f"ls {folder}")
        check(f"A game cannot read {folder}", REFUSED.search(out), out)
    me.run(f"sudo umount {DRIVE}")
    for what, (command, _) in FORBIDDEN.items():
        rc, out = me.game(command)
        check(f"A game cannot {what}", REFUSED.search(out), out.split("\n")[0])
    rc, out = me.game("timeout 30 pkexec /usr/bin/valcon-gaming status")
    at_work = me.run(PROMPTS.format("valcon", "org.freedesktop.policykit.exec"))[1]
    at_play = me.run(PROMPTS.format("gaming", "$(pkaction)"), 300)[1]
    check("A game cannot bring up a password prompt", REFUSED.search(out) and at_work and not at_play, at_play or out.split("\n")[0])
    offered, out = offered.replace("\n", " "), me.game(POWER)[1].replace("\n", " ")
    check("A game can put the computer to sleep, but not shut it down while client work is open",
          (offered, out) == ('s "yes" s "yes" s "yes"', 's "no" s "no" s "yes"'), f"work account: {offered}; gaming: {out}")
    rc, out = me.run("nmcli -t -f NAME connection show --active")
    check("The VPN in use is still connected", "office-vpn" in out and "client-vpn" not in out, out.replace("\n", ", "))

    me.run(LEAVE_PROCESS)
    left = me.run("pgrep -u gaming -x sleep")[0] == 0
    me.run(AS_GAMING + "qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logout")
    check("Logging out ends everything in the gaming account", left and me.wait("! pgrep -u gaming"),
          me.run("ps -u gaming -o comm=")[1].replace("\n", ", "))
    back, locked = me.wait(f'test "$({SCREEN})" = {desk}', 30), me.run(LOCKED)[1]
    check("Logging out leads back to the work desktop, still locked", back and locked == "yes", f"locked: {locked}")
    me.look()
    vm.screenshot("4-back-to-work")
    opened = me.unlock()
    check("The password opens it, with the work still running", opened and me.run("systemctl --user is-active scan")[0] == 0)

    # Once more, by the button in the window. This time leave the gaming account open.
    me.open("valcon gaming")
    me.window("Valcon Gaming")
    before = me.run(LOCKED)[1]
    me.press("spc")
    shown, after = me.wait("pgrep sddm-greeter"), me.run(LOCKED)[1]
    check("The window's button locks the work desktop too", shown and (before, after) == ("no", "yes"),
          f"locked before: {before}, after: {after}")
    me.log_in_to_gaming()
    me.wait("pgrep -u gaming -x zenity", 120)
    me.look()
    me.press(f"ctrl+alt+f{desk.removeprefix('tty')}")
    me.wait(f'test "$({SCREEN})" = {desk}', 30)
    if not me.unlock():
        raise RuntimeError("the work desktop did not open again")

    me.press("tab", "spc", "tab", "spc")  # also delete the account; Remove gaming
    me.window("Delete the games?")
    me.press("ret")
    asked = me.window("Authentication Required")
    rc, out = me.run("valcon-gaming status; pgrep -u gaming -xc plasmashell")
    check("Removing it first asks for the administrator's password", asked and out.split() == ["installed", "1"], out)
    me.write("valcon")
    me.press("ret")
    check("Gaming is removed while its account is still open", me.wait("test ! -e /var/lib/valcon-gaming", 600))
    me.look()
    vm.screenshot("5-removed")
    rc, out = me.run("valcon-gaming status; id gaming; dpkg --print-foreign-architectures; " + FILES)
    check("The account, packages, package source and settings are gone",
          re.fullmatch("not installed\n.*no such user\nas 0", out) and me.run(PACKAGES)[1] == packages, out)
    rc, out = me.run("systemctl --user is-active scan && nmcli -t -f NAME connection show --active")
    works = me.work(" && ".join(FORBIDDEN["connect a saved VPN"]))[0] == 0
    check("The client work and the VPNs are untouched", rc == 0 and "office-vpn" in out and works, out.replace("\n", ", "))
    rc, out = me.run("systemctl --failed --no-legend --plain; dpkg --audit; sudo apt-get check >/dev/null && echo ok")
    check("No failed services or broken packages afterwards", out == "ok", out)


def start(vm):
    """Boot to the desktop, with a shell on the serial console."""
    for _ in range(5 if desktop.KVM else 16):
        time.sleep(1)
        vm.key("up")
    for key in ("home", "down", "down", "ret"):
        vm.key(key)
        time.sleep(0.5)
    vm.expect(r"valcon login:", 200 * SLOW)
    vm.serial.sendall(b"valcon\n")
    vm.expect(r"[Pp]assword:", 60 * SLOW)
    vm.serial.sendall(b"valcon\n")
    vm.expect(r"\$ ", 60 * SLOW)
    vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
    time.sleep(2)
    if not Person(vm).wait("pgrep -x plasmashell && ! pgrep -x ksplashqml", 300):
        raise RuntimeError("the desktop did not start")
    time.sleep(10 * SLOW)
    vm.run("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path,
                   default=desktop.TOP / f"output-desktop/valcon-desktop-{desktop.VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=desktop.HERE / "results-gaming")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    with tempfile.NamedTemporaryFile(suffix=".img") as drive:
        drive.truncate(64 << 20)
        vm = desktop.VM(a.iso, a.results, None, memory="12G", extra=[
            "-device", "qemu-xhci", "-drive", f"if=none,id=usb,format=raw,file={drive.name}",
            "-device", "usb-storage,drive=usb,removable=on"])
        try:
            start(vm)
            exercise(vm, check)
        except (TimeoutError, RuntimeError) as e:
            check("Test run completed", False, str(e))
            vm.screenshot("failure")
        finally:
            if vm.proc.poll() is None:
                vm.proc.kill()
            vm.log.close()
    (a.results / "results.json").write_text(json.dumps({"iso": a.iso.name, "accelerator": "kvm" if desktop.KVM else "tcg (no KVM)",
                                                        "checks": checks}, indent=2) + "\n")
    return 0 if all(c["passed"] for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
