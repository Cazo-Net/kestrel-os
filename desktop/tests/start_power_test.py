#!/usr/bin/env python3
"""Cut the power while finish-install puts Valcon's start files beside those of Windows.

    sudo python3 start_power_test.py --work DIR --root ROOT [--cuts 150] [--old REVISION] [--full]

Runs the real finish-install in a virtual machine with UEFI firmware, on an EFI partition as Windows makes
it, then replays the power cuts without it. After each cut, every file of Windows must be whole, also when
Windows then writes a file and Valcon is installed again, and the firmware may know Valcon only when all
its start files are there.

See power_cut.py for DIR. ROOT is a small Debian from undo_base.sh, with these packages added:
shim-signed grub-efi-amd64-signed efibootmgr os-prober, without grub-pc, and with grub-efi-amd64_*.deb in
/usr/share/valcon/grub-packages. Stand-ins take the place of what only the full image has.
--old tests the installer as it was in this git revision. --full tries an EFI partition with 2 MB free.
"""
import argparse, hashlib, pathlib, random, re, subprocess, sys, threading, time

from power_cut import MIB, SECTOR, Recording, loops, run

DESKTOP = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DESKTOP / "installer/includes/usr/share/valcon"))
import windows_disks
FINISH, MOUNT = "installer/includes/usr/share/valcon/finish-install", "installer/includes/etc/calamares/modules/mount.conf"
START, SIZE = MIB, 100 * MIB            # of the EFI partition
OWN = ("valcon/shimx64.efi", "valcon/grubx64.efi", "valcon/grub.cfg", "debian/grub.cfg")
GUEST = r"""#!/bin/bash
export PATH=/usr/sbin:/usr/bin LC_ALL=C.UTF-8
exec > /dev/ttyS0 2>&1
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev; mount -t tmpfs run /run
modprobe efivarfs; mount -t efivarfs efivarfs /sys/firmware/efi/efivars
modprobe vfat; modprobe nls_ascii; modprobe nls_cp437
/lib/systemd/systemd-udevd --daemon; udevadm trigger; udevadm settle
mount -o remount,rw /
efibootmgr -q -c -d /dev/vdb -p 1 -L "Windows Boot Manager" -l '\EFI\Microsoft\Boot\bootmgfw.efi'
efibootmgr -q -c -d /dev/vdb -p 1 -L valcon -l '\EFI\old.efi'      # of an earlier installation
efibootmgr -q -o "$(efibootmgr | sed -n 's/^Boot\(....\)\* Windows.*/\1/p')"
mkdir -p /boot/efi; mount -o OPTIONS /dev/vdb1 /boot/efi
(until [ -s /boot/grub/grub.cfg ]; do sleep .1; done; echo "@MENU") &
echo "@START"
bash /finish-install efi someone; echo "@ENDED $?"
efibootmgr
echo "@UPDATE"; grub-install --target=x86_64-efi; efibootmgr     # as an update of GRUB does
# What a cut leaves is told by the recording. Nothing is written out here.
echo "@DONE"; sleep 5; echo o > /proc/sysrq-trigger; sleep 60
"""


def old_or_new(path, revision):
    if revision:
        return run("git", "-C", DESKTOP, "show", f"{revision}:desktop/{path}") + "\n"
    return (DESKTOP / path).read_text()


def system(a, disk):
    """The disk of the new system, before finish-install."""
    root = a.work / "root"
    run("rm", "-rf", root)
    run("cp", "-a", "--reflink=auto", a.root, root)

    def write(name, text, mode=0o755):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).unlink(missing_ok=True)
        (root / name).write_text(text)
        (root / name).chmod(mode)

    options = re.search(r"filesystem: efi\n\s+options: \[ (.*) \]", old_or_new(MOUNT, a.old))[1].replace(" ", "")
    write("guest", GUEST.replace("OPTIONS", options))
    write("finish-install", old_or_new(FINISH, a.old))
    write("etc/default/keyboard", "XKBLAYOUT=us\n", 0o644)
    write("usr/share/grub/themes/valcon/theme.txt", "", 0o644)
    write("etc/default/grub.d/valcon.cfg", 'GRUB_DISTRIBUTOR="Valcon OS"\n', 0o644)
    write("etc/fstab", "", 0o644)
    # Removing packages that aren't there would fail. Installing GRUB is real.
    run("mv", root / "usr/bin/apt-get", root / "usr/bin/apt-get.real")
    write("usr/bin/apt-get", '#!/bin/sh\ncase $1 in install) exec apt-get.real "$@" ;; esac\n')
    for tool in ("sfdisk", "ntfsresize", "dpkg-divert"):    # finish-install takes the first two away
        write(f"usr/sbin/{tool}", "#!/bin/sh\n")
    write("usr/bin/dpkg-divert", "#!/bin/sh\n")
    (root / "usr/share/valcon").mkdir(exist_ok=True)
    run("chroot", root, "sh", "-c", "useradd -m someone; useradd -r sddm; mkdir -p /var/lib/libvirt; ln -sf /proc/mounts /etc/mtab")
    kernel = next((root / "boot").glob("vmlinuz-*")), next((root / "boot").glob("initrd.img-*"))
    for source, target in zip(kernel, ("kernel", "initrd")):
        run("cp", source, a.work / target)
    disk.unlink(missing_ok=True)
    run("truncate", "-s", "3G", disk)
    run("sfdisk", disk, input="label: gpt\nstart=1MiB, size=3000MiB, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4\n")
    run("mkfs.ext4", "-q", "-F", "-E", f"offset={MIB}", "-d", root, disk, "3000M")
    run("rm", "-rf", root)


