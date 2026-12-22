#!/usr/bin/env python3
"""Crash, freeze and overfill the desktop ISO in QEMU, and check that it recovers.

Everything happens inside the virtual machine. Results go to tests/results/rescue/.
"""
import argparse, json, pathlib, time

from desktop_test import KVM, TOP, VERSION, VM, HERE

SLOW = 1 if KVM else 6
SESSION = ("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE XDG_MENU_PREFIX=plasma- "
           "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus")
PARTS = ["crash", "memory", "lock"]
# Takes memory until it is ended, faster than anything can be moved out of the way.
HOG = """import os
block = os.urandom(1 << 20)
kept = []
while True:
    kept.append(bytearray(block))
"""
# Asks the window manager for something every half second and writes down the longest wait.
PROBE = """import subprocess, sys, time
worst, end = 0, time.monotonic() + float(sys.argv[1])
while time.monotonic() < end:
    began = time.monotonic()
    subprocess.run(["qdbus6", "org.kde.KWin", "/KWin", "org.kde.KWin.currentDesktop"], stdout=subprocess.DEVNULL)
    worst = max(worst, time.monotonic() - began)
    open("/tmp/worst", "w").write(f"{worst:.1f}")
    time.sleep(.5)
open("/tmp/probe-done", "w")
"""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results/rescue")
    p.add_argument("--only", nargs="+", choices=PARTS, default=PARTS, help="repeat only these parts and keep the other results")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    vm, started = VM(a.iso, a.results, None), time.time()

    def pid(name):
        return vm.run(f"pgrep -x {name} | head -1")[1]

    def write(path, text):
        vm.run(f"cat > {path} << 'END'\n{text}END")

    def comes_back(name, before, timeout=60):
        rc, _ = vm.wait(f"p=$(pgrep -x {name} | head -1); [ -n \"$p\" ] && [ \"$p\" != {before} ]", timeout * SLOW)
        return rc == 0

    def service_returns(name, scope):
        before = vm.run(f"systemctl {scope} show -P MainPID {name}")[1]
        vm.run(f"sudo kill -SEGV {before}")
        rc, now = vm.wait(f"p=$(systemctl {scope} show -P MainPID {name}); echo $p; [ $p != 0 ] && [ $p != {before} ] && systemctl {scope} -q is-active {name}", 30 * SLOW)
        return rc == 0, f"process {before}, then {now}"

    def press_until_seen(*names, timeout=60):
        """Press a shortcut and wait until its window is drawn, not only started."""
        middle = dict(left=600, top=300, right=1300, bottom=750)
        vm.settle(20 * SLOW, **middle)
        before = vm.rows(**middle)
        vm.key(*names)
        seen = vm.wait_for_change(before, timeout * SLOW, **middle)
        vm.settle(20 * SLOW, **middle)
        return seen

    def drawn():
        """Whether the whole desktop is on the display, which is black while it starts."""
        end = time.time() + 60 * SLOW
        while sum(not any(row) for row in vm.rows(right=300)) > 50:
            if time.time() > end:
                return False
            time.sleep(1)
        return True

    def told(what, timeout=60):
        """Whether the message about an app is waiting for an answer."""
        return vm.wait(f"pgrep -af notify-send | grep -F '{what}'", timeout * SLOW)

    try:
        for _ in range(5 if KVM else 16):
            time.sleep(1)
            vm.key("up")
        time.sleep(1)
        for k in ("home", "down", "down", "ret"):
            vm.key(k)
            time.sleep(0.5)
        vm.expect(r"valcon login:", 200 * SLOW)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"[Pp]assword:", 60 * SLOW)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * SLOW)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        rc, _ = vm.wait("pgrep -x plasmashell && pgrep -x kwin_wayland && ! pgrep -x ksplashqml", 300 * SLOW)
        check("Plasma session starts", rc == 0, f"{time.time() - started:.0f} s after power on")
        vm.run(SESSION)
        drawn()
        # The screen would lock during the test, after five minutes without a key press.
        vm.run("kwriteconfig6 --file kscreenlockerrc --group Daemon --key Autolock false; "
               "busctl --user call org.kde.screensaver /ScreenSaver org.kde.screensaver configure")
        vm.settle(30 * SLOW)

        rc, out = vm.run("cat /sys/kernel/mm/lru_gen/min_ttl_ms; for f in /sys/fs/cgroup/user.slice/memory.min "
                         "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/session.slice/memory.min; do cat $f; done")
        check("Memory protection is on at every level", out.split() == ["1000", "314572800", "314572800"], " ".join(out.split()))
        rc, out = vm.run("for n in kwin_wayland plasmashell; do cat /proc/$(pgrep -x $n | head -1)/oom_score_adj; done")
        check("The desktop goes after the apps when memory runs out", out.split() == ["100", "100"], " ".join(out.split()))

        # Parts of the desktop and the system.
        if "crash" in a.only:
            check("Network comes back after a crash", *service_returns("NetworkManager", ""))
            rc, out = vm.wait("ping -c1 -W5 10.0.2.2 | grep ' 0% packet loss'", 30 * SLOW)
            check("The network works after that", rc == 0)
            for name in ("pipewire", "wireplumber"):
                check(f"Sound comes back after a crash of {name}", *service_returns(name, "--user"))
            before = pid("plasmashell")
            vm.run(f"kill -SEGV {before}")
            back = comes_back("plasmashell", before)
            time.sleep(SLOW)   # until the picture of the old one is gone
            check("The bar comes back after a crash", back and drawn())

            vm.run("kstart --application valcon-editor")
            vm.wait("pgrep -x valcon-editor", 30 * SLOW)
            vm.settle(20 * SLOW)
            vm.screenshot("0-before")
            editor, before = pid("valcon-editor"), pid("kwin_wayland")
            vm.run(f"kill -SEGV {before}")
            back = comes_back("kwin_wayland", before)
            back = back and drawn()
            vm.settle(30 * SLOW)
            check("The window manager comes back and the editor stays open", back and pid("valcon-editor") == editor, f"editor {editor}")
            vm.screenshot("1-after-window-manager-crash")

            # A frozen app.
            vm.run(f"kill -STOP {editor}")
            seen = press_until_seen("meta_l", "shift", "q")
            vm.screenshot("2-frozen-app")
            vm.key("ret")   # what a hasty press takes
            rc2, _ = vm.wait("! pgrep -f 'valcon-rescue close'", 20 * SLOW)
            check("Meta+Shift+Q asks, and Enter keeps the app open", seen and rc2 == 0 and pid("valcon-editor") == editor)
            press_until_seen("meta_l", "shift", "q")
            vm.key("tab")
            time.sleep(1)
            vm.key("spc")
            rc, _ = vm.wait("! pgrep -x valcon-editor", 20 * SLOW)
            check("The frozen app is closed", rc == 0)
            time.sleep(SLOW)
            vm.settle(20 * SLOW)
            vm.screenshot("3-closed")
            vm.key("ret")
            rc, _ = vm.wait("pgrep -x valcon-editor", 60 * SLOW)
            check("It opens again from the same window", rc == 0 and pid("valcon-editor") != editor)
            rc, out = vm.run("pgrep -af notify-send")
            check("Closing it on purpose is not called a crash", "Valcon Editor" not in out, out)

            # A crashed app.
            vm.run("sleep 2; pkill -SEGV -x valcon-editor")
            rc, out = told("Valcon Editor crashed")
            vm.settle(20 * SLOW)
            vm.screenshot("4-crash-message")
            check("A crash is explained in one sentence", rc == 0, out)

        # An app that fills the memory, with Valcon's compressed memory and then without.
        if "memory" in a.only:
            write("/tmp/hog.py", HOG)
            write("/tmp/probe.py", PROBE)
            write("/tmp/hog.desktop", "[Desktop Entry]\nType=Application\nName=Memory Hog\nExec=python3 /tmp/hog.py\n")
            vm.run("mkdir -p ~/.local/share/applications; cp /tmp/hog.desktop ~/.local/share/applications/; kbuildsycoca6 2>/dev/null")
            for swap in (True, False):
                if swap:
                    rc, out = vm.run("tail -n +2 /proc/swaps")
                else:
                    rc, out = vm.run("sudo swapoff -a; tail -n +2 /proc/swaps")
                check("Compressed memory is " + ("on" if swap else "off for the second round"), ("zram" in out) if swap else not out, " ".join(out.split()))
                vm.run("rm -f /tmp/probe-done /run/user/1000/valcon-rescue/*.told; pkill notify-send")
                kwin, bar = pid("kwin_wayland"), pid("plasmashell")
                vm.run(f"systemd-run --user -q --slice=session.slice python3 /tmp/probe.py {40 * SLOW}")
                began = time.time()
                vm.run("kstart --application hog", 120 * SLOW)
                vm.wait("pgrep -f /tmp/hog.py", 30 * SLOW)
                rc, _ = vm.wait("! pgrep -f /tmp/hog.py", 120 * SLOW)
                took = time.time() - began
                vm.wait("[ -e /tmp/probe-done ]", 60 * SLOW)
                worst = vm.run("cat /tmp/worst")[1]
                how = "with compressed memory" if swap else "without it"
                check(f"An app that fills the memory is ended, {how}", rc == 0 and pid("kwin_wayland") == kwin and pid("plasmashell") == bar,
                      f"after {took:.0f} s, the desktop's longest pause was {worst} s")
                rc, out = told("Memory Hog was closed")
                check(f"The reason is given, {how}", rc == 0 and "memory" in out, out)
                vm.settle(20 * SLOW)
                vm.screenshot(f"5-memory-{'swap' if swap else 'plain'}")

        # A crash behind the lock screen must not open the session.
        if "lock" in a.only:
            locked = "busctl --user call org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver GetActive | grep true"
            vm.run("busctl --user call org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver Lock")
            rc, _ = vm.wait(locked, 30 * SLOW)
            check("The screen locks", rc == 0)
            vm.settle(20 * SLOW)
            before = pid("kwin_wayland")
            vm.run(f"kill -SEGV {before}")
            back = comes_back("kwin_wayland", before)
            rc, _ = vm.wait(locked, 30 * SLOW)
            time.sleep(3 * SLOW)
            vm.settle(20 * SLOW)
            vm.screenshot("6-still-locked")
            check("The screen stays locked after a crash", back and rc == 0)

        rc, out = vm.run("sudo ls -A /var/lib/systemd/coredump; ls -d ~/core* /core* 2>/dev/null")
        check("No copy of a crashed app's memory is kept", not out, out)
    except (TimeoutError, RuntimeError) as e:
        check("Test run completed", False, str(e))
        try:
            vm.screenshot("failure")
        except Exception:
            pass
    finally:
        if vm.proc.poll() is None:
            vm.proc.kill()
        vm.log.close()

    saved = a.results / "results.json"
    if a.only != PARTS and saved.exists():
        new = {c["check"] for c in checks}
        old = json.loads(saved.read_text())
        if old["iso_size"] != a.iso.stat().st_size:
            raise SystemExit("the other results are from another image, so run all parts")
        checks = [c for c in old["checks"] if c["check"] not in new] + checks
    saved.write_text(json.dumps({
        "iso": a.iso.name, "iso_size": a.iso.stat().st_size, "version": VERSION, "accelerator": "kvm" if KVM else "tcg (no KVM)",
        "seconds": round(time.time() - started), "checks": checks}, indent=2) + "\n")
    failed = [c for c in checks if not c["passed"]]
    print(f"{len(checks) - len(failed)} of {len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
