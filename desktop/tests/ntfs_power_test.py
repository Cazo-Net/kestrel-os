#!/usr/bin/env python3
"""Cut the power while a Windows partition is made smaller. Every file on it must stay whole.

    sudo python3 ntfs_power_test.py --work DIR [--cuts 30] [--disks 1 2 3] [--plain]

See power_cut.py for DIR. --plain leaves out installer/ntfs-order.c, to see what it is good for.
Needs gcc and ntfs-3g. A cut off partition is marked for a check, which Windows does at its next start.
"""
import argparse, hashlib, pathlib, random, subprocess, sys, time

from power_cut import MIB, Recording, loops, run, umount

SOURCE = pathlib.Path(__file__).resolve().parents[1] / "installer/ntfs-order.c"
SIZE = 800 * MIB


def fill(partition, folder, dice):
    """Files with gaps between them, some folders, and data up to the end, as on a used disk."""
    run("mkntfs", "-Q", "-q", "-F", partition)
    run("ntfs-3g", partition, folder)
    for n in range(500):
        (folder / f"old{n}").write_bytes(dice.randbytes(dice.randrange(100, 2_600_000)))
    for n in dice.sample(range(500), 330):
        (folder / f"old{n}").unlink()
    for d in range(4):
        (folder / f"folder{d}").mkdir()
        for n in range(60):
            (folder / f"folder{d}/a rather long name for a file {n}").write_bytes(dice.randbytes(dice.randrange(100, 400_000)))
    umount(folder)


def files(folder):
    found = {}
    for f in folder.rglob("*"):
        try:
            found[str(f)] = hashlib.md5(f.read_bytes()).hexdigest() if f.is_file() else "folder"
        except OSError as e:
            found[str(f)] = str(e)
    return found


def look(partition, folder):
    run("ntfs-3g", "-o", "ro", partition, folder)
    try:
        return files(folder)
    finally:
        umount(folder)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=pathlib.Path, required=True)
    p.add_argument("--cuts", type=int, default=30)
    p.add_argument("--disks", type=int, nargs="+", default=[1, 2, 3], help="numbers of made-up disks")
    p.add_argument("--plain", action="store_true")
    a = p.parse_args()
    a.work = a.work.resolve()
    folder, disk, library = a.work / "folder", a.work / "disk", a.work / "ntfs-order.so"
    folder.mkdir(parents=True, exist_ok=True)
    run("gcc", "-O2", "-Wall", "-Wextra", "-shared", "-fPIC", SOURCE, "-o", library)
    bad = 0
    for seed in a.disks:
        began, dice = time.time(), random.Random(seed)
        disk.unlink(missing_ok=True)
        run("truncate", "-s", SIZE, disk)
        with loops(disk, [(0, SIZE)]) as (partition,):
            fill(partition, folder, dice)
            good = look(partition, folder)
        # At least one of these is smaller than half, where the copy of the file table's start lies.
        size = (390, 500, 440, 620)[seed % 4] * MIB
        with Recording(a.work, disk) as r, loops(r.path, [(0, SIZE)]) as (partition,):
            r.mark("start")
            # As the installer calls it, see installer-bin/ntfsresize
            run("env", *([] if a.plain else [f"LD_PRELOAD={library}"]), "ntfsresize", "-P", "--force", "--force", "-s", size, partition)
            r.mark("done")
        inside = [n for n, e in enumerate(r.entries()) if r.marks["start"] <= e[0] <= r.marks["done"]]
        cuts = sorted({*r.cuts("start", "done", a.cuts, seed), *inside[-8:]})    # the size changes at the very end
        harmed = {}
        for cut, after in r.disks_after_a_cut(cuts, seed):
            with loops(after, [(0, SIZE)]) as (partition,):
                try:
                    now = look(partition, folder)
                    lost = sum(now.get(name) != content for name, content in good.items())
                except RuntimeError as e:
                    lost = str(e)[-200:]
            if lost:
                harmed[cut] = lost
        bad += len(harmed)
        print(f"{'FAIL' if harmed else 'PASS'} disk {seed}, {SIZE // MIB} to {size // MIB} MiB, {len(good)} files, {len(inside)} writes, "
              f"{len(cuts)} cuts: {len(harmed)} harmed files {harmed or ''} ({time.time() - began:.0f} s)", flush=True)
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
