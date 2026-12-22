#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and check the welcome tour in it.

The serial console entry of the boot menu keeps the tour closed. So after that is checked,
the test hides the option and logs in again, which is a normal first login. It goes through
the tour with the keyboard. Results go to tests/results/welcome/.
"""
import argparse, json, pathlib, time

from desktop_test import KVM, TOP, VERSION, VM, HERE

SLOW = 1 if KVM else 6
SESSION = ("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE "
           "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus")
TOUR = "pgrep -f '^/usr/bin/python3 .*/valcon-welcome'"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results/welcome")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    vm, password = VM(a.iso, a.results, None), ""

    def wait(command, timeout):
        end = time.time() + timeout * SLOW
        while vm.run(command)[0]:
            if time.time() > end:
                return False
            time.sleep(2)
        return True

    def desktop():
        return wait("pgrep -x plasmashell && pgrep -x kwin_wayland && ! pgrep -x ksplashqml", 300)

    def log_in_again():
        """At the login screen, because the live system logs in by itself only once."""
        vm.run("sudo systemctl restart sddm; sleep 5")
        wait("pgrep sddm-greeter", 60)
        time.sleep(8 * SLOW)
        for k in (*password, "ret"):
            vm.key(k)
            time.sleep(0.3)
        return desktop()

    def press(*names, wait=2):
        vm.key(*names)
        time.sleep(wait * SLOW)

    try:
        for _ in range(5 if KVM else 16):
            time.sleep(1)
            vm.key("up")  # any key stops the countdown, once the menu is there
        for k in ("home", "down", "down", "down", "ret"):  # the serial console entry
            vm.key(k)
            time.sleep(0.5)
        vm.expect(r"valcon login:", 200 * SLOW)
        vm.serial.sendall(b"valcon\n")
        if b"assword" in vm.expect(r"[Pp]assword:|\$ ", 60 * SLOW)[0]:
            password = "valcon"  # images with the installer have none
            vm.serial.sendall(password.encode() + b"\n")
            vm.expect(r"\$ ", 60 * SLOW)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        check("The desktop starts", desktop())
        time.sleep(10 * SLOW)
        check("The tour stays closed with valcon.nowelcome", vm.run(f"{TOUR} || test -e ~/.local/state/valcon/welcome-seen")[0] == 1)

        vm.run("sed 's/ valcon.nowelcome//' /proc/cmdline > /tmp/cmdline; sudo mount --bind /tmp/cmdline /proc/cmdline")
        check("The tour opens by itself at the first login",
              log_in_again() and wait(f"{TOUR} && test -e ~/.local/state/valcon/welcome-seen", 60))
        vm.run(SESSION)
        time.sleep(8 * SLOW)
        vm.screenshot("1-welcome")
        press("ret")
        vm.screenshot("2-themes")
        # From the Next button, Tab goes round to the chosen theme. The arrows choose another.
        press("tab")
        press("right", wait=1)
        chosen = wait("valcon-desktop theme | grep '^\\* arctic'", 30)
        check("Choosing a theme changes the desktop", chosen, vm.run("valcon-desktop theme | grep '^\\*'")[1])
        time.sleep(6 * SLOW)
        vm.screenshot("3-theme-changed")
        for name in ("4-shortcuts", "5-apps"):
            press("ret")
            vm.screenshot(name)
        press("tab")  # to the first Open button
        press("spc")
        opened = wait("pgrep -f '^/usr/bin/python3 .*/valcon-customize'", 30)
        check("Open starts Valcon Customize, and the tour stays", opened and vm.run(TOUR)[0] == 0)
        time.sleep(4 * SLOW)
        vm.run("pkill -f valcon-customize")
        time.sleep(2 * SLOW)
        press("ret")
        vm.screenshot("6-ready")
        press("ret")
        check("The last button closes the tour", wait(f"! {TOUR}", 10))
        check("The tour does not come back at the next login", log_in_again() and not time.sleep(15 * SLOW) and vm.run(TOUR)[0] == 1)
        press("meta_l", wait=4)
        for k in "tour":
            press(k, wait=0.1)
        time.sleep(4 * SLOW)
        press("ret", wait=8)
        check("Typing \"tour\" in the launcher opens it again", vm.run(TOUR)[0] == 0)
        vm.screenshot("7-from-the-launcher")
        press("esc")
        check("Escape closes it", wait(f"! {TOUR}", 10))
        rc, out = vm.run("journalctl --user -b --no-pager -o cat | grep -A8 -E 'valcon-welcome.*(Error|Traceback)|^Traceback'")
        check("No errors from the tour", rc == 1, out[:300])
        vm.serial.sendall(b"sudo systemctl poweroff\n")
        vm.proc.wait(90 * SLOW)
    except Exception as e:
        check("Test run completed", False, repr(e))
        if vm.proc.poll() is None:
            vm.screenshot("failure")
    finally:
        vm.proc.kill()
        (a.results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    return 0 if all(c["passed"] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
