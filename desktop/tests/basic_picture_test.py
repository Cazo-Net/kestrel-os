#!/usr/bin/env python3
"""Start the Valcon OS desktop ISO on graphics cards that have no driver, and check what the user gets.

    python3 basic_picture_test.py [--iso FILE] [--only NAME] [--results DIR]

Each case is a virtual machine of its own, see CASES. They start straight from the ISO's kernel, with a
serial console to ask questions. No host disk is attached.
"""
import argparse, json, pathlib, sys, time

import boot_time, desktop_test

SLOW = 1 if desktop_test.KVM else 6
MARK = "if the screen stays black"
SECOND_CARD = ["-device", "virtio-gpu-pci"]
# Name: does it have UEFI, the kernel's options, more devices, and what the message says, or "" if there is none.
# UEFI and BIOS leave different kinds of pictures behind. 0x344 is the size that GRUB would choose here with BIOS.
CASES = {
    "new-card": (True, "modprobe.blacklist=bochs", [], "This is a virtual machine"),
    "boot-menu": (False, "nomodeset vga=0x344", [], "You started Valcon without this card's driver"),
    # A processor with graphics of its own, next to a card without a driver. First the display is connected to the card.
    "beside": (True, "modprobe.blacklist=bochs video=Virtual-1:d", SECOND_CARD, "This is a virtual machine"),
    "other-way": (True, "modprobe.blacklist=bochs", SECOND_CARD, ""),
}


class VM(boot_time.VM):
    """A machine with QEMU's plain graphics card."""

    def __init__(self, iso, folder, case, firmware):
        self.case, self.firmware = case, firmware
        super().__init__(iso, folder, None)

    def command(self, *args):
        uefi, options, devices, _ = self.case
        command = super().command(*args)
        command[command.index("virtio-vga,xres=1920,yres=1080")] = "VGA,xres=1920,yres=1080,vgamem_mb=32"
        command[command.index("-append") + 1] += f" {options} valcon.nowelcome"
        return command + devices + (["-drive", f"if=pflash,format=raw,readonly=on,file={self.firmware}"] if uefi else [])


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

        message, folder, begin = CASES[name][3], args.results / name, time.time()
        folder.mkdir(parents=True, exist_ok=True)
        vm = VM(args.iso, folder, CASES[name], args.uefi)
        try:
            if name == "boot-menu":
                entry = (folder / "grub.cfg").read_text().split("menuentry ")[-1]
                check("The last entry of the boot menu leaves the drivers out", MARK in entry and " nomodeset" in entry)
            vm.expect(r"valcon login:", 200 * SLOW)
            vm.serial.sendall(b"valcon\n")
            vm.expect(r"\$ ", 60 * SLOW)
            vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
            time.sleep(2)
            status, _ = vm.wait("pgrep -x plasmashell && ! pgrep -x ksplashqml", 300 * SLOW)
            check("The desktop starts", status == 0, f"{time.time() - begin:.0f} s after power on")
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
            else:
                check("It uses the card that has the display and a driver", "--x11-display" not in out and "VGA" in out, out)
            _, out = vm.run("systemctl --failed --no-legend --plain; systemctl --user --failed --no-legend --plain")
            # The splash screen has a fixed limit of 40 s, which QEMU can exceed without KVM.
            failed = [line for line in out.splitlines() if line and (desktop_test.KVM or not line.startswith("plasma-ksplash"))]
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
    report.write_text(json.dumps({"iso": args.iso.name, "accelerator": "kvm" if desktop_test.KVM else "tcg",
                                  "seconds": round(time.time() - started), "checks": checks}, indent=2) + "\n")
    sys.exit(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    main()
