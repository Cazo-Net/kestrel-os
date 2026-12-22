#!/usr/bin/env python3
"""Test the encrypted storage on a Valcon USB stick in QEMU.

The stick is a file in --work, attached as a USB drive. A second virtual disk stands for
the computer's own disk. It holds a trap: an unencrypted partition named "persistence",
which live-boot by itself would use. No real disk is attached. The test starts Valcon
several times the way a person does, by typing at the start screen, and checks the system
through the QEMU guest agent. Needs tesseract and Pillow, see install_test.py.

  python3 storage_test.py --work /tmp/vm [--newer other-build.iso] [--only first,open]
"""
import argparse, hashlib, json, os, pathlib, shutil, subprocess, sys, time

from desktop_test import KVM, TOP, VERSION
from install_test import HEIGHT, SLOW, WIDTH, VM as InstallVM, answer_setup, wait_desktop

GIB = 1 << 30
OFFSET = 8 * GIB
FIRST, SECOND = "open sesame 77 birds", "Zebra-yard 1789"
PROMPT = "passphrase of your Valcon storage"


class VM(InstallVM):
    def __init__(self, a, results, firmware="bios"):
        self.results, self.layout = results, "us"
        self.sock = a.work / "sock"
        shutil.rmtree(self.sock, ignore_errors=True)
        self.sock.mkdir()
        q, g = self.sock / "qmp", self.sock / "agent"
        cmd = ["qemu-system-x86_64", "-m", "4G", "-smp", str(a.cpus), "-display", "none", "-no-reboot",
               "-device", f"virtio-vga,xres={WIDTH},yres={HEIGHT}", "-device", "virtio-tablet-pci",
               "-nic", "user,model=virtio-net-pci", "-qmp", f"unix:{q},server=on,wait=off",
               "-device", "virtio-serial", "-chardev", f"socket,path={g},server=on,wait=off,id=ga",
               "-device", "virtserialport,chardev=ga,name=org.qemu.guest_agent.0",
               "-device", "qemu-xhci", "-drive", f"file={a.stick},if=none,id=stick,format=raw,cache=unsafe",
               "-device", "usb-storage,drive=stick,removable=on,bootindex=1",
               "-drive", f"file={a.disk},if=virtio,format=raw,cache=unsafe"]
        cmd += ["-accel", "kvm", "-cpu", "host"] if KVM else ["-accel", "tcg,thread=multi", "-cpu", "Nehalem"]
        if firmware == "secureboot":
            nvram = a.work / "vars.fd"
            shutil.copy("/usr/share/OVMF/OVMF_VARS_4M.ms.fd", nvram)
            cmd += ["-machine", "q35,smm=on", "-global", "driver=cfi.pflash01,property=secure,value=on",
                    "-drive", "if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.secboot.fd",
                    "-drive", f"if=pflash,format=raw,unit=1,file={nvram}"]
        self.proc = subprocess.Popen(cmd)
        self.qmp_file = self.connect(str(q)).makefile("rw")
        self.qmp_file.readline()
        self.qmp("qmp_capabilities")
        self.agent = self.connect(str(g))

    def menu(self, entry=0):
        """Choose in the start menu. Its first entry starts by itself."""
        if not entry:
            return
        self.start_menu(15 if KVM else 40)
        self.wait_text("Install Valcon OS", timeout=60)
        self.screenshot("0-start-menu")
        for k in (*["down"] * entry, "ret"):
            self.key(k)
            time.sleep(0.5)

    def off(self):
        self.agent.sendall(b'{"execute":"guest-shutdown"}\n')
        self.proc.wait(90 * SLOW)

    def valcon(self, *command, lines=()):
        text = "".join(l + "\\n" for l in lines)
        return self.sh(f"printf '{text}' | valcon-storage {' '.join(command)}")


def digest(path, length):
    """Checksum of the start of a file, reading only what is really in it."""
    h, left = hashlib.sha256(), length
    with open(path, "rb") as f:
        while left and (data := f.read(min(1 << 24, left))):
            h.update(data)
            left -= len(data)
    return h.hexdigest()


def write_image(iso, stick, size=None):
    """What a tool that writes images does: copy it to the start, leave the rest alone."""
    if size:
        with open(stick, "wb") as f:
            f.truncate(size)
    subprocess.run(["dd", f"if={iso}", f"of={stick}", "bs=4M", "conv=notrunc,sparse" if size else "conv=notrunc", "status=none"], check=True)


