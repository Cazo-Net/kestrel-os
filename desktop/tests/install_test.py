#!/usr/bin/env python3
"""Install Valcon OS from its ISO in QEMU, restart, and check the installed system.

Uses the installer the way a person does: it reads the screen with OCR, clicks and types.
The target is a new virtual disk, a file in --work; no real disk is attached. Checks run
through the QEMU guest agent, so nothing on the installed system is changed for them.
Needs tesseract and Pillow. Results go to tests/results/install-<name>/.
"""
import argparse, base64, io, json, os, pathlib, shutil, subprocess, sys, time

from PIL import Image, ImageChops, ImageFilter, ImageOps

from desktop_test import KVM, TOP, VERSION, VM as LiveVM

SLOW = 1 if KVM else 6
USER, PASSWORD, PASSPHRASE = "robin", "Kestrel-flies-42", "open sesame 77"
WEAK = "Summer2026"  # as a disk passphrase
WIDTH, HEIGHT = 1920, 1080
KEYS = {" ": "spc", "-": "minus", ".": "dot", "/": "slash", "=": "equal", "\n": "ret"}
# Keys that are elsewhere on a German keyboard, for --layout de.
GERMAN = {"y": "z", "z": "y", "-": "slash"}


class VM(LiveVM):
    """A virtual machine with a disk, a guest agent and eyes."""

    def __init__(self, a, results, iso):
        self.results, self.layout = results, "us"
        self.sock = a.work / "sock"
        shutil.rmtree(self.sock, ignore_errors=True)
        self.sock.mkdir()
        q, g = self.sock / "qmp", self.sock / "agent"
        cmd = ["qemu-system-x86_64", "-m", "4G", "-smp", str(a.cpus), "-display", "none",
               "-device", f"virtio-vga,xres={WIDTH},yres={HEIGHT}", "-device", "virtio-tablet-pci",
               "-nic", "user,model=virtio-net-pci", "-qmp", f"unix:{q},server=on,wait=off",
               "-device", "virtio-serial", "-chardev", f"socket,path={g},server=on,wait=off,id=ga",
               "-device", "virtserialport,chardev=ga,name=org.qemu.guest_agent.0",
               "-drive", f"file={a.disk},if=none,id=d,format=qcow2,cache=unsafe",
               "-device", "virtio-blk-pci,drive=d,serial=valcontest,bootindex=2"]
        cmd += ["-accel", "kvm", "-cpu", "host"] if KVM else ["-accel", "tcg,thread=multi", "-cpu", "Nehalem"]
        if a.firmware != "bios":
            secure = a.firmware == "secureboot"
            code = "OVMF_CODE_4M.secboot.fd" if secure else "OVMF_CODE_4M.fd"
            cmd += ["-machine", "q35,smm=on" if secure else "q35",
                    "-global", f"driver=cfi.pflash01,property=secure,value={'on' if secure else 'off'}",
                    "-drive", f"if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/{code}",
                    "-drive", f"if=pflash,format=raw,unit=1,file={a.vars}"]
        if iso:
            cmd += ["-drive", f"file={iso},if=none,id=cd,media=cdrom,readonly=on",
                    "-device", "virtio-scsi-pci", "-device", "scsi-cd,drive=cd,bootindex=1"]
        self.proc = subprocess.Popen(cmd)
        self.qmp_file = self.connect(str(q)).makefile("rw")
        self.qmp_file.readline()
        self.qmp("qmp_capabilities")
        self.agent = self.connect(str(g))

    # Hands
    def key(self, *names):
        # A short press: a slow guest sees a longer one as a held key and repeats it.
        self.qmp("send-key", keys=[{"type": "qcode", "data": n} for n in names], **{"hold-time": 10})

    def type(self, text):
        for c in text:
            shift, k = c.isupper(), c.lower()
            if self.layout == "de" and k in GERMAN:
                k = GERMAN[k]
            else:
                k = KEYS.get(k, k)
            self.key(*(["shift"] if shift else []), k)
            time.sleep(0.15 if KVM else 0.3)

    def click(self, x, y):
        self.point(x, y)
        time.sleep(0.3)
        for down in (True, False):
            self.qmp("input-send-event", events=[{"type": "btn", "data": {"button": "left", "down": down}}])
            time.sleep(0.2)

    # Eyes
    def words(self):
        """The text on the screen, as [(line text, [(word, x, y)])]."""
        shot = self.sock / "eyes.png"
        self.qmp("screendump", filename=str(shot), format="png")
        im = Image.open(shot).convert("RGB")
        parts = [((0, 0), ImageOps.invert(im.convert("L")), "11")]
        # Tesseract misses the dark text on the orange button, so read that on its own.
        # It is always just above the dock.
        above = im.height * 4 // 5
        red, green, blue = (c.crop((0, above, im.width, im.height * 9 // 10)) for c in im.split())
        orange = ImageChops.multiply(red.point(lambda v: 255 * (v > 235)), blue.point(lambda v: 255 * (v < 80)))
        orange = ImageChops.multiply(orange, green.point(lambda v: 255 * (135 < v < 180)))
        # Close the holes that the label makes, then leave out smaller orange things, such as
        # the squares in the disk legend.
        if box := orange.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.MinFilter(31)).getbbox():
            box = (box[0] - 8, above + box[1] - 8, box[2] + 8, above + box[3] + 8)
        if box and box[2] - box[0] < 260 and box[3] - box[1] < 70:
            parts.append((box[:2], im.convert("L").crop(box), "7"))
        self.button, lines = None, {}
        for number, ((left, top), picture, mode) in enumerate(parts):
            data = io.BytesIO()
            picture.resize((picture.width * 2, picture.height * 2)).save(data, "PNG", compress_level=1)
            tsv = subprocess.run(["tesseract", "-", "-", "--psm", mode, "tsv"], input=data.getvalue(),
                                 capture_output=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout.decode()
            for row in tsv.splitlines()[1:]:
                f = row.split("\t")
                if len(f) == 12 and f[11].strip():
                    x, y, w, h = (int(v) / 2 for v in f[6:10])
                    lines.setdefault((number, *f[1:5]), []).append((f[11], left + x + w / 2, top + y + h / 2))
        if len(parts) > 1:
            self.button = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
        return [(" ".join(w[0] for w in l), l) for l in lines.values()]

    def find(self, text, whole=False):
        """Centre of the text in the first line that contains it, or, with whole, that is it. Or None."""
        want = text.split()
        for _, line in self.words():
            plain = [w[0].strip(".,:;&|?!>") for w in line]
            if whole and len(plain) != len(want):
                continue
            for i in range(len(plain) - len(want) + 1):
                if [p.lower() for p in plain[i:i + len(want)]] == [w.lower() for w in want]:
                    hit = line[i:i + len(want)]
                    return sum(w[1] for w in hit) / len(hit), hit[0][2]
        return None

    def wait_text(self, *texts, timeout=60, pause=2):
        end = time.time() + timeout * SLOW
        while True:
            for text in texts:
                if spot := self.find(text):
                    return text, spot
            if self.proc.poll() is not None:
                raise RuntimeError("the virtual machine stopped")
            if time.time() > end:
                seen = " / ".join(t for t, _ in self.words())
                raise TimeoutError(f"{texts} not on the screen; it shows: {seen[:600]}")
            time.sleep(pause)

    def forward(self, page, timeout=60):
        """Press the orange button, Next or Install, and wait for text on the page it leads to."""
        time.sleep(2 * SLOW)
        end = time.time() + timeout * SLOW
        while not self.words() or not self.button:
            if time.time() > end:
                raise TimeoutError(f"no active button on the way to {page!r}")
            time.sleep(2)
        self.click(*self.button)
        self.wait_text(page, timeout=timeout)
        time.sleep(1 * SLOW)

    def press(self, text, timeout=60, dx=0, dy=0):
        _, (x, y) = self.wait_text(text, timeout=timeout)
        self.click(x + dx, y + dy)
        time.sleep(1 * SLOW)

    # Guest agent
    def ask(self, command, timeout=30, **arguments):
        self.agent.settimeout(timeout)
        self.agent.sendall(json.dumps({"execute": command, "arguments": arguments}).encode() + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            data += self.agent.recv(1 << 20)
        reply = json.loads(data.splitlines()[-1].lstrip(b"\xff"))
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["return"]

    def wait_agent(self, timeout=300):
        end = time.time() + timeout * SLOW
        while time.time() < end:
            number = int(time.time() * 1000)
            self.agent.settimeout(5)
            data = b""
            try:
                # Sending can wait too: nobody reads until the guest is up, and about 70 questions fill the pipe.
                self.agent.sendall(json.dumps({"execute": "guest-sync", "arguments": {"id": number}}).encode() + b"\n")
                # A slow guest answers earlier questions first, so read on to this one's answer.
                while f'"return": {number}}}'.encode() not in data:
                    if not (more := self.agent.recv(1 << 20)):
                        raise RuntimeError("the virtual machine stopped")
                    data += more
                return
            except TimeoutError:
                continue
        raise TimeoutError("the guest agent does not answer")

    def sh(self, command, user=None, timeout=600):
        """Run a command as root, or as a user inside their session."""
        if user:
            home = f"export XDG_RUNTIME_DIR=/run/user/$(id -u) DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus; "
            args = ["-u", user, "--", "bash", "-c", home + command]
            pid = self.ask("guest-exec", path="/usr/sbin/runuser", arg=args, **{"capture-output": True})["pid"]
        else:
            pid = self.ask("guest-exec", path="/bin/bash", arg=["-c", command], **{"capture-output": True})["pid"]
        end = time.time() + timeout
        while time.time() < end:
            state = self.ask("guest-exec-status", pid=pid)
            if state["exited"]:
                out = b"".join(base64.b64decode(state.get(k, "")) for k in ("out-data", "err-data"))
                return state.get("exitcode", -1), out.decode(errors="replace").strip()
            time.sleep(1)
        raise TimeoutError(command)


class Finished(Exception):
    pass


def wait_desktop(vm, user, timeout=300):
    end = time.time() + timeout * SLOW
    while time.time() < end:
        if vm.sh(f"pgrep -u {user} -x plasmashell && pgrep -u {user} -x kwin_wayland && ! pgrep -x ksplashqml")[0] == 0:
            return True
        time.sleep(3)
    return False


def bar_comes(vm):
    end = time.time() + 120 * SLOW  # the first start of a new user's desktop is the slowest
    while time.time() < end:
        vm.point(WIDTH // 2, HEIGHT // 2)
        time.sleep(SLOW)
        vm.point(WIDTH // 2, 0)
        time.sleep(2 * SLOW)
        if any(len(line) > 1 and line[0][2] < 40 for _, line in vm.words()):
            return True
    return False


def install(vm, a, check):
    """From the boot menu to the end of the installer."""
    boot_menu(vm, "Install Valcon OS")
    vm.screenshot("01-boot-menu")
    vm.key("down")
    time.sleep(1)
    vm.key("ret")
    vm.wait_agent()
    check("The live desktop starts", wait_desktop(vm, "valcon"))
    # A slow guest takes a short key press for a held key. This changes the live session only.
    vm.sh("kwriteconfig6 --notify --file kcminputrc --group Keyboard --key KeyRepeat nothing", user="valcon")
    rc, out = vm.sh("passwd -S valcon; grep -c . /etc/shadow; getent shadow valcon root")
    fields = {l.split(":")[0]: l.split(":")[1] for l in out.splitlines() if ":" in l}
    check("The live user has no shared password", fields["valcon"] == "" and fields["root"][0] in "*!", out.splitlines()[0])
    vm.wait_text("Next", timeout=120)
    check("'Install Valcon OS' in the boot menu opens the installer", True)
    vm.screenshot("02-welcome")
    vm.forward("Region")
    vm.screenshot("03-location")
    vm.forward("Keyboard model")
    if a.layout == "de":
        vm.press("English (US)")
        # The list is sorted by name. A slow guest can scroll past it, so look on the way back too.
        for key in ["pgdn"] * 4 + ["pgup"] * 8:
            # Not "German (Austria)", or a variant of it in the other list.
            if vm.find("German", whole=True):
                time.sleep(2 * SLOW)
                if spot := vm.find("German", whole=True):
                    break
            vm.key(key)
            time.sleep(2 * SLOW)
        vm.click(*spot)
        for _ in range(10 * SLOW):
            rc, out = vm.sh("cat ~/.config/kxkbrc", user="valcon")
            if "LayoutList=de" in out:
                break
            time.sleep(1)
        check("The chosen keyboard layout applies to the live desktop", "LayoutList=de" in out, out.replace("\n", " "))
        vm.layout = "de"
    vm.screenshot("04-keyboard")
    vm.forward("Erase disk")
    vm.press("Erase disk")
    time.sleep(2 * SLOW)
    if not a.encrypt:
        vm.press("Encrypt system")  # it is on unless turned off
    else:
        vm.press("Confirm passphrase")
        for field in range(2):
            vm.type(WEAK if a.weak else PASSPHRASE)
            vm.key("shift", "tab")
        time.sleep(2 * SLOW)
        vm.words()
        check("The installer takes a disk passphrase", vm.button is not None)
    vm.screenshot("05-disk")
    vm.forward("What is your name")
    vm.press("What is your name", dy=32)
    vm.type("Robin")
    vm.press("Choose a password to keep your account safe", dy=32)
    vm.type("valcon")
    vm.key("tab")
    vm.type("valcon")
    time.sleep(2 * SLOW)
    vm.screenshot("06-weak-password")
    vm.words()
    check("The old shared password is refused", vm.button is None and vm.find("Password is too short") is not None)
    vm.press("Choose a password to keep your account safe", dy=32)
    for field in range(2):
        vm.key("ctrl", "a")
        vm.type("password1")
        vm.key("tab")
    time.sleep(2 * SLOW)
    vm.words()
    check("A common password is refused", vm.button is None and vm.find("dictionary check") is not None)
    vm.press("Choose a password to keep your account safe", dy=32)
    for field in range(2):
        vm.key("ctrl", "a")
        vm.type(PASSWORD)
        vm.key("tab")
        if field == 0:
            time.sleep(0.5)
    time.sleep(2 * SLOW)
    vm.screenshot("07-user")
    vm.forward("This is an overview of")
    time.sleep(4 * SLOW)
    vm.screenshot("08-summary")
    vm.forward("Continue with Installation")
    vm.screenshot("09-confirm")
    vm.key("ret")  # Install Now
    if a.weak:
        vm.wait_text("disk passphrase is too weak", timeout=300)
        vm.screenshot("10-weak-passphrase")
        rc, out = vm.sh("lsblk -no NAME /dev/vda; blkid /dev/vda")
        check("A weak disk passphrase stops the installer before it changes the disk", out == "vda", out)
        return
    started = time.time()
    time.sleep(20 * SLOW)
    vm.screenshot("10-installing")
    text, _ = vm.wait_text("All done", "Installation Failed", timeout=1800, pause=20)
    vm.screenshot("11-finished")
    rc, log = vm.sh("cat /root/.cache/calamares/session.log /run/install-valcon/calamares/session.log 2>/dev/null")
    (vm.results / "installer.log").write_text(log)
    check("The installer finishes", text == "All done", f"{time.time() - started:.0f} s")
    if text != "All done":
        raise RuntimeError("installation failed, see installer.log")


def boot_menu(vm, entry="Advanced options for"):
    """Wait for the boot menu. A key keeps it from going on by itself after a few seconds."""
    for _ in range(5 if KVM else 40):
        time.sleep(1)
        vm.key("up")
    vm.wait_text(entry, timeout=60)


def log_in(vm, a, number, check):
    """From power-on to the desktop of the installed system."""
    if number == 1:  # later the menu may start Valcon by itself
        boot_menu(vm)
        vm.screenshot(f"2{number}-installed-boot-menu")
        vm.key("ret")
    if a.encrypt:
        time.sleep(10 * SLOW)
        if number == 1:
            vm.wait_text("for this disk", timeout=120)
            vm.type("wrong")
            vm.key("ret")
            vm.wait_text("Try again", timeout=60)
            vm.type(PASSPHRASE[:4])
            time.sleep(2)
            vm.screenshot("22-passphrase")
            vm.type(PASSPHRASE[4:])
        else:
            vm.wait_text("for this disk", timeout=120)
            vm.type(PASSPHRASE)
        vm.key("ret")
    vm.wait_agent()
    for _ in range(100 * SLOW):
        if vm.sh("pgrep -f sddm-greeter")[0] == 0:
            break
        time.sleep(2)
    time.sleep(8 * SLOW)
    check("The installed system asks for a login", vm.sh("pgrep -x plasmashell")[0] != 0)
    vm.screenshot(f"2{number}-login")
    vm.type(PASSWORD)
    vm.key("ret")
    check("The owner logs in with the chosen password", wait_desktop(vm, USER))
    check("The top bar comes out when the pointer touches its edge", bar_comes(vm))
    time.sleep(5 * SLOW)
    vm.screenshot(f"2{number}-installed-desktop")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("name", help="name of this run, for its results folder")
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--work", type=pathlib.Path, required=True, help="folder for the virtual disk")
    p.add_argument("--firmware", choices=("bios", "uefi", "secureboot"), default="bios")
    p.add_argument("--encrypt", action="store_true")
    p.add_argument("--weak", action="store_true", help="only check that a weak disk passphrase is refused; use with --encrypt")
    p.add_argument("--layout", choices=("us", "de"), default="us")
    p.add_argument("--apt-proxy", help="HTTP proxy for apt, as seen from the virtual machine")
    p.add_argument("--cpus", type=int, default=min(4, os.cpu_count() or 1))
    p.add_argument("--skip-install", action="store_true", help="check the disk of an earlier run")
    a = p.parse_args()
    results = pathlib.Path(__file__).resolve().parent / "results" / f"install-{a.name}"
    results.mkdir(parents=True, exist_ok=True)
    a.work.mkdir(parents=True, exist_ok=True)
    a.disk, a.vars = a.work / "disk.qcow2", a.work / "vars.fd"
    checks, started, vm = [], time.time(), None

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    def stop(vm):
        vm.sh("(sleep 1; systemctl poweroff) >/dev/null 2>&1 &")
        vm.proc.wait(120 * SLOW)

    try:
        if not a.skip_install:
            a.disk.unlink(missing_ok=True)
            subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", str(a.disk), "30G"], check=True)
            shutil.copy("/usr/share/OVMF/" + ("OVMF_VARS_4M.ms.fd" if a.firmware == "secureboot" else "OVMF_VARS_4M.fd"), a.vars)
            vm = VM(a, results, a.iso)
            install(vm, a, check)
            stop(vm)
        if a.weak:
            raise Finished

        # First start from the disk, without the ISO.
        vm = VM(a, results, None)
        vm.layout = a.layout
        log_in(vm, a, 1, check)
        rc, out = vm.sh("cat /etc/fstab /etc/crypttab; lsblk -o NAME,FSTYPE,SIZE,MOUNTPOINTS; findmnt -no SOURCE,FSTYPE /")
        root = out.splitlines()[-1]
        check("It runs from the disk", "btrfs" in root and "[/@]" in root, root)
        (results / "disks.txt").write_text(out + "\n")
        needs = [l for l in (TOP / "desktop/undo/packages.list").read_text().split("\n") if l and l[0] != "#"]
        rc, out = vm.sh(f"apt-mark showmanual {' '.join(needs)} | wc -l; swapon --show=NAME,SIZE --noheadings; valcon-undo list --json")
        undo = json.loads(out.splitlines()[-1])
        check("Swap is on, and undo is ready with nothing saved yet", out.startswith(f"{len(needs)}\n") and "/swap/swapfile" in out
              and undo["available"] and not undo["points"], out)
        rc, out = vm.sh(f"runuser -u {USER} -- touch /home/{USER}/fast; lsattr /home/{USER}/fast; rm /home/{USER}/fast")
        check("The owner's files are changed in place, for speed", "C" in out.split()[0], out)
        if a.encrypt:
            rc, out = vm.sh("cryptsetup luksDump $(blkid -t TYPE=crypto_LUKS -o device) | grep -E '^Version|PBKDF:|cipher: |Cipher key:'")
            check("The disk is encrypted with LUKS2, AES-XTS and a 512-bit key", rc == 0 and root.startswith("/dev/mapper/luks") and all(
                w in " ".join(out.split()) for w in ("Version: 2", "argon2id", "cipher: aes-xts-plain64", "Cipher key: 512 bits")), " ".join(out.split()))
        if a.firmware == "secureboot":
            rc, out = vm.sh("mokutil --sb-state")
            check("Secure Boot is on", "SecureBoot enabled" in out, out)
        if a.firmware != "bios":
            rc, out = vm.sh("efibootmgr; find /boot/efi -type f")
            check("The firmware has a Valcon entry", "valcon" in out.lower(), "; ".join(out.splitlines()[:6]))
        rc, out = vm.sh("getent shadow; getent passwd 1000; grep -rs NOPASSWD /etc/sudoers.d")
        shadow = {l.split(":")[0]: l.split(":")[1] for l in out.splitlines() if l.count(":") == 8}
        open_users = [u for u, h in shadow.items() if h == "" or (h[0] not in "*!" and u != USER)]
        check("Only the owner can log in", not open_users and shadow[USER].startswith("$") and "valcon" not in shadow
              and "NOPASSWD" not in out, f"accounts with a password: {[u for u, h in shadow.items() if h.startswith('$')]}")
        rc, out = vm.sh(f"echo '{PASSWORD}' | sudo -S -k id -u; echo valcon | sudo -S -k id -u", user=USER)
        check("sudo takes the owner's password and not the old one", out.splitlines()[0].endswith("0") and rc != 0, out.replace("\n", " ")[:200])
        rc, out = vm.sh("dpkg -l | grep -E 'calamares|live-(boot|config)|user-setup'; ls -d /etc/calamares /usr/bin/install-valcon /usr/share/applications/*calamares* /etc/sudoers.d/live /usr/share/polkit-1/rules.d/sudo_on_live.rules /usr/lib/live 2>/dev/null")
        check("The installer and live packages are gone", out == "", out)
        rc, out = vm.sh("systemctl --failed --no-legend --plain")
        check("No failed services", out == "", out)
        rc, out = vm.sh("systemctl --user --failed --no-legend --plain", user=USER)
        check("No failed services in the session", all("ksplash" in l for l in out.splitlines()) if not KVM else out == "", out)
        rc, out = vm.sh("kreadconfig6 --file kdeglobals --group KDE --key LookAndFeelPackage; kreadconfig6 --file kxkbrc --group Layout --key LayoutList", user=USER)
        check("Valcon theme and the chosen keyboard layout", "com.cazonet.valcon" in out and out.endswith(a.layout), out.replace("\n", "; "))
        rc, out = vm.sh("cat /etc/hostname /etc/timezone; . /etc/os-release; echo $PRETTY_NAME; cat /etc/machine-id; nmcli -t -f DEVICE,STATE device")
        check("Identity and network", f"Valcon OS {VERSION}" in out and ":connected" in out, out.replace("\n", "; "))

        rc, out = vm.sh("unattended-upgrade --dry-run --debug 2>&1 | grep -i 'allowed origins'; systemctl is-enabled apt-daily-upgrade.timer; apt-config dump APT::Periodic::Unattended-Upgrade")
        check("Security updates install by themselves", "codename=trixie-security" in out and "enabled" in out and '"1"' in out, out.replace("\n", "; "))

        # Updates: install a package, rebuild what kernel and GRUB updates rebuild, restart.
        proxy = f"-o Acquire::http::Proxy={a.apt_proxy}" if a.apt_proxy else ""
        rc, out = vm.sh(f"apt-get {proxy} update 2>&1 | tail -4", timeout=900)
        check("Package lists update from Debian", "Err" not in out and "W:" not in out, out.replace("\n", "; ")[:300])
        grub = "grub-pc" if a.firmware == "bios" else "grub-efi-amd64"
        rc, out = vm.sh(f"export DEBIAN_FRONTEND=noninteractive; apt-get {proxy} -y upgrade && apt-get {proxy} install -y tree && "
                        f"apt-get {proxy} install -y --reinstall {grub} linux-image-$(uname -r) && echo kept > /home/{USER}/note", timeout=3600)
        (results / "update.log").write_text(out + "\n")
        check("Packages install and update, with GRUB and the kernel", rc == 0, out.splitlines()[-1][:200])
        # As if the update had brought other AppArmor rules. Their cache doesn't go back with the system.
        rules = "cat /sys/kernel/security/apparmor/policy/profiles/usr.bin.man.*/sha256"
        rules_then = vm.sh(rules)[1]
        vm.sh("f=/etc/apparmor.d/usr.bin.man; sed -i '0,/^}/s|^}|  deny /etc/later w,\\n}|' $f; apparmor_parser -r -W $f")
        rules_later = vm.sh(rules)[1]
        stop(vm)
        vm = VM(a, results, None)
        vm.layout = a.layout
        log_in(vm, a, 3, check)
        rc, out = vm.sh(f"cat /home/{USER}/note; dpkg -s tree | grep Status")
        check("Files and updates are still there after a restart", "kept" in out and "install ok installed" in out, out.replace("\n", "; "))

        # Go back to before "tree" was installed.
        rc, out = vm.sh("valcon-undo list --json")
        point = next(q for q in json.loads(out)["points"] if any(p[0] == "tree" for p in q["packages"]))
        rc, out = vm.sh(f"valcon-undo back {point['id']}")
        check("The updates can be undone", rc == 0 and "next restart" in out, out.replace("\n", " "))
        stop(vm)
        vm = VM(a, results, None)
        vm.layout = a.layout
        log_in(vm, a, 4, check)
        rc, out = vm.sh(f"cat /home/{USER}/note; dpkg -s tree 2>&1 | head -1; cat /var/lib/valcon-undo/last.json; systemctl --failed --no-legend")
        check("Going back removes the update and keeps the owner's files", "kept" in out and "is not installed" in out
              and '"ok": true' in out and '"problems": []' in out and "failed" not in out, out.replace("\n", "; "))
        rc, out = vm.sh(rules)
        check("AppArmor has the rules of then", rules_then == out != rules_later, f"then {rules_then[:12]}, later {rules_later[:12]}, now {out[:12]}")
        end = time.time() + 60 * SLOW
        while not (said := vm.find("Valcon went back")) and time.time() < end:
            time.sleep(3)
        vm.screenshot("24-message-after-going-back")
        check("A message on the desktop says so", said, vm.sh(f"ls /run/user/$(id -u {USER})/valcon-undo-told")[1])

        # What the settings do: ask for the owner's password.
        vm.sh(f"systemd-run --user -M {USER}@ --collect pkexec /usr/bin/valcon-undo save 'from the desktop'")
        vm.wait_text("Enter your password to", timeout=60)
        vm.screenshot("25-password-for-undo")
        vm.type(PASSWORD)
        vm.key("ret")
        rc, out = vm.sh("for i in $(seq 120); do valcon-undo list | grep 'from the desktop' && break; sleep 1; done", timeout=300)
        check("The owner's password is enough to use undo from the desktop", "from the desktop" in out, out)

        # An update that leaves nothing to start: no init, and a broken initramfs. Like the real
        # tools, it puts a new file in place of the old one.
        vm.sh("until systemctl show -P SubState valcon-undo-started | grep -q exited; do sleep 1; done", timeout=600)
        rc, out = vm.sh(f"apt-get {proxy} install -y tree && rm /usr/lib/systemd/systemd && cd /boot && "
                        "for f in initrd.img-*; do echo broken > new && mv new $f || exit; done; sync", timeout=900)
        check("The update that is meant to break the system installs", rc == 0, out[-200:] if rc else "")
        vm.qmp("system_reset")
        time.sleep(30 * SLOW)
        vm.qmp("system_reset")
        vm.wait_text("Valcon did not start", timeout=60)
        check("After a start that failed, the menu offers the way back", True)
        vm.screenshot("26-after-a-failed-start")
        for key in ("down", "down", "ret"):
            vm.key(key)
            time.sleep(1)
        vm.wait_text("from the desktop")  # the second entry, because the marked one is hard to read
        vm.screenshot("27-undo-an-update")
        vm.key("ret")
        log_in(vm, a, 5, check)
        rc, out = vm.sh(f"cat /home/{USER}/note; dpkg -s tree 2>&1 | head -1; systemctl --failed --no-legend; valcon-undo list")
        check("The menu entry repairs a system that no longer starts", "kept" in out and "is not installed" in out and "failed" not in out, out.replace("\n", "; "))
        stop(vm)
        check("It shuts down", vm.proc.returncode == 0)
    except Finished:
        pass
    except Exception as e:  # a failed run must still leave its results
        check("Test run completed", False, f"{type(e).__name__}: {e}")
        try:
            vm.screenshot("failure")
        except Exception:
            pass
    finally:
        if vm and vm.proc.poll() is None:
            vm.proc.kill()
    (results / "results.json").write_text(json.dumps({
        "iso": a.iso.name, "version": VERSION, "firmware": a.firmware, "encrypted": a.encrypt, "keyboard": a.layout,
        "accelerator": "kvm" if KVM else "tcg (no KVM)", "seconds": round(time.time() - started), "checks": checks}, indent=2) + "\n")
    failed = [c for c in checks if not c["passed"]]
    print(f"{len(checks) - len(failed)} of {len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
