#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU, add gaming, use its account, and remove it again.

The live image keeps changes in memory, so the virtual machine gets 12 GB. Games and real
graphics are not tested: QEMU has no graphics card to run them on. APT_PROXY is an optional
HTTP proxy for the guest's package downloads; the host is 10.0.2.2 there.
"""
import argparse
import json
import os
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import desktop_test as desktop


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path,
                   default=desktop.TOP / f"output-desktop/valcon-desktop-{desktop.VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=desktop.HERE / "results-gaming")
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
            time.sleep(5)
        return False

    vm = desktop.VM(a.iso, a.results, None, memory="12G")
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
        rc, out = vm.run("valcon-gaming status; dpkg --print-foreign-architectures; ls /usr/games/steam")
        check("Nothing is added before it is chosen", out.startswith("not installed") and "i386" not in out, out)
        rc, out = vm.run("echo 'correct horse' | sudo valcon-gaming install")
        check("The live image refuses the add-on", rc != 0 and "Install Valcon on this computer first" in out)
        vm.run("(kstart -- valcon-gaming window >/dev/null 2>&1 &)")
        wait_for("pgrep -f valcon-gaming/window.py", 30 * slow)
        time.sleep(8 * slow)
        vm.screenshot("1-window-live")
        vm.run("pkill -f valcon-gaming/window.py")

        if proxy := os.environ.get("APT_PROXY"):
            vm.run(f"echo 'Acquire::http::Proxy \"{proxy}\";' | sudo tee /etc/apt/apt.conf.d/99proxy")
        # Hide the live image from the tool, so that its window offers the install it gives on an
        # installed system. Then use the window as a person would.
        vm.run("sed s/boot=live/boot=disk/ /proc/cmdline > /tmp/cmdline; sudo mount --bind /tmp/cmdline /proc/cmdline")
        started = time.time()
        vm.key("shift")
        vm.run("(kstart -- valcon-gaming window >/dev/null 2>&1 &)")
        wait_for("pgrep -f valcon-gaming/window.py", 30 * slow)
        time.sleep(8 * slow)
        password = (*"correct", "spc", *"horse")
        for k in (*password, "tab", *password, "tab", "spc", "tab"):
            vm.key(k)
            time.sleep(0.3)
        time.sleep(2 * slow)
        vm.screenshot("2-window-filled")
        vm.key("spc")
        time.sleep(6 * slow)
        vm.screenshot("3-permission")
        for k in (*"valcon", "ret"):
            vm.key(k)
            time.sleep(0.3)
        time.sleep(10 * slow)
        vm.screenshot("4-installing")
        ok = wait_for("test \"$(valcon-gaming status)\" = installed", 900 * slow)
        rc, out = vm.run("valcon-gaming status")
        check("Gaming installs from its window", ok, f"{time.time() - started:.0f} s" if ok else out)
        time.sleep(2 * slow)
        vm.screenshot("5-installed")
        vm.run("pkill -f valcon-gaming/window.py")
        rc, out = vm.run("systemctl --failed --no-legend --plain; dpkg --audit; sudo apt-get check >/dev/null && echo ok")
        check("No failed services or broken packages", out == "ok", out)

        vm.key("shift")
        vm.run("(kstart -- valcon-gaming window >/dev/null 2>&1 &)")
        wait_for("pgrep -f valcon-gaming/window.py", 30 * slow)
        time.sleep(8 * slow)
        vm.screenshot("6-window-installed")
        vm.run("pkill -f valcon-gaming/window.py")
        # Go to the login screen the way the Steam menu entry does, and log in as gaming.
        rc, out = vm.run("(kstart -- valcon-gaming play >/dev/null 2>&1 &)")
        check("Steam's menu entry opens the login screen", wait_for("pgrep sddm-greeter", 60 * slow))
        time.sleep(8 * slow)
        vm.screenshot("7-login")
        rc, out = vm.run("loginctl show-session $(loginctl | awk '/valcon.*seat0/{print $1; exit}') -p LockedHint")
        check("The work session is locked", "LockedHint=yes" in out, out)
        vm.key("shift", "tab")
        time.sleep(1)
        vm.key("ctrl", "a")
        for k in (*"gaming", "tab", *"correct", "spc", *"horse", "ret"):
            vm.key(k)
            time.sleep(0.3)
        check("The gaming account logs in", wait_for("pgrep -u gaming -x plasmashell", 120 * slow))
        # Steam asks before it downloads anything.
        check("Steam's own question opens", wait_for("pgrep -u gaming -x zenity", 120 * slow))
        time.sleep(10 * slow)
        vm.screenshot("8-gaming")
        rc, out = vm.run("sudo runuser -u gaming -- ls /home/valcon; pgrep -xc plasmashell")
        check("The gaming account cannot read the work files", "Permission denied" in out, out)
        check("The work session is still open", out.endswith("2"), out)

        rc, out = vm.run("sudo valcon-gaming remove --delete-games", 600 * slow)
        check("Gaming is removed while in use", rc == 0, "" if rc == 0 else out[-600:])
        rc, out = vm.run("valcon-gaming status; dpkg --print-foreign-architectures; ls -d /home/gaming /usr/games/steam 2>&1;"
                         " ls /etc/apt/sources.list.d; pgrep -u valcon -x plasmashell >/dev/null && echo desktop-running")
        check("Nothing is left behind", out.startswith("not installed") and "i386" not in out and "valcon-gaming" not in out
              and out.count("No such file") == 2, out.replace("\n", "; "))
        check("The work desktop survived", "desktop-running" in out)
        vm.screenshot("9-after-removal")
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
