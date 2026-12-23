#!/usr/bin/env python3
"""Go through the first-start setup of the live system in QEMU: try it with a password, then install.

Reads the screen with OCR, and types and clicks like a person. The target disk is a new file in
--work, and nothing is installed on it. Needs tesseract and Pillow. Results go to
tests/results/setup/.
"""
import argparse, json, os, pathlib, subprocess, sys, time

from desktop_test import KVM, TOP, VERSION
from install_test import SLOW, VM, wait_desktop

PASSWORD = "zy-1"  # short: the owner may choose any


class SetupVM(VM):
    button_area = .5, .7, .77, .9  # in the setup's window

    def click(self, x, y):
        super().click(x, y)
        # A button under the pointer has a colour that OCR can't read.
        self.qmp("input-send-event", events=[{"type": "abs", "data": {"axis": n, "value": 32767}} for n in "xy"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--work", type=pathlib.Path, required=True, help="folder for the virtual disk")
    p.add_argument("--only", choices=("try", "install"))
    a = p.parse_args()
    a.firmware, a.cpus = "bios", min(4, os.cpu_count() or 1)
    results = pathlib.Path(__file__).resolve().parent / "results/setup"
    results.mkdir(parents=True, exist_ok=True)
    a.work.mkdir(parents=True, exist_ok=True)
    a.disk = a.work / "disk.qcow2"
    a.disk.unlink(missing_ok=True)
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(a.disk), "30G"], check=True)
    checks, started = [], time.time()

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    def region(vm, name):
        """German, and a time zone that is not the usual one for it."""
        vm.wait_agent()
        vm.wait_text("Welcome to Valcon", timeout=200)
        check(f"{name}: the setup opens before the desktop", vm.sh("pgrep -x plasmashell")[0] != 0)
        time.sleep(2 * SLOW)
        vm.type("D")  # one letter: slow typing starts the search again
        time.sleep(2 * SLOW)
        vm.key("tab")
        vm.key("tab")
        vm.key("ctrl", "a")
        vm.layout = "de"
        vm.type("vienna")
        time.sleep(2 * SLOW)
        vm.key("down")
        vm.key("ret")
        time.sleep(1 * SLOW)
        vm.screenshot(f"{name}-1-region")
        vm.press("Next")
        vm.wait_text("or try it first", timeout=30)

    vm = None
    try:
        if a.only != "install":
            vm = SetupVM(a, results, a.iso)
            region(vm, "try")
            vm.press("Try Valcon without installing")
            vm.press("Lock this session with a password")
            vm.key("tab")
            vm.type(PASSWORD)
            vm.key("tab")
            vm.type(PASSWORD)
            time.sleep(1 * SLOW)
            vm.screenshot("try-2-choice")
            vm.press("Continue")
            check("try: the desktop opens without a second login", wait_desktop(vm, "valcon"))
            time.sleep(10 * SLOW)
            vm.screenshot("try-3-desktop")
            rc, out = vm.sh("tr '\\0' '\\n' < /proc/$(pgrep -x plasmashell | head -1)/environ | grep -E '^(LANG|XDG_CURRENT_DESKTOP|XDG_SESSION_DESKTOP)='; "
                            "readlink /etc/localtime; cat /etc/xdg/kxkbrc")
            check("try: language, time zone and keyboard are the chosen ones", "LANG=de_DE.UTF-8" in out and "Europe/Vienna" in out
                  and "LayoutList=de" in out, out.replace("\n", " "))
            hashed = vm.sh("getent shadow valcon")[1].split(":")[1]
            locks = vm.sh("cat /etc/xdg/kscreenlockerrc")[1]
            check("try: the session has the password and locks", hashed.startswith("$") and "Autolock=false" not in locks, locks.replace("\n", " "))
            rc, left = vm.sh("ls /etc/sudoers.d/valcon-setup /etc/sddm.conf.d/90-* /usr/share/wayland-sessions/valcon-* 2>/dev/null; "
                             "systemctl --failed --plain --no-legend")
            check("try: the setup is gone and no service failed", not left, left)
            vm.sh("(sleep 1; systemctl poweroff) >/dev/null 2>&1 &")
            vm.proc.wait(120 * SLOW)

        if a.only != "try":
            vm = SetupVM(a, results, a.iso)
            region(vm, "install")
            vm.press("Continue")
            vm.button_area = VM.button_area
            check("install: the desktop opens", wait_desktop(vm, "valcon"))
            vm.wait_text("ready for Valcon", timeout=200)  # the hardware check
            vm.key("ret")
            vm.wait_text("Weiter", "Next", timeout=200)
            check("install: the installer opens by itself", True)
            vm.screenshot("install-2-installer")
            check("install: the welcome tour stays away", vm.sh("pgrep -f valcon-welcome")[0] != 0)
            vm.forward("Region")
            time.sleep(3 * SLOW)
            vm.screenshot("install-3-location")
            check("install: the time zone is chosen already", vm.find("Vienna") or vm.find("Wien"))
            vm.forward("Tastaturmodell")
            time.sleep(3 * SLOW)
            vm.screenshot("install-4-keyboard")
            vm.forward("Festplatte")
            rc, out = vm.sh("cat ~/.config/kxkbrc", user="valcon")
            check("install: the keyboard is still the chosen one", "LayoutList=de" in out, out.replace("\n", " "))
            vm.sh("(sleep 1; systemctl poweroff) >/dev/null 2>&1 &")
            vm.proc.wait(120 * SLOW)
    except Exception as error:
        check("The test ran to the end", False, repr(error))
        if vm and vm.proc.poll() is None:
            vm.screenshot("failed")
    finally:
        if vm and vm.proc.poll() is None:
            vm.proc.kill()
    (results / "results.json").write_text(json.dumps(
        {"iso": a.iso.name, "kvm": KVM, "seconds": round(time.time() - started), "checks": checks}, indent=2) + "\n")
    sys.exit(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    main()
