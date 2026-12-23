#!/usr/bin/env python3
"""Start the image for an external SSD on a computer that has a system of its own, and look after that system.

QEMU is the computer. It has UEFI with Secure Boot, a disk with a stand-in for Windows, and a clock
that shows local time, as Windows keeps it. The SSD is on USB. Both disks are files in --work; no
real disk is attached. Needs tesseract, Pillow, ovmf, ntfs-3g and dosfstools.
Results go to tests/results/ssd/.
"""
import argparse
import datetime
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import time

from desktop_test import KVM, TOP, VERSION
from install_test import SLOW, wait_desktop
from vm_test import SCREEN, VM

USER, PASSWORD = "robin", "zy-1"  # short: the owner may choose any
OVMF = "/usr/share/OVMF/OVMF_{}_4M"
OWN = "/dev/nvme0n1"  # the computer's own disk, as Valcon sees it


class Computer(VM):
    button_area = .5, .7, .9, .92  # the setup's button, in its window

    def __init__(self, work, results):
        self.results, self.layout = results, "us"
        self.sock = work / "sock"
        shutil.rmtree(self.sock, ignore_errors=True)
        self.sock.mkdir()
        q, g = self.sock / "qmp", self.sock / "agent"
        self.proc = subprocess.Popen([
            "qemu-system-x86_64", "-m", "4G", "-smp", "4", "-display", "none", "-machine", "q35,smm=on",
            *(["-accel", "kvm", "-cpu", "host"] if KVM else ["-accel", "tcg,thread=multi", "-cpu", "Nehalem"]),
            "-global", "driver=cfi.pflash01,property=secure,value=on",
            "-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={OVMF.format('CODE')}.secboot.fd",
            "-drive", f"if=pflash,format=raw,unit=1,file={work}/firmware",
            "-rtc", f"base={datetime.datetime.now() + datetime.timedelta(hours=8):%Y-%m-%dT%H:%M:%S}",
            "-device", f"virtio-vga,xres={SCREEN[0]},yres={SCREEN[1]}", "-nic", "user,model=e1000e", "-device", "qemu-xhci",
            "-drive", f"file={work}/ssd,if=none,id=ssd,format=raw,cache=unsafe", "-device", "usb-storage,drive=ssd,bootindex=1",
            "-drive", f"file={work}/own,if=none,id=own,format=raw,cache=unsafe", "-device", "nvme,drive=own,serial=own,bootindex=2",
            "-device", "usb-tablet", "-device", "virtio-serial", "-chardev", f"socket,path={g},server=on,wait=off,id=ga",
            "-device", "virtserialport,chardev=ga,name=org.qemu.guest_agent.0", "-qmp", f"unix:{q},server=on,wait=off"])
        self.qmp_file = self.connect(str(q)).makefile("rw")
        self.qmp_file.readline()
        self.qmp("qmp_capabilities")
        self.agent = self.connect(str(g))


