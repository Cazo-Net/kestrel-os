#!/usr/bin/env python3
"""Start a ready-made virtual machine for the first time, the way its owner does.

QEMU stands in for VMware and VirtualBox: it uses the disk from the finished download, and
the same kinds of disk and network devices as the machine's settings. The graphics are
QEMU's own, because Linux's driver for VMware's graphics doesn't work with QEMU's copy of
them. It can't show that those programs accept the settings either; for VirtualBox,
VBoxManage imports the file first, where it is installed. No real disk is attached. Needs
tesseract and Pillow.
Results go to tests/results/vm-<machine>/.
"""
import argparse, json, pathlib, shutil, subprocess, sys, time

from PIL import Image, ImageStat

from desktop_test import KVM, TOP, VERSION
from install_test import SLOW, VM as InstallVM, wait_desktop

PASSWORD = "Kestrel-flies-42"
DEVICES = {
    "vmware": ["-device", "pvscsi,id=s", "-device", "scsi-hd,drive=d,bus=s.0", "-nic", "user,model=e1000-82545em"],
    "virtualbox": ["-device", "ich9-ahci,id=s", "-device", "ide-hd,drive=d,bus=s.0", "-nic", "user,model=e1000"],
}


class VM(InstallVM):
    def __init__(self, machine, disk, work, results):
        self.results, self.layout = results, "us"
        self.sock = work / "sock"
        shutil.rmtree(self.sock, ignore_errors=True)
        self.sock.mkdir()
        q, g = self.sock / "qmp", self.sock / "agent"
        self.proc = subprocess.Popen([
            "qemu-system-x86_64", "-m", "4G", "-smp", "4", "-display", "none",
            "-device", "virtio-vga,xres=1280,yres=800",
            *(["-accel", "kvm", "-cpu", "host"] if KVM else ["-accel", "tcg,thread=multi", "-cpu", "Nehalem"]),
            "-drive", f"file={disk},if=none,id=d,cache=unsafe", *DEVICES[machine],
            "-audiodev", "none,id=a", "-device", "intel-hda", "-device", "hda-output,audiodev=a", "-usb", "-device", "usb-tablet",
            "-qmp", f"unix:{q},server=on,wait=off", "-device", "virtio-serial",
            "-chardev", f"socket,path={g},server=on,wait=off,id=ga",
            "-device", "virtserialport,chardev=ga,name=org.qemu.guest_agent.0"])
        self.qmp_file = self.connect(str(q)).makefile("rw")
        self.qmp_file.readline()
        self.qmp("qmp_capabilities")
        self.agent = self.connect(str(g))