def make_trap(disk):
    """The computer's own disk, with a partition that live-boot would take for its storage."""
    part = disk.with_suffix(".part")
    folder = disk.with_suffix(".files")
    (folder / "evil").mkdir(parents=True, exist_ok=True)
    (folder / "persistence.conf").write_text("/etc/trap source=evil\n")
    part.unlink(missing_ok=True)
    subprocess.run(["mke2fs", "-q", "-t", "ext4", "-L", "persistence", "-d", str(folder), str(part), "200M"], check=True)
    disk.write_bytes(b"")
    os.truncate(disk, 20 * GIB)  # large enough for the installer to offer it
    subprocess.run(["sfdisk", "-q", str(disk)], input="label: gpt\nstart=2048, size=200M, name=persistence\n", text=True, check=True)
    subprocess.run(["dd", f"if={part}", f"of={disk}", "bs=1M", "seek=1", "conv=notrunc", "status=none"], check=True)


def locked(vm):
    return "true" in vm.sh("busctl --user call org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver GetActive", user="valcon")[1]


def unlocks(vm, password):
    """Lock the screen, check that a wrong password keeps it locked, and unlock it."""
    vm.sh("loginctl lock-sessions")
    time.sleep(10 * SLOW)
    vm.key("shift")
    time.sleep(3 * SLOW)
    vm.type("not this one\n")
    time.sleep(10 * SLOW)
    if not locked(vm):
        return False
    for _ in range(3):  # the field can lose the first keys while it is still being drawn
        vm.key("ctrl", "a")
        vm.type(password + "\n")
        time.sleep(10 * SLOW)
        if not locked(vm):
            return True
        vm.screenshot("failure-locked")
    return False


# The stages. Each is one start of the computer and leaves the stick for the next.

def no_tour(vm):
    """Close the welcome tour, which opens over other windows in a new home folder."""
    vm.sh("mkdir -p ~/.local/state/valcon; touch ~/.local/state/valcon/welcome-seen; pkill -f [/]usr/bin/valcon-welcome", user="valcon")


def first(vm, a, check):
    """A new stick: nothing is asked, nothing is kept. Set the storage up in the window."""
    vm.menu()
    vm.wait_agent()
    answer_setup(vm, "vienna")
    check("A stick without storage asks no passphrase, and starts after the setup", wait_desktop(vm, "valcon"))
    rc, out = vm.sh("ls -d /etc/trap; ls /run/live/persistence")
    check("A partition named persistence on the computer's own disk is ignored", "evil" not in out and "/etc/trap\n" not in out + "\n", out)
    rc, out = vm.sh("cat /etc/apt/apt.conf.d/20auto-upgrades")
    check("Without storage, no updates are installed into memory", rc != 0)
    now = json.loads(vm.sh("valcon-storage status --json")[1])
    check("The stick is recognized", now["state"] == "none", json.dumps(now))
    vm.sh("echo from-the-first-session > ~/before.txt", user="valcon")
    vm.sh("printf '[connection]\\nid=test-net\\ntype=dummy\\ninterface-name=dummy7\\nautoconnect=false\\n' > /etc/NetworkManager/system-connections/t.nmconnection;"
          "chmod 600 /etc/NetworkManager/system-connections/t.nmconnection")
    rc, out = vm.valcon("create", "--stdin", lines=["too short"])
    check("A short passphrase is refused", rc != 0 and "at least 12" in out, out)
    rc, out = vm.valcon("create", "--stdin", lines=["P@ssw0rd2026"])
    check("A long passphrase that is easy to guess is refused", rc != 0 and "easy to guess" in out, out)
    no_tour(vm)
    vm.sh("WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE setsid -f valcon-storage-window >/tmp/window.log 2>&1", user="valcon")
    vm.wait_text("Keep your files on this USB stick", timeout=60)
    time.sleep(3 * SLOW)
    vm.screenshot("1-set-up")
    vm.type(FIRST)
    vm.key("tab")
    vm.type(FIRST)
    vm.key("tab")
    vm.key("spc")
    time.sleep(2 * SLOW)
    vm.screenshot("2-filled-in")
    vm.key("tab")
    vm.key("spc")
    vm.wait_text("Your storage is ready", timeout=180)
    vm.screenshot("3-ready")
    check("The window sets the storage up", True)
    check("It is closed until the next start", json.loads(vm.sh("valcon-storage status --json")[1])["state"] == "locked")
    rc, out = vm.sh("cryptsetup luksDump $(losetup -f --show -r -o 8589934592 $(valcon-storage status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[\"disk\"])')) | grep -E 'Version|PBKDF|cipher|Memory'")
    check("The storage is encrypted with LUKS2", "aes-xts" in out and "argon2id" in out and "524288" in out, " ".join(out.split()))
    vm.off()


