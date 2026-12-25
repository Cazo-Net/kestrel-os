#!/usr/bin/env python3
"""Cut the power while a ready-made machine encrypts its disk at the first start.

    sudo python3 encrypt_power_test.py --base DIR --image DIR --work DIR [--parts 1234] [--again]

--base is the small Debian of undo_base.sh, and --image the unpacked filesystem.squashfs of a Valcon image, for
its Linux. See power_cut.py for --work. A small disk, made as vm/build-vm.sh makes it, starts in QEMU, and the real
"apply" of the setup runs on it, while every write is recorded. Then the power goes off at many moments, above
all at each change of the header and of the start files. After each cut, a second machine does what the start does:
it opens the disk by itself or with the owner's password, whichever the start files that GRUB finds there do, checks
every block of the file system, and lets the setup go on to its end. Some of the disks also start for real, with GRUB.

The password costs little to check here, or each cut would take minutes. Without KVM it takes about four hours. The four
parts can also run on their own: --again takes the recording that is there.
"""
import argparse, base64, hashlib, json, pathlib, random, re, shlex, shutil, subprocess, sys, threading, time

import install_test, undo_test
from power_cut import MIB, Recording, loops, run, umount

DESKTOP = pathlib.Path(__file__).resolve().parents[1]
BOOT, ROOT = (1, 150), (151, 516)      # MiB
SIZE, HEADER = 800, 16
DRIVERS = "ata block cdrom char crypto input md nvme scsi tty virtio".split()
LAB_KERNEL = "7.3.4+deb13-amd64"
SECRET, NEW_SECRET = "zy-1", "other 2"
ANSWERS = {"language": "en_US", "layout": "us", "zone": "Europe/Berlin", "name": "Robin Tester", "user": "robin", "password": SECRET}
PARTS = [(start * MIB, size * MIB) for start, size in (BOOT, ROOT)]

JUDGE = r"""
import hashlib, json, pathlib, subprocess, sys
disk, kind, jobs = "/dev/vdb", sys.argv[1], json.loads(sys.argv[2])
part, top, found = disk + "2", pathlib.Path("/mnt"), {}

def sh(command, text=""):
    done = subprocess.run(["bash", "-c", command], input=text, capture_output=True, text=True)
    return done.returncode, (done.stdout + done.stderr).strip()

def must(command, text=""):
    code, out = sh(command, text)
    if code:
        raise RuntimeError(f"{command}: {out[-1500:]}")
    return out

def header():
    h = json.loads(must(f"cryptsetup luksDump --dump-json-metadata {part}"))
    return {"slots": len(h["keyslots"]), "ciphers": sorted({s["encryption"] for s in h["segments"].values()}),
            "requirements": h["config"].get("requirements", {}).get("mandatory", [])}

def look(name):
    must(f"mount -o subvol=@ /dev/mapper/valcon {top}; mount -o subvol=@home /dev/mapper/valcon {top}/home; mount {disk}1 {top}/boot")
    etc = top / "etc"
    # Read it all from the disk, and compare it with its checksums.
    scrub = must(f"btrfs scrub start -BR {top}")
    kept = all(hashlib.sha256(f.read_bytes()).hexdigest() == f.name for f in top.glob("home/kept/*"))
    found[name] = {**header(), "whole": kept and "csum_errors: 0" in scrub and "verify_errors: 0" in scrub and "read_errors: 0" in scrub,
        "files": len(list(top.glob("home/kept/*"))), "public_key": (etc / "valcon-disk/key").exists(),
        "state": (etc / "valcon-disk/state").exists(), "crypttab": (etc / "crypttab").read_text(),
        "openers": len(list(etc.glob("initramfs-tools/*/valcon-disk")) + list(etc.glob("initramfs-tools/scripts/local-top/valcon-disk"))),
        "hidden": len(list(etc.glob("initramfs-tools/**/.valcon-disk"))), "owner": "robin:" in (etc / "passwd").read_text(),
        "letter": (top / "home/robin/letter").exists(), "setup": (etc / "sudoers.d/valcon-setup").exists(),
        "opens": [sh(f"cryptsetup open --test-passphrase --key-file - {part}", s)[0] == 0 for s in ("zy-1", "other 2", "valcon")],
        "part": int(must(f"blockdev --getsize64 {part}")) >> 20, "volume": int(must("blockdev --getsize64 /dev/mapper/valcon")) >> 20}

def leave():
    sh(f"umount -R {top}; umount -R {top}; cryptsetup close valcon")

try:
    # Nothing may look at the header before that: cryptsetup changes it when its two copies differ.
    if kind == "opens":
        must("sh /src/repo/vm/includes/etc/initramfs-tools/scripts/local-top/valcon-disk")
    else:
        finish = "/src/repo/vm/includes/etc/initramfs-tools/scripts/local-top/valcon-disk-finish"
        must(f"[ ! -e {finish} ] || busybox sh {finish} {part}")
        code, out = sh(f"cryptsetup open --key-file - {part} valcon", "zy-1")
        if code:
            raise RuntimeError("the password does not open it: " + out)
    look("start")
    for answers in jobs:
        must(f"cd {top}; mount -t proc proc proc; mount -t sysfs sys sys; mount --rbind /dev dev; mount -t tmpfs run run; mount -t tmpfs tmp tmp")
        # Without a running systemd in there, it can turn a service on but not start it.
        (top / "run/bin").mkdir()
        (top / "run/bin/systemctl").write_text('#!/bin/bash\nexec /usr/bin/systemctl "${@/--now/--quiet}"\n')
        (top / "run/bin/systemctl").chmod(0o755)
        state = (top / "etc/valcon-disk/state").exists()
        given = {"disk_password": answers.get("disk_password", "zy-1")} if state else answers
        if found["start"]["setup"]:
            code, out = sh(f"chroot {top} /usr/bin/env -i PATH=/run/bin:/usr/sbin:/usr/bin LC_ALL=C.UTF-8 /usr/lib/valcon-setup/apply", json.dumps(given))
            found["apply"] = [code, out[-1500:] if code else ""]
        sh(f"cd /; sync; umount -R {top}")
        look("end")
except Exception as e:
    found["error"] = str(e)
finally:
    leave()
print("RESULT" + json.dumps(found))
"""