def make_own_disk(path):
    """A disk as Windows lays it out: a boot loader, and a file system with files."""
    with path.open("wb") as file:
        file.truncate(2 << 30)
    subprocess.run(["sfdisk", "-q", "--label", "gpt", path], check=True, text=True,
                   input="start=1MiB, size=100MiB, type=uefi\ntype=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name=Windows\n")
    for start, size, make in ((1, 100, ["mkfs.vfat"]), (101, 1946, ["mkntfs", "-q", "-F", "-L", "Windows"])):
        part = path.with_name("part")
        with part.open("wb") as file:
            file.truncate(size << 20)
        subprocess.run([*make, part], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(["dd", f"if={part}", f"of={path}", "bs=1M", f"seek={start}", "conv=notrunc,sparse", "status=none"], check=True)
        part.unlink()


def checksum(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--file", type=pathlib.Path, default=TOP / f"output-desktop/valcon-{VERSION}-ssd.img.xz")
    p.add_argument("--work", type=pathlib.Path, required=True, help="new folder for the virtual disks")
    a = p.parse_args()
    results = pathlib.Path(__file__).resolve().parent / "results/ssd"
    results.mkdir(parents=True, exist_ok=True)
    a.work.mkdir(parents=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    def log_in(number):
        for _ in range(100 * SLOW):
            if pc.sh("pgrep -f sddm-greeter")[0] == 0:
                break
            time.sleep(2)
        pc.wait_text("Password", timeout=60)  # until then the animation of the startup plays
        time.sleep(3 * SLOW)
        pc.type(PASSWORD)
        pc.key("ret")
        ok = wait_desktop(pc, USER)
        time.sleep(10 * SLOW)
        pc.screenshot(f"{number}-desktop")
        return ok

    def first_start():
        """Answer the questions of the setup, see vm_test.py for all its checks."""
        pc.key("tab")
        pc.key("tab")
        pc.key("ctrl", "a")
        pc.type("kuala")
        time.sleep(1 * SLOW)
        pc.key("down")
        pc.key("ret")
        time.sleep(1 * SLOW)
        pc.press("Next")
        pc.wait_text("Make your account", timeout=30)
        pc.type("Robin Tester")
        for _ in range(2):
            pc.key("tab")
        pc.type(PASSWORD)
        pc.key("tab")
        pc.type(PASSWORD)
        pc.key("ret")
        pc.wait_text("Last choices", timeout=30)
        time.sleep(1 * SLOW)
        pc.press("Encrypt the disk")  # it is off unless turned on
        pc.press("Set up encrypted backup")  # it is chosen already, so this leaves it out
        pc.press("Play games on this computer")
        time.sleep(1 * SLOW)
        pc.screenshot("1-setup")
        pc.press("Set up Valcon")
        text, _ = pc.wait_text("Valcon is yours", "did not work", timeout=900)
        time.sleep(2 * SLOW)  # the button takes a key a moment after it is drawn
        pc.key("ret")
        return text == "Valcon is yours"

    def boot_list():
        """The systems that the computer can start, without those that its firmware finds by itself."""
        entries = pc.sh("efibootmgr")[1].splitlines()
        return sorted(e for e in entries if e.startswith("Boot0") and any(n in e.lower() for n in ("valcon", "debian", "shim", "grub")))

    def clock():
        """How far the computer's clock is from the local time that Windows expects."""
        shown = pc.sh("cat /sys/class/rtc/rtc0/date /sys/class/rtc/rtc0/time")[1].replace("\n", " ")
        local = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(hours=8)
        return abs((datetime.datetime.fromisoformat(shown) - local).total_seconds()), shown

    with (a.work / "ssd").open("wb") as file:
        subprocess.run(["xz", "-dc", "-T0", a.file], stdout=file, check=True)
        file.truncate(64 << 30)  # a real SSD is bigger than the image
    make_own_disk(a.work / "own")
    before = checksum(a.work / "own")
    shutil.copy(OVMF.format("VARS") + ".ms.fd", a.work / "firmware")
    started = time.time()
    pc = Computer(a.work, results)
    try:
        pc.wait_agent()
        pc.wait_text("Welcome to Valcon", timeout=120)
        check("It starts from USB and opens the setup", True, f"{time.time() - started:.0f} s after power on")
        check("Secure Boot is on", "SecureBoot enabled" in pc.sh("mokutil --sb-state")[1])
        check("The setup finishes", first_start())
        check("The owner logs in with the new password", log_in(2))
        pc.sh("pkill -f /usr/bin/valcon-welcome")  # the tour comes first
        opened = pc.wait_text("Adds Steam and the right driver", timeout=120)
        pc.screenshot("3-gaming")
        check("Valcon Gaming opens after the first login, because games were chosen in the setup", opened)
        pc.sh("pkill -f valcon-gaming/window.py")

        size = int(pc.sh("findmnt -bno SIZE /")[1])
        check("The system fills the SSD", size > 55 << 30, f"{size / 2**30:.1f} GB of 64")
        disk = pc.sh("lsblk -nrso NAME,TYPE $(findmnt -nvo SOURCE /) | awk '$2 == \"disk\" {print \"/dev/\" $1}'")[1]
        cipher = pc.sh(f"cryptsetup luksDump {disk}3 | grep cipher:")[1]
        check("The SSD is encrypted", "aes-xts-plain64" in cipher and "null" not in cipher, cipher)
        # The whole disk comes last: udev reads the partitions again after that, and they are gone for a moment.
        rc, out = pc.sh(f"lsblk -no NAME,RO {OWN}; mount {OWN}p2 /mnt && touch /mnt/new; written=$?; "
                        f"for d in {OWN}p2 {OWN}; do dd if=/dev/zero of=$d count=1 conv=nocreat; done; sleep 2; udevadm settle; exit $written")
        check("Not even an administrator can write to the computer's own disk", out.count("Operation not permitted") +
              out.count("Read-only file system") >= 2 and rc != 0, out)
        rc, out = pc.sh(f"umount /mnt; udisksctl mount -b {OWN}p2 -o ro && udisksctl unmount -b {OWN}p2")
        check("Its files can still be read, such as by Move from Windows", rc == 0, out)
        rc, out = pc.sh(f"udisksctl info -b {OWN}p2 | grep HintIgnore; udisksctl info -b {disk}2 | grep HintIgnore")
        check("The desktop does not offer that disk, but it does offer what is on USB", out.split() == ["HintIgnore:", "true", "HintIgnore:", "false"],
              " ".join(out.split()))
        check("The boot menu lists only Valcon", pc.sh("grep -c windows -i /boot/grub/grub.cfg")[1] == "0")
        off, shown = clock()
        check("The computer's clock still shows local time", off < 120, shown)
        rc, out = pc.sh("date +%z; date +%s")
        zone, seconds = out.split()
        check("Valcon shows the right time", zone == "+0800" and abs(int(seconds) - time.time()) < 120, zone)

        # What an update of the boot loader does.
        rc, out = pc.sh("export DEBIAN_FRONTEND=noninteractive; dpkg-reconfigure grub-efi-amd64 && dpkg --configure --pending && "
                        "dpkg-reconfigure shim-signed && ls /boot/efi/EFI/BOOT")
        check("An update of the boot loader leaves the computer's boot list alone", rc == 0 and "fbx64.efi" not in out.lower(), out[-400:])
        rc, failed = pc.sh("systemctl --failed --plain --no-legend")
        check("No service failed", not failed, failed)
        rc, out = pc.sh("pgrep -xc systemd-udevd")
        check("The early start's device manager is gone", out == "1", out)
        pc.sh("echo kept > ~/kept.txt; sync", user=USER)
        rc, out = pc.sh("valcon-undo save test && touch /etc/changed-later && valcon-undo back")
        check("Undo keeps the system as it is", rc == 0, out)
        # Off and on again, because QEMU without KVM now and then crashes while this machine restarts.
        pc.sh("(sleep 1; systemctl poweroff) >/dev/null 2>&1 &")
        pc.proc.wait(timeout=90 * SLOW)
        pc = Computer(a.work, results)
        pc.wait_text("Enter the passphrase for this disk", timeout=180)
        pc.screenshot("4-disk-password")
        pc.type(PASSWORD)
        pc.key("ret")
        pc.wait_agent()
        check("It starts again, asks for the disk's password and then for the owner's", log_in(5))
        check("Files are still there after a restart", pc.sh("cat ~/kept.txt", user=USER)[1] == "kept")
        rc, out = pc.sh("cat /var/lib/valcon-undo/last.json; ls /etc/changed-later")
        check("Undo took the system back", rc != 0 and '"ok": true' in out and '"problems": []' in out, out)
        off, shown = clock()
        check("The clock is still right after a restart", off < 120, shown)
        check("The computer's boot list has nothing from Valcon", not boot_list(), " / ".join(boot_list()))
        pc.sh("(sleep 1; systemctl poweroff) >/dev/null 2>&1 &")
        pc.proc.wait(timeout=90 * SLOW)
        check("The computer's own disk is the same as before, byte for byte", checksum(a.work / "own") == before)
    except Exception as error:
        check("The test ran to the end", False, repr(error))
        if pc.proc.poll() is None:
            pc.screenshot("failed")
    finally:
        if pc.proc.poll() is None:
            pc.proc.kill()
    (results / "results.json").write_text(json.dumps(
        {"file": a.file.name, "kvm": KVM, "seconds": round(time.time() - started), "checks": checks}, indent=2) + "\n")
    sys.exit(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    main()
