#!/usr/bin/env python3
"""Start the Valcon OS desktop ISO on graphics cards that have no driver, and check what the user gets.

    python3 basic_picture_test.py [--iso FILE] [--only NAME] [--results DIR]

Each case is a virtual machine of its own, see CASES. "start-menu" begins in the start menu, like a user
does. The others start straight from the ISO's kernel, with a serial console to ask questions. No host
disk is attached. Needs tesseract and Pillow.
"""
import argparse, json, pathlib, subprocess, sys, tempfile, time

import boot_time, desktop_test, install_test, vm_test
from desktop_test import KVM

SLOW = 1 if KVM else 6
SECOND_CARD = ["-device", "virtio-gpu-pci"]
# Name: the kernel's options, more devices, and what the message says, or "" if there is none.
CASES = {
    "new-card": ("modprobe.blacklist=bochs", [], "This is a virtual machine"),
    "start-menu": ("", [], "You started Valcon without this card's driver"),
    # A processor with graphics of its own, next to a card without a driver. First the display is connected to the card.
    "beside": ("modprobe.blacklist=bochs video=Virtual-1:d", SECOND_CARD, "This is a virtual machine"),
    "other-way": ("modprobe.blacklist=bochs", SECOND_CARD, ""),
}


class VM(boot_time.VM):
    """A machine with UEFI and QEMU's plain graphics card."""

    def __init__(self, iso, folder, case, firmware):
        self.case, self.firmware = case, firmware
        super().__init__(iso, folder, None)

    def command(self, *args):
        options, devices, _ = self.case
        command = super().command(*args)
        command[command.index("virtio-vga,xres=1920,yres=1080")] = "VGA,xres=1920,yres=1080,vgamem_mb=32"
        command[command.index("-append") + 1] += f" {options} valcon.nowelcome"
        return command + devices + ["-drive", f"if=pflash,format=raw,readonly=on,file={self.firmware}"]

    def begin(self, check):
        self.expect(r"valcon login:", 200 * SLOW)
        self.serial.sendall(b"valcon\n")
        self.expect(r"\$ ", 60 * SLOW)
        self.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)


class FromMenu(vm_test.VM):
    """A machine with BIOS, which leaves another kind of picture behind. Its guest agent answers the questions."""

    def __init__(self, iso, folder):
        self.results, self.layout, self.dir = folder, "us", tempfile.TemporaryDirectory()
        self.sock = pathlib.Path(self.dir.name)
        q, g = self.sock / "qmp", self.sock / "agent"
        self.proc = subprocess.Popen([
            "qemu-system-x86_64", "-m", "4G", "-smp", "4", "-display", "none", "-device", "VGA", "-cdrom", iso, "-boot", "d",
            *(["-accel", "kvm", "-cpu", "host"] if KVM else ["-accel", "tcg,thread=multi", "-cpu", "Nehalem"]),
            "-usb", "-device", "usb-tablet", "-nic", "user,model=virtio-net-pci", "-qmp", f"unix:{q},server=on,wait=off",
            "-device", "virtio-serial", "-chardev", f"socket,path={g},server=on,wait=off,id=ga",
            "-device", "virtserialport,chardev=ga,name=org.qemu.guest_agent.0"])
        self.qmp_file = self.connect(str(q)).makefile("rw")
        self.qmp_file.readline()
        self.qmp("qmp_capabilities")
        self.agent = self.connect(str(g))

    def begin(self, check):
        self.start_menu(8 if KVM else 16)
        for _ in range(5):
            self.key("down")
            time.sleep(1)
        self.screenshot("start-menu")
        self.key("ret")
        self.wait_agent()
        check("The start menu's entry leaves the drivers out", self.sh("grep -w nomodeset /proc/cmdline")[0] == 0)
        install_test.answer_setup(self)

    def run(self, command, timeout=600):
        return self.sh(command, "valcon", timeout)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--iso", type=pathlib.Path,
                        default=desktop_test.TOP / f"output-desktop/valcon-desktop-{desktop_test.VERSION}-amd64.iso")
    parser.add_argument("--only", choices=CASES)
    parser.add_argument("--results", type=pathlib.Path, default=desktop_test.HERE / "results/basic-picture")
    parser.add_argument("--uefi", default="/usr/share/ovmf/OVMF.fd", help="path to an OVMF firmware image")
    args = parser.parse_args()
    checks = []

    def start(name):
        def check(what, ok, detail=""):
            checks.append({"machine": name, "check": what, "passed": bool(ok), "detail": detail})
            print(f"{'PASS' if ok else 'FAIL'} [{name}] {what}" + (f": {detail}" if detail else ""), flush=True)

        message, folder, began = CASES[name][2], args.results / name, time.time()
        folder.mkdir(parents=True, exist_ok=True)
        vm = FromMenu(args.iso, folder) if name == "start-menu" else VM(args.iso, folder, CASES[name], args.uefi)
        try:
            vm.begin(check)
            # The bars start before the loading screen, so its end only counts once the desktop is complete.
            status, _ = vm.wait("systemctl --user is-active plasma-workspace.target && ! pgrep -x ksplashqml", 300 * SLOW)
            check("The desktop starts", status == 0, f"{time.time() - began:.0f} s after power on")
            _, out = vm.run("cat /proc/fb; pgrep -a kwin_wayland; cat /sys/class/graphics/fb0/virtual_size")
            if message:
                vm.wait_for_change(vm.black(), 60 * SLOW)  # until the wallpaper is drawn
                vm.settle(30 * SLOW)
                vm.screenshot("desktop")
                wide, high = out.splitlines()[-1].split(",")
                check("It fills the picture of the firmware", f"--width {wide} --height {high}" in out, f"{wide}x{high}")
                check("It is not black", vm.differ(vm.rows(), vm.black()))
                status, out = vm.wait(f'pgrep -af notify-send | grep -F "{message}"', 60 * SLOW)
                check("A message says why it is slow", status == 0, out[-200:])
                _, out = vm.run("busctl call org.freedesktop.login1 /org/freedesktop/login1 org.freedesktop.login1.Manager CanSuspend")
                check("It doesn't go to sleep, because no driver could turn the screen on again", 's "no"' in out, out[-200:])
            else:
                check("It uses the card that has the display and a driver", "--x11-display" not in out and "VGA" in out, out)
            _, out = vm.run("for of in --system --user; do for unit in $(systemctl $of --failed --plain --no-legend | cut -d' ' -f1); do"
                            " echo $unit $(systemctl $of show -P Result $unit); done; done")
            # Without KVM, QEMU can be too slow for the time limits.
            failed = [line for line in out.splitlines() if line and (KVM or not line.endswith(" timeout"))]
            check("No service failed", not failed, "; ".join(failed))
        except Exception as error:
            check("The test ran to its end", False, repr(error)[:300])
            if vm.proc.poll() is None:
                vm.screenshot("failed")
        finally:
            vm.proc.kill()
            vm.proc.wait()
            for part in ("vmlinuz", "initrd.img", "grub.cfg", "serial.log"):
                (folder / part).unlink(missing_ok=True)

    started = time.time()
    for name in [args.only] if args.only else CASES:
        start(name)
    report = args.results / f"report{'-' + args.only if args.only else ''}.json"
    report.write_text(json.dumps({"iso": args.iso.name, "accelerator": "kvm" if KVM else "tcg",
                                  "seconds": round(time.time() - started), "checks": checks}, indent=2) + "\n")
    sys.exit(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    main()