def install(a, disk):
    """The disk as vm/build-vm.sh makes it: a boot partition, an empty space for the header, and the system."""
    disk.unlink(missing_ok=True)
    run("truncate", "-s", SIZE * MIB, disk)
    run("sfdisk", "-q", "--label", "dos", disk, input=f"label-id: 0x56414c43\nstart={BOOT[0]}MiB, size={BOOT[1]}MiB, type=83, bootable\n"
        f"start={ROOT[0]}MiB, size={ROOT[1]}MiB, type=83\n")
    top = a.work / "top"
    top.mkdir(exist_ok=True)
    with loops(disk, [PARTS[0], (PARTS[1][0] + HEADER * MIB, PARTS[1][1] - HEADER * MIB), (0, SIZE * MIB)]) as (boot, root, whole):
        run("mkfs.ext4", "-q", "-E", "lazy_itable_init=0,lazy_journal_init=0", boot)
        run("mkfs.btrfs", "-q", root)
        ids = [run("blkid", "-s", "UUID", "-o", "value", d) for d in (root, boot)]
        run("mount", root, top)
        for v in ("@", "@home"):
            run("btrfs", "subvolume", "create", top / v)
        run("umount", top)
        run("mount", "-o", "noatime,compress=zstd:1,subvol=@", root, top)
        for d in ("home", "boot"):
            (top / d).mkdir()
        run("mount", "-o", "noatime,compress=zstd:1,subvol=@home", root, top / "home")
        run("mount", boot, top / "boot")
        try:
            run("cp", "-a", f"{a.tree}/.", top)
            for source in (a.desktop / "vm/includes", a.desktop / "setup/includes"):
                run("cp", "-r", f"{source}/.", top)
            cheap(top)
            for name in ("locale-gen", "update-locale", "setupcon"):     # not in the small Debian
                (top / "usr/sbin" / name).write_text("#!/bin/sh\n")
                (top / "usr/sbin" / name).chmod(0o755)
            for d in ("etc/sudoers.d", "etc/xdg", "usr/share/wayland-sessions", "var/lib/sddm", "home/kept"):
                (top / d).mkdir(parents=True, exist_ok=True)
            (top / "etc/default/keyboard").write_text('XKBLAYOUT="us"\n')
            (top / "etc/crypttab").write_text("")
            for n in range(120):
                data = (b"%d " % n) * (20000 + 1000 * n) if n % 2 else hashlib.shake_128(b"%d" % n).digest(200000)
                (top / "home/kept" / hashlib.sha256(data).hexdigest()).write_bytes(data)
            (top / "etc/fstab").write_text("".join(f"UUID={ids[0]} {p} btrfs defaults,noatime,compress=zstd:1,subvol=/{v} 0 0\n"
                                                   for p, v in (("/", "@"), ("/home", "@home")))
                                           + f"UUID={ids[1]} /boot ext4 defaults,noatime 0 2\n")
            (top / "boot/grub").mkdir(exist_ok=True)
            (top / "boot/grub/grub.cfg").write_text(f"""serial --speed=115200
terminal_output serial
search --no-floppy --fs-uuid --set=root {ids[1]}
echo "GRUB starts Linux"
linux /vmlinuz-{LAB_KERNEL} root=UUID={ids[0]} rootflags=subvol=@ ro console=ttyS0,115200 tsc=nowatchdog
initrd /initrd.img-{LAB_KERNEL}
boot
""")
            for d in ("proc", "sys", "dev"):
                run("mount", "--bind", f"/{d}", top / d)
            script = f"""set -e; export PATH=/usr/sbin:/usr/bin LC_ALL=C.UTF-8
useradd --system --create-home --home-dir /var/lib/valcon-setup --shell /bin/sh valcon-setup
/usr/lib/valcon-setup/enable valcon-setup; chmod 600 /etc/valcon-disk/key
rm -f /initrd.img* /vmlinuz*; : > /etc/machine-id
systemctl disable apt-daily.timer apt-daily-upgrade.timer unattended-upgrades
update-initramfs -c -k all
grub-install --target=i386-pc --modules=part_msdos {whole}"""
            run("chroot", top, "bash", "-c", script)
        finally:
            for d in ("dev", "sys", "proc", "boot", "home", ""):
                if (top / d).is_mount():
                    umount(top / d)