def efi_partition(disk, folder, full):
    """As Windows has it: its start program, its settings, and many small files. Gives {name: checksum}."""
    dice, part = random.Random(1), disk.with_suffix(".part")
    run("rm", "-rf", folder, disk, part)
    files = {"Microsoft/Boot/bootmgfw.efi": 2_900_000, "Microsoft/Boot/BCD": 65_536, "Boot/bootx64.efi": 2_900_000}
    files.update({f"Microsoft/Boot/{n:02}/bootmgfw.efi.mui": dice.randrange(40_000, 100_000) for n in range(40)})
    files.update({f"Microsoft/Boot/Fonts/font{n}.ttf": dice.randrange(100_000, 3_000_000) for n in range(12)})
    for name, size in files.items():
        (folder / "EFI" / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / "EFI" / name).write_bytes(dice.randbytes(size))
    run("truncate", "-s", SIZE, part)
    run("mkfs.vfat", "-F", "32", "-s", "2", part)
    if full:
        used = sum(size + 2048 for size in files.values())
        (folder / "EFI/Microsoft/filler").write_bytes(dice.randbytes(SIZE - used - 3 * MIB))
    run("mcopy", "-s", "-i", part, folder / "EFI", "::/")
    run("truncate", "-s", 200 * MIB, disk)
    run("sfdisk", disk, input="label: gpt\nstart=1MiB, size=100MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B\n")
    run("dd", f"if={part}", f"of={disk}", "bs=1M", "seek=1", "conv=notrunc")
    part.unlink()
    return look(disk, folder)


def look(disk, folder, start=START):
    """{name: checksum} of every file on the EFI partition."""
    run("rm", "-rf", folder)
    folder.mkdir()
    subprocess.run(["mcopy", "-s", "-n", "-Q", "-i", f"{disk}@@{start}", "::/EFI", folder], capture_output=True)
    return {str(f.relative_to(folder / "EFI")).lower(): hashlib.md5(f.read_bytes()).hexdigest() for f in folder.rglob("*") if f.is_file()}


def install_again(part, before, folder):
    """The next start of the installer, after Windows has written a file, as its updates do. Gives the files of Windows that suffer."""
    new, own = folder.with_name("new"), folder.with_name("own")
    new.write_bytes(random.Random(2).randbytes(3_000_000))
    own.write_bytes(bytes(5000))
    run("mcopy", "-i", part, new, "::/EFI/Microsoft/Boot/new.efi")
    if windows_disks.is_crossed(part):      # the installer refuses
        return []
    whole = look(part, folder, 0)
    for name in ("valcon/shimx64.efi", "valcon/grubx64.efi", "valcon/mmx64.efi", "valcon/fbx64.efi", "debian/grub.cfg"):    # written again
        subprocess.run(["mcopy", "-o", "-i", part, own, f"::/EFI/{name}"], capture_output=True, stdin=subprocess.DEVNULL)
    now = look(part, folder, 0)
    return [name for name, content in {**whole, **before}.items() if not name.startswith(("valcon/", "debian/")) and now.get(name) != content]