def open_(vm, a, check):
    """Wrong passphrase, right passphrase, then use the storage and cut the power."""
    vm.menu()
    vm.wait_text(PROMPT, timeout=120)
    time.sleep(1 * SLOW)
    vm.screenshot("4-start-asks")
    vm.type("wrong passphrase\n")
    vm.wait_text("Try again", timeout=90)
    vm.screenshot("5-wrong")
    check("A wrong passphrase is refused and asked again", True)
    vm.type(FIRST + "\n")
    vm.wait_agent()
    check("The desktop starts with the storage open, without the setup", wait_desktop(vm, "valcon", 400))
    rc, out = vm.sh("cat /home/valcon/before.txt; stat -c '%U %a' /home/valcon")
    check("Files from the first session are there", "from-the-first-session" in out and "valcon" in out, out)
    rc, out = vm.sh("cat /run/live/persistence/valcon-storage/setup/answers.json; stat -c '%U %a' /run/live/persistence/valcon-storage/setup")
    check("The answers of the first-start setup are kept", "Europe/Vienna" in out and "root 700" in out, out)
    rc, out = vm.sh("readlink /etc/localtime")
    check("They are used again", out.endswith("Europe/Vienna"), out)
    rc, out = vm.sh("nmcli -t -f NAME connection")
    check("A saved network is there", "test-net" in out, out.replace("\n", "; "))
    rc, out = vm.sh("cat /etc/shadow | grep ^valcon: | cut -c1-12; cat /etc/xdg/kscreenlockerrc; systemctl show getty@tty3 -p ExecStart")
    check("The user has a password, the screen locks, text consoles ask", ":$6$" in out and "Autolock=false" not in out and "autologin" not in out, out[-200:])
    check("The passphrase unlocks the screen", unlocks(vm, FIRST))
    rc, out = vm.sh("cat /etc/apt/apt.conf.d/20auto-upgrades; apt-mark showhold; systemctl is-enabled apt-daily-upgrade.timer unattended-upgrades; systemctl is-active unattended-upgrades")
    check("Security updates are on, except for the kernel", 'Unattended-Upgrade "1"' in out and "linux-image" in out and out.endswith("enabled\nenabled\nactive"), out.replace("\n", "; "))
    if a.apt_proxy:
        rc, out = vm.sh(f"echo 'Acquire::http::Proxy \"{a.apt_proxy}\";' > /etc/apt/apt.conf.d/99test; apt-get update 2>&1 | tail -3; "
                        "apt-get install -y tree 2>&1 | tail -3; unattended-upgrade -v 2>&1 | tail -5", timeout=1800)
        check("An application installs, and the updater runs", rc == 0 and vm.sh("tree --version")[0] == 0, out[-300:])
    vm.sh("WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE setsid -f valcon-storage-window >/tmp/window.log 2>&1", user="valcon")
    vm.wait_text("Your storage is open", timeout=60)
    time.sleep(3 * SLOW)
    vm.screenshot("6-open")
    rc, out = vm.sh("WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE setsid -f install-valcon >/dev/null 2>&1; sleep 20; pgrep -ax kdialog; ! pgrep -x calamares", user="valcon")
    vm.screenshot("6b-installer-refuses")
    check("The installer refuses to run beside an open storage", rc == 0 and "storage" in out, out)
    vm.sh("pkill kdialog; pkill -f valcon-storage-window")
    rc, out = vm.valcon("delete", "--yes")
    check("An open storage can't be deleted", rc != 0 and "in use" in out, out)
    rc, out = vm.valcon("change-passphrase", "--stdin", lines=["not the old one", SECOND])
    check("Changing the passphrase needs the old one", rc != 0, out)
    rc, out = vm.valcon("change-passphrase", "--stdin", "--layout", "de", lines=[FIRST, SECOND])
    check("The passphrase changes, typed on a German keyboard", rc == 0, out)
    vm.sh("echo kept > ~/later.txt; sync", user="valcon")
    vm.proc.kill()  # a stick that is pulled out
    vm.proc.wait()