def make_tree(a):
    """The files of the small Debian, with Valcon's Linux and without what no virtual machine here needs, which would
    only be encrypted for minutes."""
    shutil.rmtree(a.tree, ignore_errors=True)
    run("cp", "-a", a.base, a.tree)
    for f in ("boot/vmlinuz-" + LAB_KERNEL, "usr/lib/modules/" + LAB_KERNEL, "usr/share/X11/xkb", "etc/locale.gen", "usr/bin/zstd"):
        (a.tree / f).parent.mkdir(parents=True, exist_ok=True)
        run("cp", "-a", a.image / f, a.tree / f)
    for name in ("usr/share/doc", "usr/share/man", "usr/share/locale", "var/lib/apt/lists", "var/cache/apt", "usr/lib/grub/x86_64-efi*",
                 "usr/lib/modules/*/kernel/sound", "usr/lib/modules/*/kernel/net", "usr/lib/modules/*/kernel/drivers/*"):
        for f in a.tree.glob(name):
            if f.name not in DRIVERS and f.is_dir():
                shutil.rmtree(f)
    for f in a.tree.glob("boot/initrd.img-*"):
        f.unlink()
    for folder in (a.tree / "usr/lib/modules").iterdir():
        run("chroot", a.tree, "/usr/sbin/depmod", "-a", folder.name)


def cheap(top):
    file = top / "usr/lib/valcon-setup/disk.py"
    text = file.read_text()
    assert text.count('"1048576"') == 1
    file.write_text(text.replace('"1048576"', '"32768"'))


