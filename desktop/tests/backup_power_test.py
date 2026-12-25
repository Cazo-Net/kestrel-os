#!/usr/bin/env python3
"""Cut the power during and after a backup and a restore, with the real Valcon Backup and Borg.

    sudo python3 backup_power_test.py --system DIR --work DIR [--disk ext4|btrfs|exfat|ntfs] [--cuts 18]

--system is the unpacked filesystem.squashfs of a Valcon image, or any Debian with borgbackup and
bubblewrap. Valcon Backup itself comes from this folder. See power_cut.py for --work. The backup disk
and the home folder are two partitions of one recorded disk, so both stop at the same moment.
"""
import argparse, json, pathlib, subprocess, sys, time

from power_cut import MIB, Recording, loops, run, umount

APPS = pathlib.Path(__file__).resolve().parents[1] / "apps/includes/usr/lib/valcon-apps"
PARTS = [(0, 1300 * MIB), (1300 * MIB, 700 * MIB)]
DISKS = {   # how to make, mount and check it
    "ext4": (["mkfs.ext4", "-q"], ["mount"], None),
    "btrfs": (["mkfs.btrfs", "-q"], ["mount"], None),
    "exfat": (["mkfs.exfat", "-q"], ["mount.exfat-fuse"], ["fsck.exfat", "-y"]),
    "ntfs": (["mkntfs", "-Q", "-q", "-F"], ["ntfs-3g"], ["ntfsfix"]),
}
BEGIN = """
import hashlib, json, pathlib, random, shutil, sys
sys.path.insert(0, "/mnt/code")
from valcon_backup import borg, places, restore, worker
home = pathlib.Path("/mnt/home")
own = home / "Documents"
repo = borg.Repo(places.Address("/mnt/usb/Valcon Backup"), "secret phrase", 5)
config = {"id": "abcd1234", "folders": ["/mnt/home"], "target": {}}

def files(top):
    return {str(f.relative_to(top)): hashlib.sha256(f.read_bytes()).hexdigest() for f in top.rglob("*") if f.is_file()}

def work(n):
    dice = random.Random(n)
    own.mkdir(exist_ok=True)
    for i in range(150):
        (own / f"{n}-{i}").write_bytes(dice.randbytes(dice.randrange(1000, 300000)))
    for i in range(10):
        (own / f"1-{i}").write_bytes(b"changed %d" % n)

def result(value):
    print("RESULT" + json.dumps(value))
"""
FIRST = "work(1); repo.create_repository(); worker.back_up(repo, config); result(files(own))"
SECOND = "work(2); worker.back_up(repo, config); result(files(own))"
AFTER_BACKUP = """
try:
    before = files(own)
    kept = len(repo.archives())
    worker.back_up(repo, config)
    repo.run("check", "--verify-data")
    found = []
    for archive in (repo.archives()[-1], repo.archives()[0]):    # they come newest first
        place = home / ".try"
        place.mkdir()
        repo.extract(archive["name"], [], place)
        found.append(files(place / "files/mnt/home/Documents"))
        restore.remove(place)
    result([kept, *found, before])
except borg.BorgError as e:
    result(f"{e.kind}: {e}")
"""
# Some files are gone, and others hold newer work of the owner, which a restore must never touch.
LOSE = """
for i in range(60, 150):
    (own / f"1-{i}").unlink()
for i in range(60):
    (own / f"1-{i}").write_bytes(b"my own work %d " % i * (1 + i * 300))
result(files(own))
"""
RESTORE = "done = restore.restore(repo, repo.archives()[0], [], False); result([done['failed'], files(own)])"
AFTER_RESTORE = f"now = files(own); {RESTORE}; result(now)"


