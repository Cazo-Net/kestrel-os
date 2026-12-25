#!/usr/bin/env python3
"""Cut the power while the installer changes the partition table. Windows must stay in it, as it was or smaller.

    sudo python3 partition_power_test.py --work DIR [--sfdisk PATH] [--cuts 400]

See power_cut.py for DIR. The calls are those of KDE's partition library 24.12, which Calamares uses,
for "Install beside Windows": see its sfdiskpartitiontable.cpp, resizeoperation.cpp and newoperation.cpp.
They go through installer-bin/sfdisk, as in the installer. The NTFS file system is already smaller then,
which ntfs_power_test.py tests. --sfdisk is the real sfdisk, best that of Debian 13.
"""
import argparse, json, pathlib, struct, subprocess, sys, zlib

from power_cut import MIB, SECTOR, Recording, loops, run

STAND_IN = pathlib.Path(__file__).resolve().parents[1] / "installer/includes/usr/share/valcon/installer-bin/sfdisk"
SIZE = 60 * 1024 * MIB
LINUX = {"gpt": "0FC63DAF-8483-4772-8E79-3D69D8477DE4", "dos": "83"}
# As Windows lays out a disk, in MiB. C: is the number in WINDOWS.
TABLES = {
    "gpt": """label: gpt
start=1MiB, size=100MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="EFI system partition", attrs="GUID:63"
start=101MiB, size=16MiB, type=E3C9E316-0B5C-4DB8-817D-F92DF00215AE, name="Microsoft reserved partition", attrs="GUID:63"
start=117MiB, size=60000MiB, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name="Basic data partition", attrs="GUID:60"
start=60117MiB, size=600MiB, type=DE94BBA4-06D1-4D40-A16A-BFD50179D6AC, attrs="RequiredPartition GUID:63"
""",
    "dos": """label: dos
start=1MiB, size=500MiB, type=7, bootable
start=501MiB, size=60000MiB, type=7
"""}
WINDOWS = {"gpt": 3, "dos": 2}


def install(sfdisk, disk, kind):
    """What the installer asks sfdisk to do, in this order."""
    def call(*arguments, text=""):
        return run(sfdisk, *arguments, input=text)

    number, new = WINDOWS[kind], len(partitions(sfdisk, disk)) + 1
    start = (117 if kind == "gpt" else 501) * MIB // SECTOR
    size, end = 30_000 * MIB // SECTOR + 777, start + 60_000 * MIB // SECTOR    # the divider stops anywhere
    boot, boot_size = start + size + 1, 2048 * MIB // SECTOR
    call("--force", disk, "-N", number, text=f"start={start} size={size}\nY\n")
    for n, (name, first, length) in enumerate((("valcon-boot", boot, boot_size), ("valcon", boot + boot_size, end - boot - boot_size)), new):
        call("--force", "--append", disk, text=f"start={first} size={length}\nwrite\n")
        if kind == "gpt":
            call("--part-label", disk, n, name)
        call("--part-type", disk, n, LINUX[kind])
        if kind == "dos" and n == new:
            call("--activate", disk, n)
    return size


def partitions(sfdisk, disk):
    done = subprocess.run([sfdisk, "--json", disk], capture_output=True, text=True)
    if done.returncode:
        return []
    return [{k: v for k, v in p.items() if k != "node"} for p in json.loads(done.stdout)["partitiontable"].get("partitions", [])]


def copies(disk):
    """Whether the first and the second copy of a GPT are whole."""
    def whole(f, sector):
        f.seek(sector * SECTOR)
        header = f.read(SECTOR)
        if header[:8] != b"EFI PART":
            return False
        crc, = struct.unpack_from("<I", header, 16)
        at, number, size, entries = struct.unpack_from("<QIII", header, 72)
        f.seek(at * SECTOR)
        return zlib.crc32(header[:16] + bytes(4) + header[20:92]) == crc and zlib.crc32(f.read(number * size)) == entries

    with open(disk, "rb") as f:
        return whole(f, 1), whole(f, SIZE // SECTOR - 1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--work", type=pathlib.Path, required=True)
    p.add_argument("--sfdisk", default="sfdisk")
    p.add_argument("--cuts", type=int, default=400)
    a = p.parse_args()
    a.work = a.work.resolve()
    a.work.mkdir(parents=True, exist_ok=True)
    disk, sfdisk = a.work / "disk", a.work / "sfdisk"
    sfdisk.write_text(STAND_IN.read_text().replace("/usr/sbin/sfdisk.distrib", a.sfdisk))
    sfdisk.chmod(0o755)
    bad = 0
    for kind, table in TABLES.items():
        disk.unlink(missing_ok=True)
        run("truncate", "-s", SIZE, disk)
        run(a.sfdisk, disk, input=table)
        before, number = partitions(a.sfdisk, disk), WINDOWS[kind]
        with Recording(a.work, disk) as r, loops(r.path, [(0, SIZE)]) as (device,):
            r.mark("start")
            size = install(sfdisk, device, kind)
            r.mark("done")
            after = partitions(a.sfdisk, device)
        smaller = [{**q, "size": size} if n == number else q for n, q in enumerate(before, 1)]
        ok = after[:len(before)] == smaller and len(after) == len(before) + 2
        print(f"{'PASS' if ok else 'FAIL'} {kind}: Windows' partitions are the same but for the size {'' if ok else after}")
        bad += not ok
        # Each cut several times: every time, other sectors of the write that was going on are there.
        cuts = sorted(r.cuts("start", "done", a.cuts) * 8)
        harmed, first, second = {}, 0, 0
        for cut, after in r.disks_after_a_cut(cuts, torn=True):
            if partitions(a.sfdisk, after)[:len(before)] not in (before, smaller):
                harmed[cut] = partitions(a.sfdisk, after)
            if kind == "gpt":
                one, two = copies(after)
                first, second = first + (not one), second + (not two)
        bad += bool(harmed)
        print(f"{'FAIL' if harmed else 'PASS'} {kind}: {len(cuts)} cuts in {len(set(cuts))} moments, {len(harmed)} moments without Windows' partitions "
              + (f"(the first copy of the table was broken {first} times, the second {second} times)" if kind == "gpt" else "")
              + "".join(f"\n  {cut}: {found}" for cut, found in list(harmed.items())[:3]), flush=True)
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
