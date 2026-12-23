#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU, add gaming, use its account, and remove it again.

It works as a person would: from the applications menu, by keyboard, with the passwords typed
where they are asked for. What a game may not do is tried in the gaming account's own desktop.
The work account does the same things first, to show that they work where they are allowed.

The live image keeps changes in memory, so the virtual machine gets 12 GB. Valve can't be reached
from it, to see what happens then. After that, a script stands in for Steam. Games and real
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

# Make the live session behave like an installed system: a disk boot with enough room, where
# administrators type their password (the live user has none, so it gets one here), and where the
# welcome tour greets new accounts. The screen may not dim or lock by itself, so that a lock is the
# add-on's doing. KDE's password store may not ask for a password of its own when a VPN is used.
# Then save two VPNs, connect one of them, and prepare the USB drive.
SETUP = """(set -e
echo valcon:valcon | sudo chpasswd
sed 's/boot=live/boot=disk/; s/ valcon.nowelcome//' /proc/cmdline > /tmp/cmdline
sudo mount --bind /tmp/cmdline /proc/cmdline
sudo mount -o remount,size=10G /run/live/overlay
sudo rm /usr/share/polkit-1/rules.d/sudo_on_live.rules
systemd-run --user --quiet kde-inhibit --power --screenSaver sleep infinity
kwriteconfig6 --file kwalletrc --group Wallet --key Enabled false
for vpn in office client; do
    sudo nmcli connection add type wireguard con-name $vpn-vpn ifname $vpn autoconnect no \
        ipv4.method manual ipv4.addresses 10.99.${#vpn}.$((n += 2))/32 ipv6.method disabled \
        wireguard.private-key $(head -c 32 /dev/urandom | base64)
done
sudo nmcli connection up office-vpn
echo 127.0.0.1 repo.steampowered.com | sudo tee -a /etc/hosts >/dev/null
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
LOGIN = "pgrep sddm-greeter"
WORKING = "pgrep -f '[v]alcon-gaming --progress'"  # the window's tool is adding or removing
# Succeeds while the work desktop has a window with this title.
WINDOW = "busctl --user call org.kde.KWin /WindowsRunner org.kde.krunner1 Match s {0} | grep -qF {0}"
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
# Stands in for Steam: it opens a window with a process that has the name of Steam's browser, and ends when told to.
STEAM = r"""sudo mv /usr/games/steam /usr/games/steam.real
sudo tee /usr/games/steam >/dev/null <<'EOF'
#!/bin/sh
cp /usr/bin/python3 /tmp/steam && cp /usr/bin/python3 /tmp/steamwebhelper
mkdir -p ~/.steam
/tmp/steam -c 'import time; time.sleep(1e6)' & echo $! > ~/.steam/steam.pid
/tmp/steamwebhelper -c '
from PySide6.QtWidgets import QApplication, QLabel
app = QApplication(["steam"]); label = QLabel("A stand-in for Steam"); label.setWindowTitle("Steam"); label.resize(900, 600); label.show(); app.exec()'
kill $!
EOF
sudo chmod 755 /usr/games/steam
sudo -H -u gaming sh -c 'mkdir -p ~/.local/state/valcon ~/.steam/debian-installation; touch ~/.local/state/valcon/steam-ready ~/.steam/debian-installation/steam.sh'"""
# Stands in for a game: Steam keeps a helper with this name and these options above each one.
GAME = AS_GAMING + """sh -c 'printf "#!/bin/sh\\nsleep 1000\\n" > /home/gaming/reaper; chmod 755 /home/gaming/reaper
systemd-run --user --quiet --collect --unit=game /home/gaming/reaper SteamLaunch AppId=10'"""
# What keeps the screen on, and if background work waits.
HELD = (AS_GAMING + "busctl --user call org.kde.Solid.PowerManagement.PolicyAgent /org/kde/Solid/PowerManagement/PolicyAgent "
        "org.kde.Solid.PowerManagement.PolicyAgent ListInhibitions; " + AS_GAMING + "systemctl --user is-active valcon-quiet.service")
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

    def look(self, since=None):
        """Wait until the display differs from an earlier picture, or from black, and then stands still."""
        self.vm.wait_for_change(since or self.vm.black(), 10 * SLOW)
        self.vm.settle(10 * SLOW)

    def window(self, title, account=""):
        """Wait until the work desktop shows a window with this title. account is AS_GAMING for the other desktop."""
        found = self.wait(account + WINDOW.format(shlex.quote(title)))
        self.look()
        return found

    def open(self, name, shown):
        """Open something from the applications menu. The command shown succeeds once it is there."""
        for _ in range(2):
            before = self.vm.rows()
            self.press("meta_l")
            self.look(since=before)
            before = self.vm.rows()
            self.write(name)
            self.look(since=before)
            self.press("ret")
            if self.wait(shown, 30):
                return
            self.press("esc", "esc")
        raise RuntimeError(f"{name} did not open")

    def gaming_account(self):
        """Open the window for the separate account, which is behind a button in Valcon Gaming."""
        self.run("systemd-run --user --quiet --collect python3 -I /usr/lib/valcon-gaming/window.py")
        self.window("Valcon Gaming")

    def work(self, command):
        """Run a command in the work desktop, as a program started there would."""
        return self.run(f"systemd-run --user --quiet --pipe --wait --collect sh -c {shlex.quote(command)} 2>&1")

    def game(self, command):
        """Run a command in the gaming account's desktop, as a game would."""
        return self.run(f"{AS_GAMING} systemd-run --user --quiet --pipe --wait --collect sh -c {shlex.quote(command)} 2>&1")

    def log_in_to_gaming(self):
        self.wait(LOGIN)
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