class VM(undo_test.VM):
    """A machine with one processor. disks: what follows -drive."""

    def __init__(self, work, disks, more=()):
        self.sock = work / "sock"
        shutil.rmtree(self.sock, ignore_errors=True)
        self.sock.mkdir()
        q, g, s = (self.sock / n for n in ("qmp", "agent", "serial"))
        cmd = ["qemu-system-x86_64", "-m", "768M", "-smp", "1", "-display", "none", "-nic", "none",
               "-qmp", f"unix:{q},server=on,wait=off", "-serial", f"unix:{s},server=on,wait=off",
               "-device", "virtio-serial", "-chardev", f"socket,path={g},server=on,wait=off,id=ga",
               "-device", "virtserialport,chardev=ga,name=org.qemu.guest_agent.0", *more]
        for d in disks:
            cmd += ["-drive", d]
        cmd += ["-accel", "kvm", "-cpu", "host"] if install_test.KVM else ["-accel", "tcg", "-cpu", "Westmere"]
        self.proc = subprocess.Popen(cmd)
        self.serial = self.connect(str(s))
        self.seen, self.log = "", open(work / "serial.log", "a")
        threading.Thread(target=self.listen, daemon=True).start()
        self.qmp_file = self.connect(str(q)).makefile("rw")
        self.qmp_file.readline()
        self.qmp("qmp_capabilities")
        self.agent = self.connect(str(g))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.off()

    def ask(self, command, timeout=900, **arguments):   # one processor can be busy for long
        return super().ask(command, timeout, **arguments)

    def off(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()

    def up(self, password=SECRET):
        """Wait for the system. Gives "asks" or "opens"."""
        # The agent doesn't answer before the password is given, so look for the question first.
        what = self.expect("unlock disk", "login:", "(initramfs)", timeout=150)
        if what == "(initramfs)":
            raise RuntimeError("the start stopped: " + self.seen_all()[-600:])
        if what == "unlock disk":
            time.sleep(1)
            self.serial.sendall(password.encode() + b"\n")
            if self.expect("login:", "(initramfs)", "bad password", "maximum number of tries", timeout=150) != "login:":
                raise RuntimeError("the password did not open the disk: " + self.seen_all()[-600:])
        self.wait_agent()
        return "asks" if what == "unlock disk" else "opens"

    def seen_all(self):
        self.log.flush()
        return pathlib.Path(self.log.name).read_text()[-3000:]


def follow_setup(vm, answers, step=lambda name: None):
    """Run the setup's apply as its window does. step() hears of each step."""
    text = base64.b64encode(json.dumps(answers).encode()).decode()
    vm.sh(f"rm -f /run/setup.*; (echo {text} | base64 -d | /usr/lib/valcon-setup/apply > /run/setup.log 2>&1; echo $? > /run/setup.done) >/dev/null 2>&1 &")
    known = 0
    for _ in range(3600):
        _, out = vm.sh("cat /run/setup.log; [ ! -e /run/setup.done ] || sed s/^/DONE/ /run/setup.done")
        steps = re.findall(r'"step": "([^"]*)"', out)
        for name in steps[known:]:
            step(name)
        known = len(steps)
        if done := re.search(r"DONE(\d+)", out):
            return int(done[1]), out
        time.sleep(.3)
    raise TimeoutError("the setup did not end")


def start_files(a, disk, cache={}):
    """What the start files do that GRUB finds, which doesn't replay the journal: {Linux: "asks", "opens" or a fault}."""
    found, file = {}, a.work / "initrd"
    for kernel in a.kernels:
        file.unlink(missing_ok=True)
        done = subprocess.run(["grub-fstest", "-r", "loop0,msdos1", str(disk), "cp", f"/initrd.img-{kernel}", str(file)], capture_output=True, text=True)
        if done.returncode or not file.exists():
            found[kernel] = "GRUB can't read it: " + done.stderr[-200:]
            continue
        name = hashlib.sha256(file.read_bytes()).hexdigest()
        if name not in cache:
            shutil.rmtree(a.work / "files", ignore_errors=True)
            done = subprocess.run(["unmkinitramfs", str(file), str(a.work / "files")], capture_output=True, text=True)
            top = a.work / "files" / ("main" if (a.work / "files/main").exists() else "")
            opener, table = (top / "scripts/local-top/valcon-disk").exists(), top / "cryptroot/crypttab"
            table = table.read_text() if table.exists() else ""
            cache[name] = "damaged: " + done.stderr[-200:] if done.returncode or not (top / "init").exists() else \
                "opens" if opener and not table.strip() else "asks" if "valcon UUID=" in table and not opener else f"neither: {opener} {table!r}"
        found[kernel] = cache[name]
    return found


class Judge(VM):
    """The small Debian, which opens disks after a cut."""

    def __init__(self, a):
        self.a = a
        base = a.work / "judge.img"
        if not base.exists():
            tree = a.work / "judge"
            shutil.rmtree(tree, ignore_errors=True)
            run("cp", "-a", "--reflink=always", a.tree, tree)
            for name in ("boot/", "usr/lib/modules/"):
                for f in tree.glob(name + "*" + LAB_KERNEL):
                    shutil.rmtree(f) if f.is_dir() else f.unlink()
            for source, target in ((DESKTOP / "vm/includes/etc/valcon-disk", "etc/valcon-disk"), (a.desktop / "vm", "src/repo/vm")):
                shutil.copytree(source, tree / target)
            (tree / "scripts").mkdir()
            (tree / "scripts/functions").write_text('panic() { echo "PANIC $*"; exit 1; }\nwait_for_udev() { udevadm settle; }\n')
            (tree / "src/judge.py").write_text(JUDGE)
            run("truncate", "-s", "1G", base)
            run("mkfs.ext4", "-q", "-d", tree, base)
            shutil.rmtree(tree)
        kernel, initrd = (next((a.base / "boot").glob(n)) for n in ("vmlinuz-*", "initrd.img-*"))
        super().__init__(a.work, [f"file={base},if=virtio,format=raw,cache=unsafe,snapshot=on"],
                         ["-kernel", str(kernel), "-initrd", str(initrd), "-append", "root=/dev/vda rw quiet console=ttyS0"])
        self.wait_agent()

    def judge(self, disk, kind, jobs=()):
        self.qmp("blockdev-add", **{"driver": "raw", "node-name": "cut", "file": {"driver": "file", "filename": str(disk)}, "cache": {"no-flush": True}})
        self.qmp("device_add", driver="virtio-blk-pci", drive="cut", id="cut")
        try:
            self.sh("for i in $(seq 100); do [ ! -e /dev/disk/by-partuuid/56414c43-02 ] || break; sleep .1; done; udevadm settle")
            _, out = self.sh(f"python3 /src/judge.py {kind} {shlex.quote(json.dumps(list(jobs)))}", timeout=3600)
            line = next((l for l in out.splitlines() if l.startswith("RESULT")), None)
            return json.loads(line[6:]) if line else {"error": out[-2000:]}
        finally:
            self.qmp("device_del", id="cut")
            for _ in range(100):
                try:
                    self.qmp("blockdev-del", **{"node-name": "cut"})
                    break
                except RuntimeError:
                    time.sleep(.2)
            self.sh("udevadm settle")


def record(a, disk, name, answers):
    """Start the disk and let the setup run on it. The owner writes a letter right after that."""
    work = a.work / name
    work.mkdir(exist_ok=True)
    marks = work / "marks.json"
    if a.again and marks.exists():
        r = Recording(work, disk)
        r.marks = json.loads(marks.read_text())
        return r
    with Recording(work, disk) as r:
        r.mark("on")
        with VM(a.work, [f"file={r.path},if=virtio,format=raw,cache=writeback"]) as vm:
            assert vm.up() == "opens"
            r.mark("up")
            code, out = follow_setup(vm, answers, r.mark)
            assert code == 0, out
            r.mark("done")
            code, out = vm.sh("runuser -u robin -- sh -c 'echo Dear > ~/letter; sync ~/letter'")
            assert code == 0, out
            r.mark("letter")
            time.sleep(10)
            vm.qmp("quit")
            vm.proc.wait()
    r.live.unlink()     # it is as large as the disk
    marks.write_text(json.dumps(r.marks))
    return r


WHOLE = {"whole": True, "files": 120, "state": False, "hidden": 0, "owner": True, "setup": False, "requirements": [], "slots": 1}
ENCRYPTED = {**WHOLE, "ciphers": ["aes-xts-plain64"], "public_key": False, "openers": 0, "opens": [True, False, False]}
PLAIN = {**WHOLE, "ciphers": ["cipher_null-ecb"], "public_key": True, "openers": 2, "opens": [False, False, True], "crypttab": ""}


def fault_of(a, j, after, answers=None, wanted=None, start=None):
    """Open one disk after a cut, and let the setup go on with the answers. Gives what is wrong, or None."""
    files = start_files(a, after)
    if set(files.values()) - {"asks", "opens"}:
        return files
    found = j.judge(after, files[LAB_KERNEL], [answers] if answers else [])
    before, end = found.get("start") or {}, found.get("end") or {}
    if "error" in found:
        return found["error"][-400:]
    if not before["whole"] or before["files"] != 120:
        return "files are damaged"
    if wrong := {k: before[k] for k in start or {} if before[k] != start[k]}:
        return f"after the start: {wrong}"
    if answers:
        if found.get("apply", [0])[0]:
            return "the setup stops: " + found["apply"][1][-300:]
        if wrong := {k: end[k] for k in wanted if end[k] != wanted[k]}:
            return f"after the setup: {wrong}"
        if end["volume"] < SIZE - ROOT[0] - HEADER - 1:
            return f"the volume has only {end['volume']} MiB"
        files = start_files(a, after)
        if {*files.values()} != {"opens" if end["public_key"] else "asks"}:
            return files
    return None


def real_start(a, after):
    """GRUB, Linux and the setup from the disk itself, twice. Gives what is wrong, or None."""
    try:
        with VM(a.work, [f"file={after},if=virtio,format=raw,cache=unsafe"]) as vm:
            vm.up()
            if vm.sh("[ -e /etc/sudoers.d/valcon-setup ]")[0] == 0:
                noted = vm.sh("[ -e /etc/valcon-disk/state ]")[0] == 0
                code, out = follow_setup(vm, {"disk_password": SECRET} if noted else {**ANSWERS, "disk_password": SECRET})
                if code:
                    return "the setup stops: " + out[-300:]
            vm.sh("(sleep 1; systemctl poweroff) >/dev/null 2>&1 &")
            vm.proc.wait(600)
        with VM(a.work, [f"file={after},if=virtio,format=raw,cache=unsafe"]) as vm:
            if vm.up() != "asks":
                return "the disk opens without the password"
            _, out = vm.sh("cat /home/kept/* | wc -c; cd /home/kept; for f in *; do echo $f $f; done | sed 's/ /  /' | sha256sum -c --quiet && echo same; "
                           "btrfs scrub start -B / | grep -c 'no errors found'; cryptsetup luksDump /dev/vda2 | grep -c 'null\\|eencrypt'")
            return None if out.splitlines()[1:] == ["same", "1", "0"] else out
    except (RuntimeError, TimeoutError) as e:
        return str(e)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", type=pathlib.Path, required=True)
    p.add_argument("--image", type=pathlib.Path, required=True)
    p.add_argument("--work", type=pathlib.Path, required=True)
    p.add_argument("--desktop", type=pathlib.Path, default=DESKTOP, help="the folder desktop/ of another version, to compare")
    p.add_argument("--parts", default="1234", help="1: until the encryption begins, 2: from then on, 3: starting over and real starts, 4: without encryption")
    p.add_argument("--again", action="store_true", help="use the disk and the recordings in --work")
    p.add_argument("--cuts", type=int, default=25, help="how many cuts at any moment, besides those at each change of the header")
    p.add_argument("--starts", type=int, default=5, help="how many disks start for real")
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    a.base, a.image, a.work, a.desktop = (f.resolve() for f in (a.base, a.image, a.work, a.desktop))
    a.work.mkdir(parents=True, exist_ok=True)
    a.tree, disk, began, bad, dice = a.work / "tree", a.work / "disk", time.time(), 0, random.Random(a.seed)
    (a.work / "judge.img").unlink(missing_ok=True)

    def check(name, r, cuts, test, seed=a.seed):
        nonlocal bad
        faults, cuts = {}, sorted({*cuts})
        for cut, after in r.disks_after_a_cut(cuts, seed):
            if fault := test(after):
                faults[cut] = fault
        bad += len(faults) + (not cuts)
        print(f"{'FAIL' if faults or not cuts else 'PASS'} {name}: {len(cuts) - len(faults)} of {len(cuts)} cuts ({time.time() - began:.0f} s)", flush=True)
        for cut, fault in faults.items():
            print("  ", cut, str(fault).replace("\n", " "), flush=True)

    if not a.again:
        make_tree(a)
        install(a, disk)
    a.kernels = sorted(f.name.removeprefix("vmlinuz-") for f in (a.tree / "boot").glob("vmlinuz-*"))

    r = record(a, disk, "encrypted", {**ANSWERS, "disk_password": SECRET})
    entries, part = r.entries(), ROOT[0] * MIB

    def cuts(first, last, start=0, size=SIZE * MIB):
        """The cuts right after each write to a place on the disk, and after it is written out."""
        writes = [n for n, e in enumerate(entries) if r.marks[first] <= e[0] < r.marks[last] and e[2] and start <= e[1] < start + size]
        return {n + 1 for n in writes} | {n + 2 for n in writes}

    def files_are_whole(after):
        files = start_files(a, after)
        return files if {*files.values()} - {"asks", "opens"} else None

    def header_ahead(after):
        """The first copy of the header says that a part of the disk is being encrypted, and the second doesn't yet."""
        with open(after, "rb") as f:
            f.seek(part)
            first, second = f.read(16384), f.read(16384)
        return b"in-reencryption" in first and first[16:24] > second[16:24]

    preparing, later = ("Preparing the disk", "Encrypting the disk"), ("Encrypting the disk", "done")
    half = sorted(cuts(*preparing, BOOT[0] * MIB, BOOT[1] * MIB))
    half = [half[len(half) // 3], half[-1]]       # before and after the first start files are new
    if "1" in a.parts:
        check("GRUB finds whole start files", r, cuts("on", "done", BOOT[0] * MIB, BOOT[1] * MIB), files_are_whole)
        with Judge(a) as j:
            check("The first start again, after a cut while it made the header", r, sorted(cuts("on", "up", part, HEADER * MIB))[::2],
                  lambda after: fault_of(a, j, after))
            check("While the start files change: the disk opens", r,
                  cuts(*preparing, part, 32768) | {*dice.sample(sorted(cuts(*preparing)), 15)}, lambda after: fault_of(a, j, after))
    if "2" in a.parts:
        with Judge(a) as j:
            # The hardest moment of each part of the disk, with other writes lost each time.
            tried, faults = 0, []
            for seed in range(a.seed, a.seed + 12):
                for cut, after in r.disks_after_a_cut(sorted(cuts(*later, part, 32768)), seed):
                    if header_ahead(after):
                        tried += 1
                        if fault := fault_of(a, j, after):
                            faults.append((cut, seed, fault))
            bad += len(faults) + (not tried)
            print(f"{'FAIL' if faults or not tried else 'PASS'} The header is ahead of the checksums: {tried - len(faults)} of {tried} cuts "
                  f"({time.time() - began:.0f} s)", *faults, sep="\n  ", flush=True)
            check("From then on: the disk opens, and the setup goes on to its end", r,
                  {*sorted(cuts(*later, part, 32768))[::2]} | cuts(*later, 0, MIB) | {*dice.sample(sorted(cuts(*later)), a.cuts)},
                  lambda after: fault_of(a, j, after, {"disk_password": SECRET}, ENCRYPTED))
    if "3" in a.parts:
        with Judge(a) as j:
            check("The owner starts over with another password", r, half,
                  lambda after: fault_of(a, j, after, {**ANSWERS, "disk_password": NEW_SECRET}, {**ENCRYPTED, "opens": [False, True, False]}))
            check("The owner starts over without encryption", r, half, lambda after: fault_of(a, j, after, ANSWERS, PLAIN))
        ends = sorted(cuts(*later, part, 32768))
        check("GRUB and Linux start from the disk, and the setup ends", r,
              [half[-1], *ends[1:-1:max(1, len(ends) // max(1, a.starts - 1))]][:a.starts], lambda after: real_start(a, after))
    if "4" in a.parts:
        r = record(a, disk, "plain", ANSWERS)
        entries = r.entries()
        with Judge(a) as j:
            done, letter = (sum(e[0] < r.marks[m] for e in entries) for m in ("done", "letter"))
            check("Without encryption: the account stays from the moment that the setup is done", r, range(done, letter),
                  lambda after: fault_of(a, j, after, start={"setup": False, "owner": True}))
            check("Without encryption: the letter stays from the moment that it is saved", r, range(letter, len(entries) + 1),
                  lambda after: fault_of(a, j, after, start={"setup": False, "owner": True, "letter": True}))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
