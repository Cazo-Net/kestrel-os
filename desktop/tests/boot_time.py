#!/usr/bin/env python3
"""Measure how long the Valcon OS desktop takes to start, and what it uses when idle.

    python3 boot_time.py [--iso FILE] [--runs N] [--cpus 0-1] [--performance]
    python3 boot_time.py --compare OLD.iso     # speed check: is the new image slower?

Boots the ISO's kernel with the options of its first menu entry, plus a serial console to
read the numbers from, and prints one line of JSON per run. The clock is the guest's own
and starts with the kernel, so the boot menu's countdown is not in it. No host disk is
attached. Without KVM the times are many times longer than on a real computer: use them
only to compare two images measured on the same machine.
"""
import argparse, json, os, pathlib, re, subprocess, sys, tempfile, time

import desktop_test

UNITS = {"login screen or session": "sddm.service", "system": "graphical.target"}
USER_UNITS = {"window manager": "plasma-kwin_wayland.service"}


class VM(desktop_test.VM):
    """The test's virtual machine, started straight from the kernel in the ISO."""

    def __init__(self, iso, folder, cpus):
        self.folder, self.iso, self.cpus = folder, iso, cpus
        self.extract("/boot/grub/grub.cfg", "grub.cfg")
        self.entry = re.search(r"linux (?P<kernel>/\S+) (?P<options>.*)\n\s*initrd (?P<initrd>/\S+)",
                               (folder / "grub.cfg").read_text())
        self.extract(self.entry["kernel"], "vmlinuz")
        self.extract(self.entry["initrd"], "initrd.img")
        super().__init__(iso, folder, None)

    def extract(self, name, to):
        subprocess.run(["xorriso", "-osirrox", "on", "-indev", str(self.iso), "-extract", name, str(self.folder / to)],
                       check=True, capture_output=True)

    def command(self, *args):
        command = super().command(*args)
        options = re.sub(r"findiso=\S*", "", self.entry["options"])  # GRUB fills this in
        command += ["-kernel", str(self.folder / "vmlinuz"), "-initrd", str(self.folder / "initrd.img"),
                    "-append", f"{options} valcon.nosetup plymouth.ignore-serial-consoles console=ttyS0,115200 console=tty0"]
        if self.cpus:
            command[command.index("-smp") + 1] = str(len(os.sched_getaffinity(0) & cpu_set(self.cpus)))
            command = ["taskset", "-c", self.cpus, *command]
        return command


def cpu_set(text):
    cpus = set()
    for part in text.split(","):
        low, _, high = part.partition("-")
        cpus |= set(range(int(low), int(high or low) + 1))
    return cpus


def seconds(vm, unit, user=""):
    _, out = vm.run(f"systemctl {user} show -P ActiveEnterTimestampMonotonic {unit}")
    return round(int(out.split()[-1]) / 1e6, 1)


def measure(iso, cpus, performance):
    slow = 1 if desktop_test.KVM else 6
    with tempfile.TemporaryDirectory() as folder:
        vm = VM(iso, pathlib.Path(folder), cpus)
        try:
            vm.expect(r"valcon login:", 200 * slow)
            vm.serial.sendall(b"valcon\n")
            vm.expect(r"[Pp]assword:|\$ ", 60 * slow)
            vm.serial.sendall(b"valcon\n")   # the password of older images; newer ones have none
            vm.expect(r"\$ ", 60 * slow)
            vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
            time.sleep(2)
            # The panel and wallpaper are there once plasmashell answers. systemd's own time for it is
            # missing when a slow virtual machine exceeds the unit's 40 s limit.
            end = time.time() + 300 * slow
            while (ready := vm.run("busctl --user status org.kde.plasmashell >/dev/null 2>&1 && cat /proc/uptime"))[0]:
                if time.time() > end:
                    raise TimeoutError("the desktop did not start")
                time.sleep(1)
            while vm.run("! pgrep -x ksplashqml && systemctl is-system-running | grep -v starting")[0]:
                time.sleep(3)
            result = {name: seconds(vm, unit) for name, unit in UNITS.items()}
            result |= {name: seconds(vm, unit, "--user") for name, unit in USER_UNITS.items()}
            result["desktop"] = float(ready[1].split()[-2])
            _, out = vm.run("systemctl --user show -P ExecMainExitTimestampMonotonic plasma-ksplash.service")
            result["splash gone"] = round(int(out.split()[-1]) / 1e6, 1)
            if performance:
                vm.run("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0; valcon-desktop performance on")
            time.sleep(10 * slow)  # let the session settle
            _, out = vm.run("free -m | awk '/Mem:/{print $3}'")
            result["memory MiB"] = int(out.split()[-1])
            _, out = vm.run("ps -e -o ppid= | grep -vcw 2")
            result["processes"] = int(out.split()[-1])
            _, out = vm.run("systemd-analyze time | head -1")
            result["systemd-analyze"] = out
            _, out = vm.run("systemd-analyze blame --no-pager | head -25")
            result["slowest"] = [line.strip() for line in out.splitlines()]
            _, out = vm.run("systemd-analyze critical-chain --no-pager graphical.target")
            result["chain"] = out.splitlines()
            _, out = vm.run("systemctl list-units --type=service --state=running --no-legend --plain | cut -d' ' -f1")
            result["running services"] = out.split()
            return result
        finally:
            vm.proc.kill()
            vm.proc.wait()
            vm.log.close()


LIMITS = {"login screen or session": 1.10, "desktop": 1.10, "memory MiB": 1.10, "size MB": 1.10}


def compare(old, new, runs, cpus):
    """Start both images in turn, and report what got more than its limit worse."""
    results = {old: [], new: []}
    for _ in range(runs):
        for iso in (new, old):
            results[iso].append(measure(iso, cpus, False) | {"size MB": iso.stat().st_size / 1e6})
            print(f"{iso}: " + ", ".join(f"{k} {results[iso][-1][k]:.0f}" for k in LIMITS), flush=True)
    worse = 0
    for name, limit in LIMITS.items():
        before, after = (sum(r[name] for r in results[iso]) / runs for iso in (old, new))
        bad = after > before * limit
        worse += bad
        print(f"{'SLOWER' if bad else 'ok    '} {name}: {before:.0f} -> {after:.0f} ({after / before - 1:+.0%})")
    return min(worse, 1)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--iso", type=pathlib.Path,
                   default=desktop_test.TOP / f"output-desktop/valcon-desktop-{desktop_test.VERSION}-amd64.iso")
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--cpus", help="host processors to use, such as 0-1; the guest gets as many")
    p.add_argument("--performance", action="store_true", help="turn Performance mode on before measuring memory")
    p.add_argument("--compare", type=pathlib.Path, metavar="OLD.iso",
                   help="start this image too, and fail if the new one is over 10%% worse")
    a = p.parse_args()
    if a.compare:
        return compare(a.compare, a.iso, a.runs, a.cpus)
    for _ in range(a.runs):
        print(json.dumps(measure(a.iso, a.cpus, a.performance)), flush=True)


if __name__ == "__main__":
    sys.exit(main())