class VM(desktop.VM):
    """The test's virtual machine, with a USB drive."""

    def __init__(self, drive, *args, **options):
        self.drive = drive
        super().__init__(*args, **options)

    def command(self, *args):
        return super().command(*args) + [
            "-device", "qemu-xhci", "-drive", f"if=none,id=usb,format=raw,file={self.drive}",
            "-device", "usb-storage,drive=usb,removable=on"]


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
    me.look()
    me.press("esc")  # the desktop may show that it found the USB drive
    broken = []
    for what, (command, undo) in FORBIDDEN.items():
        rc, out = me.work(f"{command} && {undo}")
        if rc or REFUSED.search(out):
            broken.append(f"cannot {what}: {out[-200:]}")
    check("The work account can do all that games may not", not broken, "; ".join(broken))
    offered = me.work(POWER)[1]
    me.work(f"udisksctl mount -b {DRIVE} && echo secret > /media/$USER/CLIENT/client.txt")
    me.run("systemd-run --user --quiet --unit=scan sleep infinity")  # client work that is still running

    me.open("graphics", WINDOW.format("Graphics"))
    me.look()
    vm.screenshot("1-graphics")
    me.press("alt+f4")

    me.open("steam", WINDOW.format("'Valcon Gaming'"))
    me.look()
    vm.screenshot("2-steam")
    me.press("alt+f4")

    me.gaming_account()
    vm.screenshot("2-gaming")
    before = vm.rows()
    me.press("spc")  # Add gaming
    me.look(since=before)
    me.write(PASSWORD)
    me.press("tab")
    me.write(PASSWORD)
    me.look()
    vm.screenshot("3-choose-a-password")
    me.press("ret")
    asked = me.window("Authentication Required")
    vm.screenshot("4-administrator")
    rc, out = me.run("valcon-gaming status; id gaming; dpkg --print-foreign-architectures")
    check("Adding gaming first asks for the administrator's password",
          asked and out.startswith("not installed") and "no such user" in out and "i386" not in out)
    started = time.time()
    me.write("valcon")
    me.press("ret")
    me.wait(f"pgrep -x dpkg || ! {WORKING}", 300)
    vm.screenshot("5-progress")
    me.wait(f"! {WORKING}", 900)
    added = me.run("grep '\"finished\": true' /var/lib/valcon-gaming/state.json")[0] == 0
    check("Gaming installs from its window", added, f"{time.time() - started:.0f} s; {me.run(SIZE)[1]}")
    rc, out = me.run("systemctl --failed --no-legend --plain; dpkg --audit; sudo apt-get check >/dev/null && echo ok")
    check("No failed services or broken packages", out == "ok", out)
    me.look()
    vm.screenshot("6-ready")
    me.press("alt+f4")

    before = me.run(LOCKED)[1]
    me.open("gaming mode", LOGIN)
    after = me.run(LOCKED)[1]
    check("Choosing the gaming mode locks the work desktop and opens the login screen", (before, after) == ("no", "yes"),
          f"locked before: {before}, after: {after}")
    check("The gaming account logs in", me.log_in_to_gaming())
    home = me.window("Valcon Gaming", AS_GAMING)
    vm.screenshot("7-gaming-home")
    rc, out = me.run("sudo find /home/gaming/.steam /home/gaming/.local/share/Steam -type f 2>/dev/null")
    check("The gaming home opens, and nothing comes from Valve before it is chosen", home and not out, out)
    me.run("systemd-run --user --quiet --unit=fetched sh -c 'F=\"pgrep -u gaming -f [v]alcon-gaming.--progress.fetch\"; "
           "until $F; do sleep .1; done; while $F; do sleep .5; done; touch /tmp/fetched'")
    me.press("spc")  # Get Steam
    tried = me.wait("test -e /tmp/fetched", 120)
    me.look()
    vm.screenshot("8-valve-not-reached")
    rc, out = me.run("sudo ls /home/gaming/.local/state/valcon/steam-ready")
    check("Steam is not called ready when Valve can't be reached", tried and rc != 0 and me.window("Valcon Gaming", AS_GAMING), out)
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

    # Steam opens, and ends.
    me.run(STEAM)
    me.run(AS_GAMING + "pkill -f valcon-gaming/window.py")
    me.run(AS_GAMING + r"systemctl --user start 'app-valcon\x2dgaming@autostart.service'")  # as the login does
    me.window("Valcon Gaming", AS_GAMING)
    me.press("spc")
    opened, gone = me.window("Steam", AS_GAMING), me.wait("! pgrep -u gaming -f valcon-gaming/window.py", 30)
    vm.screenshot("9-steam-stand-in")
    check("The gaming home makes room when Steam's window comes", opened and gone)
    me.run(GAME)
    held = me.wait(f"({HELD}) | grep -q 'A game is running'", 20)
    rc, out = me.run(HELD)
    refused = me.run("sudo journalctl _UID=$(id -u gaming) | grep powerprofilesctl | grep 'Not Authorized'")[1]
    check("While a game runs, the screen stays on and background work waits", held and "\nactive" in out and not refused, refused or out)
    me.run(AS_GAMING + "systemctl --user stop game")
    check("That ends with the game", me.wait(f"! ({HELD}) | grep -q 'A game is running'", 20) and "\ninactive" in me.run(HELD)[1])
    me.run("sudo pkill -u gaming -x steamwebhelper")
    check("It comes back when Steam ends", me.window("Valcon Gaming", AS_GAMING))
    me.run("sudo mv /usr/games/steam.real /usr/games/steam")

    me.run(LEAVE_PROCESS)
    left = me.run("pgrep -u gaming -x sleep")[0] == 0
    me.run(AS_GAMING + "qdbus6 org.kde.Shutdown /Shutdown org.kde.Shutdown.logout")
    check("Logging out ends everything in the gaming account", left and me.wait("! pgrep -u gaming"),
          me.run("ps -u gaming -o comm=")[1].replace("\n", ", "))
    back, locked = me.wait(f'test "$({SCREEN})" = {desk}', 30), me.run(LOCKED)[1]
    check("Logging out leads back to the work desktop, still locked", back and locked == "yes", f"locked: {locked}")
    me.look()
    vm.screenshot("10-back-to-work")
    opened = me.unlock()
    check("The password opens it, with the work still running", opened and me.run("systemctl --user is-active scan")[0] == 0)

    # Once more, by the button in the window. This time leave the gaming account open.
    me.gaming_account()
    before = me.run(LOCKED)[1]
    me.press("spc")
    shown, after = me.wait(LOGIN), me.run(LOCKED)[1]
    check("The window's button locks the work desktop too", shown and (before, after) == ("no", "yes"),
          f"locked before: {before}, after: {after}")
    me.log_in_to_gaming()
    me.window("Valcon Gaming", AS_GAMING)
    me.press(f"ctrl+alt+f{desk.removeprefix('tty')}")
    me.wait(f'test "$({SCREEN})" = {desk}', 30)
    if not me.unlock():
        raise RuntimeError("the work desktop did not open again")

    before = vm.rows()
    me.press("tab", "tab", "spc")  # Remove gaming
    me.look(since=before)
    me.press("shift+tab", "spc", "tab")  # also delete the games
    me.look()
    vm.screenshot("11-remove")
    me.press("spc")
    asked = me.window("Authentication Required")
    rc, out = me.run("valcon-gaming status; pgrep -u gaming -xc plasmashell")
    check("Removing it first asks for the administrator's password", asked and out.split() == ["installed", "1"], out)
    me.write("valcon")
    me.press("ret")
    me.wait(f"! {WORKING}", 600)
    check("Gaming is removed while its account is still open", me.run("test -e /var/lib/valcon-gaming")[0] == 1)
    me.look()
    vm.screenshot("12-removed")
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
    vm.serial_console()
    vm.expect(r"valcon login:", 200 * SLOW)
    vm.serial.sendall(b"valcon\n")
    vm.expect(r"\$ ", 60 * SLOW)
    vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
    time.sleep(2)
    if not Person(vm).wait(desktop.DESKTOP_READY, 300):
        raise RuntimeError("the desktop did not start")
    Person(vm).look()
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
        vm = VM(drive.name, a.iso, a.results, None, memory="12G")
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
