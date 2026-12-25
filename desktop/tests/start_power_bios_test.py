#!/usr/bin/env python3
"""Cut the power while finish-install puts GRUB on an MBR disk with Windows, for a computer with BIOS.

    sudo python3 start_power_bios_test.py --work DIR --root ROOT [--cuts 60] [--old REVISION]

DIR and ROOT are those of start_power_test.py. After each cut the disk must start as before, or with a GRUB
that has everything it needs: its second part behind the first sector, its modules and the start menu.
"""
import argparse, os, pathlib, subprocess, sys

import start_power_test as efi
from power_cut import MIB, SECTOR, Recording, loops, run, umount

BOOT = (200 * MIB, 300 * MIB)       # Valcon's /boot. Behind it and before it are partitions of Windows.
TABLE = "label: dos\nstart=1MiB, size=199MiB, type=7, bootable\nstart=200MiB, size=300MiB, type=83\nstart=500MiB, size=99MiB, type=7\n"
GUEST = efi.GUEST.split("efibootmgr -q -c")[0].replace("modprobe efivarfs; mount -t efivarfs efivarfs /sys/firmware/efi/efivars\n", "") + r"""
mount /dev/vdb2 /mnt; cp -a /boot/. /mnt/; umount /mnt; mount /dev/vdb2 /boot; sync
(until [ -s /boot/grub/grub.cfg ]; do sleep .1; done; echo "@MENU") &
echo "@START"
bash /finish-install bios someone /dev/vdb; echo "@ENDED $?"
echo "@DONE"; sleep 5; echo o > /proc/sysrq-trigger; sleep 60
"""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=pathlib.Path, required=True)
    p.add_argument("--root", type=pathlib.Path, required=True)
    p.add_argument("--cuts", type=int, default=60)
    p.add_argument("--old")
    a = p.parse_args()
    a.work = a.work.resolve()
    a.work.mkdir(parents=True, exist_ok=True)
    system, disk, folder = a.work / "system", a.work / "disk", a.work / "folder"
    folder.mkdir(exist_ok=True)
    efi.GUEST = GUEST
    efi.system(a, system)
    disk.unlink(missing_ok=True)
    run("truncate", "-s", 600 * MIB, disk)
    run("sfdisk", disk, input=TABLE)
    with open(disk, "r+b") as f:        # Windows' own start program
        f.write(b"\x33\xc0\x8e\xd0" + os.urandom(436))
    with loops(disk, [BOOT]) as (part,):
        run("mkfs.ext4", "-q", part)
    with Recording(a.work, disk) as r:
        text = efi.boot(a, system, r, firmware=False)
    print(text[-1500:])

    def look(image):
        """The first sector's program, the partition table, GRUB's second part, and what GRUB reads from /boot."""
        with open(image, "rb") as f:
            first = f.read(SECTOR)
            behind = f.read(MIB - SECTOR)
        with loops(image, [BOOT]) as (part,):
            run("mount", part, folder)
            try:
                grub = folder / "grub"
                files = {str(x.relative_to(grub)): x.read_bytes() for x in grub.rglob("*") if x.suffix in (".mod", ".lst", ".cfg")}
            finally:
                umount(folder)
        return first[:440], first[440:510], behind, files

    old, new = look(disk), look(r.live)
    position = {name: sum(e[0] < at for e in r.entries()) for name, at in r.marks.items()}
    changed = max(n for n, e in enumerate(r.entries()) if e[1] == 0 and e[2])        # GRUB writes it last
    print("writes and flushes before each moment:", position, "the first sector is written at", changed)
    bad = 0

    def tell(ok, words):
        nonlocal bad
        bad += not ok
        print("PASS" if ok else "FAIL", words, flush=True)

    tell("@ENDED 0" in text and new[0] != old[0], "finish-install puts GRUB in the first sector")
    tell(new[1] == old[1], "The partition table is the same")
    near = [c for c in range(max(position["START"], changed - 5), min(changed + 30, len(r.entries())))]
    cuts = sorted([*r.cuts("START", "end", a.cuts), *near * 8])
    lost, started = {}, 0
    for cut, after in r.disks_after_a_cut(cuts):
        now = look(after)
        wrong = [] if now[1] == old[1] else ["partition table"]
        if now[0] != old[0]:
            started += 1
            wrong += ["GRUB's second part"] * (now[2] != new[2]) + [f"{name}" for name in new[3] if name.endswith(".cfg") and not now[3].get(name)]
            wrong += [f"{sum(now[3].get(n) != c for n, c in new[3].items() if n.endswith('.mod'))} modules"] * any(now[3].get(n) != c for n, c in new[3].items() if n.endswith(".mod"))
        if wrong:
            lost[cut] = wrong
    tell(not lost, f"{len(cuts)} cuts of {position['ENDED'] - position['START']} writes, {started} with GRUB in the first sector, {len(lost)} moments where neither Windows nor GRUB starts"
         + "".join(f"\n  {c}: {f}" for c, f in list(lost.items())[:4] + list(lost.items())[-2:]))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