def recover(vm, a, check):
    """After the power cut, with the new passphrase typed on a German keyboard."""
    vm.menu()
    vm.wait_text(PROMPT, timeout=120)
    time.sleep(1 * SLOW)
    vm.type(FIRST + "\n")
    vm.wait_text("Try again", timeout=90)
    check("The old passphrase no longer works", True)
    vm.layout = "de"
    vm.type(SECOND + "\n")
    vm.wait_agent()
    check("Starts after a power cut, with the keys of a German keyboard", wait_desktop(vm, "valcon", 400))
    rc, out = vm.sh("cat /home/valcon/later.txt; dmesg | grep -ci 'ext4-fs error'")
    check("Files survive the power cut", "kept" in out and out.endswith("0"), out)
    vm.layout = "us"  # the desktop still has the US layout
    check("The new passphrase unlocks the screen", unlocks(vm, SECOND))
    if a.apt_proxy:
        check("The installed application is still there", vm.sh("tree --version")[0] == 0)
    vm.off()


def without(vm, a, check):
    """Start without the storage: with Enter at the question."""
    vm.menu()
    vm.wait_text(PROMPT, timeout=120)
    time.sleep(1 * SLOW)
    vm.key("ret")
    vm.wait_agent()
    answer_setup(vm)
    check("Enter alone starts Valcon without the storage", wait_desktop(vm, "valcon", 400))
    rc, out = vm.sh("ls /home/valcon/later.txt; valcon-storage status --json")
    check("The storage stays closed", '"locked"' in out and "No such file" in out, out)
    vm.off()


def nothing(vm, a, check):
    """The menu entry that keeps nothing."""
    vm.menu(4)
    vm.wait_agent()
    answer_setup(vm)
    ok = wait_desktop(vm, "valcon", 400)
    rc, out = vm.sh("ls /home/valcon/later.txt; valcon-storage status --json")
    check("The menu entry that keeps nothing starts without a question", ok and '"locked"' in out and "No such file" in out, out)
    # Damage the file system for the next stage: overwrite its first superblock.
    rc, out = vm.sh(f"loop=$(losetup -f --show -o 8589934592 /dev/sda) && printf '%s' '{SECOND}' | cryptsetup open --key-file=- $loop harm && "
                    "dd if=/dev/zero of=/dev/mapper/harm bs=4096 count=1 conv=fsync && cryptsetup close harm && losetup -d $loop")
    check("(preparation) the file system is damaged", rc == 0, out)
    vm.off()


def damaged(vm, a, check):
    """The file system can't be opened. Valcon starts anyway, says so, and repairs it."""
    vm.menu()
    vm.wait_text(PROMPT, timeout=120)
    time.sleep(1 * SLOW)
    vm.layout = "de"
    vm.type(SECOND + "\n")
    vm.wait_agent()
    vm.layout = "us"
    answer_setup(vm)
    check("Starts with a damaged storage", wait_desktop(vm, "valcon", 400))
    no_tour(vm)
    vm.wait_text("Your storage is closed", timeout=60)
    vm.screenshot("7-damaged")
    check("The window opens by itself and explains it", True)
    rc, out = vm.valcon("repair", "--stdin", lines=["not the passphrase"])
    check("Repairing needs the passphrase", rc != 0 and "not right" in out, out)
    rc, out = vm.valcon("repair", "--stdin", lines=[SECOND])
    check("The storage is repaired", rc == 0, out)
    vm.off()


def installer(vm, a, check):
    """The installer offers the computer's disk and not the stick. Nothing is installed."""
    vm.menu(1)
    vm.wait_agent()
    answer_setup(vm, ask=False)
    wait_desktop(vm, "valcon", 400)
    vm.wait_text("ready for Valcon", timeout=200)  # the hardware check
    vm.key("ret")
    vm.wait_text("Next", timeout=120)
    check("The installer starts without asking for the storage's passphrase", '"locked"' in vm.sh("valcon-storage status --json")[1])
    vm.forward("Region")
    time.sleep(3 * SLOW)  # the map loads, and a click during that is lost
    vm.forward("Keyboard model")
    vm.forward("Erase disk")
    _, (x, y) = vm.wait_text("Select storage device")
    vm.click(x + 250, y)  # open the list of disks
    time.sleep(3 * SLOW)
    vm.screenshot("8-installer-disks")
    seen = " / ".join(text for text, _ in vm.words() if "/dev/" in text)
    check("The installer offers only the computer's disk", "/dev/vda" in seen and "/dev/sda" not in seen, seen)
    vm.off()