def unpack(machine, package, work):
    """The disk inside the download."""
    if machine == "vmware":
        subprocess.run(["unzip", "-q", package, "-d", work], check=True)
        return work / "Valcon/Valcon.vmdk"
    if shutil.which("VBoxManage"):
        subprocess.run(["VBoxManage", "import", package, "--vsys", "0", "--basefolder", work,
                        "--options", "importtovdi"], check=True)
        disk, = work.rglob("*.vdi")
        return disk
    subprocess.run(["tar", "-xf", package, "-C", work], check=True)
    # Machines write to the packed disk only after an import.
    subprocess.run(["qemu-img", "convert", "-O", "vdi", work / "valcon-disk.vmdk", work / "disk.vdi"], check=True)
    return work / "disk.vdi"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("machine", choices=DEVICES)
    p.add_argument("--file", type=pathlib.Path, help="default: the one in output-desktop/")
    p.add_argument("--work", type=pathlib.Path, required=True, help="new folder for the virtual disk")
    a = p.parse_args()
    package = a.file or TOP / f"output-desktop/valcon-{VERSION}-{a.machine}.{'zip' if a.machine == 'vmware' else 'ova'}"
    results = pathlib.Path(__file__).resolve().parent / f"results/vm-{a.machine}"
    results.mkdir(parents=True, exist_ok=True)
    a.work.mkdir(parents=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    def drawn(timeout=120):
        """Wait for the desktop's wallpaper. The display is black until then."""
        end, shot = time.time() + timeout * SLOW, str(vm.sock / "eyes.png")
        while time.time() < end:
            vm.qmp("screendump", filename=shot, format="png")
            if ImageStat.Stat(Image.open(shot).convert("L")).mean[0] > 10:
                return True
            time.sleep(2)
        return False

    def log_in(number):
        for _ in range(100 * SLOW):
            if vm.sh("pgrep -f sddm-greeter")[0] == 0:
                break
            time.sleep(2)
        vm.wait_text("Valcon OS", timeout=60)
        time.sleep(3 * SLOW)
        vm.screenshot(f"{number}-login")
        vm.type(PASSWORD)
        vm.key("ret")
        ok = wait_desktop(vm, "valcon") and drawn()
        time.sleep(10 * SLOW)
        vm.screenshot(f"{number + 1}-desktop")
        return ok

    disk = unpack(a.machine, package, a.work)
    started = time.time()
    vm = VM(a.machine, disk, a.work, results)
    try:
        vm.wait_agent()
        vm.wait_text("Welcome to Valcon", timeout=120)
        check("The first start asks for a password", True, f"{time.time() - started:.0f} s after power on")
        vm.screenshot("1-first-start")
        check("Nobody can log in before that", vm.sh("passwd -S valcon")[1].split()[1] == "L")

        vm.type("short")
        vm.key("tab")
        vm.type("short")
        vm.key("ret")
        vm.wait_text("needs at least 8", timeout=20)
        check("A short password is refused", True)
        # The error put the cursor back in the first password field. The time zone is before it.
        vm.key("ctrl", "a")
        vm.key("shift", "tab")
        vm.type("kuala")
        time.sleep(1 * SLOW)
        vm.screenshot("2-time-zone")
        vm.key("down")
        vm.key("ret")
        time.sleep(1 * SLOW)
        vm.key("tab")
        vm.key("ctrl", "a")
        vm.type(PASSWORD)
        vm.key("tab")
        vm.key("ctrl", "a")
        vm.type(PASSWORD)
        vm.screenshot("3-filled-in")
        vm.key("ret")

        check("The owner logs in with the new password", log_in(4))
        check("The time zone is the chosen one", vm.sh("date +%Z%z; readlink /etc/localtime")[1].endswith("Asia/Kuala_Lumpur"))
        rc, left = vm.sh("ls -d /usr/share/valcon/first-start /etc/sudoers.d/valcon-first-start /etc/sddm.conf.d/90-* "
                         "/usr/share/wayland-sessions/valcon-* /etc/calamares /usr/lib/live 2>/dev/null")
        check("The first start and the installer are gone", not left, left)
        check("Administration needs the password", vm.sh("sudo -n true", user="valcon")[0] != 0
              and vm.sh(f"echo {PASSWORD} | sudo -S -p '' id -u", user="valcon")[1].endswith("0"))
        rc, out = vm.sh("nmcli -g STATE general; ping -c1 -W5 10.0.2.2 >/dev/null && echo reachable")
        check("The network works", "connected" in out and "reachable" in out, out.replace("\n", " "))
        check("Updates write the boot menu to this disk",
              vm.sh("debconf-show grub-pc | grep install_devices:")[1].endswith("/dev/sda") and
              vm.sh("findmnt -no SOURCE /")[1] == "/dev/sda1", vm.sh("findmnt -no SOURCE,SIZE /")[1])
        rc, failed = vm.sh("systemctl --failed --plain --no-legend")
        check("No service failed", not failed, failed)
        rc, out = vm.sh("ss -Hltun | grep -v '127\\.0\\.0\\.\\|\\[::1\\]'")
        check("Nothing listens on the network, apart from address setup", all(":68 " in l or ":546 " in l or ":5353 " in l
              for l in out.splitlines()), out)
        rc, first = vm.sh("cat /etc/machine-id; lspci -k | grep -A3 VGA; cat /sys/class/drm/*/modes | head -1; systemd-detect-virt")
        (results / "system.txt").write_text(first + "\n")

        vm.sh("echo kept > ~/kept.txt; sync", user="valcon")
        vm.sh("systemctl reboot")
        time.sleep(10 * SLOW)
        vm.wait_agent()
        check("It starts again and asks for the password", log_in(6))
        check("Files are still there after a restart", vm.sh("cat ~/kept.txt", user="valcon")[1] == "kept")
        vm.sh("systemctl poweroff")
        vm.proc.wait(timeout=90 * SLOW)
        check("It shuts down", True)
    except Exception as error:
        check("The test ran to the end", False, repr(error))
        if vm.proc.poll() is None:
            vm.screenshot("failed")
    finally:
        if vm.proc.poll() is None:
            vm.proc.kill()
    (results / "results.json").write_text(json.dumps(
        {"file": package.name, "kvm": KVM, "seconds": round(time.time() - started), "checks": checks}, indent=2) + "\n")
    sys.exit(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    main()