def boot(a, disk, r, firmware=True):
    variables, serial = a.work / "vars.fd", a.work / "serial"
    run("cp", "/usr/share/OVMF/OVMF_VARS_4M.fd", variables)
    serial.unlink(missing_ok=True)
    vm = subprocess.Popen(["qemu-system-x86_64", "-M", "q35", "-cpu", "max", "-m", "1200", "-smp", "1", "-display", "none", "-net", "none", "-no-reboot",
                           *(["-drive", "if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd",
                              "-drive", f"if=pflash,format=raw,file={variables}"] if firmware else []),
                           "-drive", f"if=virtio,format=raw,file={disk},cache=unsafe", "-drive", f"if=virtio,format=raw,file={r.path}",
                           "-kernel", a.work / "kernel", "-initrd", a.work / "initrd", "-serial", f"file:{serial}",
                           "-append", "root=/dev/vda1 rw console=ttyS0 quiet init=/guest"])
    began, r.times = time.time(), {}
    try:
        while vm.poll() is None and time.time() - began < 3000:
            text = serial.read_text(errors="replace") if serial.exists() else ""
            for name in ("START", "MENU", "ENDED", "DONE"):
                if f"@{name}" in text and name not in r.marks:
                    r.mark(name)
                    r.times[name] = time.time()
            # The moment from which the firmware starts Valcon first
            if "START" in r.marks and "entry" not in r.marks and "\\EFI\\valcon".encode("utf-16-le") in variables.read_bytes().replace(b"\xff", b""):
                r.mark("entry")
                r.times["entry"] = time.time()
            time.sleep(.01)
    finally:
        vm.kill()
        vm.wait()
    text = serial.read_text(errors="replace")
    if "DONE" not in r.marks:
        raise RuntimeError(text[-3000:])
    return text[text.index("@START"):]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=pathlib.Path, required=True)
    p.add_argument("--root", type=pathlib.Path, required=True)
    p.add_argument("--cuts", type=int, default=150)
    p.add_argument("--old")
    p.add_argument("--full", action="store_true")
    a = p.parse_args()
    a.work = a.work.resolve()
    a.work.mkdir(parents=True, exist_ok=True)
    disk, efi, folder = a.work / "system", a.work / "efi", a.work / "files"
    system(a, disk)
    before = efi_partition(efi, folder, a.full)
    with Recording(a.work, efi) as r:
        text = boot(a, disk, r)
    print(text)
    bad = 0

    def tell(ok, words):
        nonlocal bad
        bad += not ok
        print("PASS" if ok else "FAIL", words, flush=True)

    entries = r.entries()
    position = {name: sum(e[0] < at for e in entries) for name, at in r.marks.items()}
    print("writes and flushes before each moment:", position)
    code = re.search(r"@ENDED (\d+)", text)[1]
    for text, when in zip(text.split("@UPDATE"), ("", " after an update of GRUB")):
        order = re.search(r"BootOrder: (\S+)", text)[1].split(",")
        names = dict(re.findall(r"Boot(\w{4})\*? ([^\t\n]*)", text))
        found = [names.get(n) for n in order]
        tell(a.full or found[0] == "valcon" and found.count("Windows Boot Manager") == 1 == list(names.values()).count("valcon"),
             f"The firmware starts Valcon first, has it once, and still has Windows{when}: {found}")
    tell((code != "0") == a.full, f"finish-install ended with {code}")

    if "entry" in r.times:
        wait = r.times["MENU"] - r.times["entry"]
        tell(wait <= 0, f"The start menu is there {abs(wait):.0f} s {'after' if wait > 0 else 'before'} the firmware starts Valcon")

    first = position["START"]
    cuts = sorted([*r.cuts("START", "ENDED", a.cuts), position["ENDED"]] * 4)    # each time, other writes are there
    lost, early, later, crossed = {}, {}, {}, 0
    final = look(r.live, folder)
    for cut, after in r.disks_after_a_cut(cuts):
        now = look(after, folder)
        missing = [name for name, content in before.items() if now.get(name) != content]
        if missing:
            lost[cut] = missing[:3]
        with loops(after, [(START, SIZE)]) as (part,):
            crossed += windows_disks.is_crossed(part)
            if not a.full and (names := install_again(part, before, folder)):
                later[cut] = names[:3]
        if "entry" in position and cut >= position["entry"]:
            early[cut] = {name: now.get(name) for name in OWN}
    # An update of GRUB may write its settings in other words, so of those only an empty or missing file counts.
    nothing = None, hashlib.md5(b"").hexdigest()
    early = {cut: [n for n, c in found.items() if c in nothing or n.endswith(".efi") and c != final[n]] for cut, found in early.items()}
    print(f"After {crossed} of {len(cuts)} cuts the installer asks for a repair of the EFI partition first")
    known, early = len(early), {cut: names for cut, names in early.items() if names}
    for faults, words in ((lost, "files of Windows are lost"), (later, "installing again harms a file of Windows"),
                          (early, f"the firmware starts Valcon without its files (of {known} cuts after it knew Valcon)")):
        tell(not faults, f"{len(cuts)} cuts of {position['ENDED'] - first} writes, {len(faults)} where {words}" + "".join(f"\n  {c}: {f}" for c, f in list(faults.items())[:4]))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