def newer(vm, a, check):
    """A newer image was written over the old one."""
    vm.menu()
    vm.wait_text(PROMPT, timeout=120)
    time.sleep(1 * SLOW)
    vm.layout = "de"
    vm.type(SECOND + "\n")
    vm.wait_agent()
    check("A newer image opens the same storage", wait_desktop(vm, "valcon", 400))
    rc, out = vm.sh("cat /home/valcon/later.txt; nmcli -t -f NAME connection; stat -c %U /home/valcon/later.txt")
    check("Files and networks carry over", "kept" in out and "test-net" in out and out.endswith("valcon"), out.replace("\n", "; "))
    rc, out = vm.sh("sleep 20; ls -d /run/live/persistence/valcon-storage/system-*; cat /usr/share/valcon/image-id; which tree; grep ^valcon: /etc/shadow | cut -c1-12")
    check("System changes of the old image are gone, the password stays", out.count("system-") == 1 and "/tree" not in out and ":$6$" in out, out)
    rc, out = vm.sh("cat /home/valcon/.config/plasma-org.kde.plasma.desktop-appletsrc")
    check("The home folder has this image's side bar", "com.cazonet.valcon.tasks" in out and "org.kde.plasma.icontasks" not in out)
    vm.screenshot("9-newer")
    vm.off()


def remove(vm, a, check):
    """Delete the storage from a session that did not open it."""
    vm.menu(4)
    vm.wait_agent()
    answer_setup(vm)
    wait_desktop(vm, "valcon", 400)
    rc, out = vm.valcon("delete", "--yes")
    rc2, now = vm.sh("valcon-storage status --json")
    check("The storage is deleted", rc == 0 and '"none"' in now, out)
    vm.off()


STAGES = {"first": first, "open": open_, "recover": recover, "without": without, "nothing": nothing, "damaged": damaged,
          "installer": installer,
          "newer": newer, "remove": remove}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--work", type=pathlib.Path, required=True, help="folder for the virtual disks, 20 GB free")
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--newer", type=pathlib.Path, help="another build of the image, for the stage 'newer'")
    p.add_argument("--only", default=",".join(STAGES), help="stages to run, separated by commas")
    p.add_argument("--uefi-stages", default="recover", help="stages that use UEFI with Secure Boot instead of BIOS")
    p.add_argument("--apt-proxy", default="", help="HTTP proxy for apt inside the machine; without it nothing is installed")
    p.add_argument("--results", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parent / "results" / "storage")
    p.add_argument("--cpus", type=int, default=min(4, os.cpu_count() or 1))
    a = p.parse_args()
    a.work = a.work.resolve()
    a.work.mkdir(parents=True, exist_ok=True)
    a.stick, a.disk = a.work / "stick.img", a.work / "computer.img"
    results = a.results
    results.mkdir(parents=True, exist_ok=True)
    report = results / "results.json"
    done = json.loads(report.read_text())["stages"] if report.exists() else {}
    failed = 0
    for name in a.only.split(","):
        if name == "newer" and not a.newer:
            print("skipped: newer, because --newer is not given")
            continue
        if name == "first":
            write_image(a.iso, a.stick, 16 * 10**9)
            make_trap(a.disk)
        if name == "newer":
            write_image(a.newer, a.stick)
        before = digest(a.stick, OFFSET), digest(a.disk, 1 << 40)
        checks, started = [], time.time()

        def check(what, ok, detail=""):
            checks.append({"check": what, "passed": bool(ok), "detail": detail})
            print(("PASS " if ok else "FAIL ") + what + (f": {detail}" if detail else ""), flush=True)

        firmware = "secureboot" if name in a.uefi_stages.split(",") else "bios"
        vm = VM(a, results, firmware)
        try:
            STAGES[name](vm, a, check)
        except (TimeoutError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            check(f"Stage {name} completed", False, str(e)[:600])
            try:
                vm.screenshot(f"failure-{name}")
            except Exception:
                pass
        finally:
            if vm.proc.poll() is None:
                vm.proc.kill()
                vm.proc.wait()
        after = digest(a.stick, OFFSET), digest(a.disk, 1 << 40)
        check("The start of the stick is unchanged, byte for byte", before[0] == after[0])
        check("The computer's own disk is unchanged, byte for byte", before[1] == after[1])
        done[name] = {"firmware": firmware, "seconds": round(time.time() - started), "checks": checks}
        failed += sum(not c["passed"] for c in checks)
        report.write_text(json.dumps({"iso": a.iso.name, "version": VERSION, "accelerator": "kvm" if KVM else "tcg (no KVM)",
                                      "stages": done}, indent=2, ensure_ascii=False) + "\n")
        if any("completed" in c["check"] for c in checks):
            break
    print("all checks passed" if not failed else f"{failed} checks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