class Lab:
    def __init__(self, a):
        self.a = a
        self.usb, self.home, self.root = (a.work / n for n in ("usb", "home", "root"))
        for d in (self.usb, self.home, self.root):
            d.mkdir(parents=True, exist_ok=True)

    def python(self, code, partitions, then=None):
        """Run code on the two partitions, inside --system, and then then(). Gives what it passed to result()."""
        _, mount, check = DISKS[self.a.disk]
        if check:
            subprocess.run([*check, partitions[0]], capture_output=True)    # as the system does before it opens one
        run(*mount, partitions[0], self.usb)
        run("mount", partitions[1], self.home)
        try:
            done = subprocess.run(["unshare", "--mount", "--pid", "--fork", "--net", "--propagation", "private", "bash", "-c", f"""set -e
mount --bind {self.a.system} {self.root}; mount --make-private {self.root}; cd {self.root}
mount -t proc proc proc; mount --rbind /dev dev; for d in run tmp mnt; do mount -t tmpfs t $d; done
mkdir mnt/usb mnt/home mnt/code run/old
mount --rbind {self.usb} mnt/usb; mount --bind {self.home} mnt/home; mount --bind {APPS} mnt/code
pivot_root . run/old; umount -l /run/old
exec env -i PATH=/usr/sbin:/usr/bin HOME=/mnt/home XDG_RUNTIME_DIR=/run python3 -B -c "$1" """, "x", BEGIN + code],
                                  capture_output=True, text=True)
            found = [line for line in done.stdout.splitlines() if line.startswith("RESULT")]
            if not found:
                raise RuntimeError((done.stdout + done.stderr)[-3000:])
            if then:
                then()
            return [json.loads(line[6:]) for line in found]
        finally:
            umount(self.home)
            umount(self.usb)

    def cuts(self, r, code, cuts):
        for cut, after in r.disks_after_a_cut(cuts):
            with loops(after, PARTS) as partitions:
                yield cut, self.python(code, partitions)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--system", type=pathlib.Path, required=True)
    p.add_argument("--work", type=pathlib.Path, required=True)
    p.add_argument("--disk", choices=DISKS, default="ext4")
    p.add_argument("--cuts", type=int, default=18)
    a = p.parse_args()
    a.system, a.work = a.system.resolve(), a.work.resolve()
    lab, disk, began, bad = Lab(a), a.work / "disk", time.time(), 0

    def report(name, faults, number):
        nonlocal bad
        bad += len(faults)
        print(f"{'FAIL' if faults else 'PASS'} {name}: {number - len(faults)} of {number} cuts ({time.time() - began:.0f} s)", flush=True)
        for cut, fault in faults.items():
            print("  ", cut, fault)

    disk.unlink(missing_ok=True)
    run("truncate", "-s", sum(PARTS[-1]), disk)
    with loops(disk, PARTS) as partitions:
        run(*DISKS[a.disk][0], partitions[0])
        run("mkfs.btrfs", "-q", partitions[1])
        first, = lab.python(FIRST, partitions)

    with Recording(a.work, disk) as r, loops(r.path, PARTS) as partitions:
        r.mark("start")
        second, = lab.python(SECOND, partitions)
        r.mark("done")
    faults, cuts = {}, r.cuts("start", "done", a.cuts)
    for cut, (found,) in lab.cuts(r, AFTER_BACKUP, cuts):
        if isinstance(found, str):
            faults[cut] = found
        elif found[1] != first or found[2] != found[3] or found[0] not in (1, 2):
            faults[cut] = f"{found[0]} backups, the first one whole: {found[1] == first}, the newest one: {found[2] == found[3]}"
    report(f"backup on {a.disk}: it goes on, and every backup is whole", faults, len(cuts))

    with loops(disk, PARTS) as partitions:
        own, = lab.python(LOSE, partitions)
    with Recording(a.work, disk) as r, loops(r.path, PARTS) as partitions:
        def then():     # the disks stay in use for some seconds
            r.mark("done")
            time.sleep(8)
            r.mark("later")
        r.mark("start")
        (failed, end), = lab.python(RESTORE, partitions, then)
    assert not failed and {*first.values(), *own.values()} <= {*end.values()}, "the restore itself"
    cuts = r.cuts("start", "done", a.cuts)
    lost, unfinished = {}, {}
    for cut, ((failed, again), now) in lab.cuts(r, AFTER_RESTORE, cuts):
        if missing := {*own.values()} - {*now.values()}:
            lost[cut] = f"{len(missing)} files of the owner"
        if failed or {*end.values()} - {*again.values()}:
            unfinished[cut] = f"failed {failed}, missing {len({*end.values()} - {*again.values()})}"
    report("restore: the owner's newer files stay", lost, len(cuts))
    report("restore: the next one finishes it", unfinished, len(cuts))

    # The moment of "done" itself is the hardest: nothing may still wait to be written.
    cuts = sorted({sum(e[0] < r.marks["done"] for e in r.entries()), *r.cuts("done", "later", a.cuts)})
    missing = {}
    for cut, (now,) in lab.cuts(r, "result(files(own))", cuts):
        if now != end:
            missing[cut] = f"{len(end.items() - now.items())} files"
    report('restore: after "done", all of it is there', missing, len(cuts))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
