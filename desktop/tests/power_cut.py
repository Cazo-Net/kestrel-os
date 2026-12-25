"""Cut the power of a virtual disk at any moment.

A Recording keeps every write to a disk, and every request to write it out for good, while programs
of this computer use the disk. disks_after_a_cut() then gives the disk as a power cut leaves it: what
was written out is there, and of the writes after that, any part. No virtual machine is needed, so
hundreds of cuts take a minute.

Used by undo_power_test.py, backup_power_test.py, ntfs_power_test.py, partition_power_test.py,
start_power_test.py and start_power_bios_test.py. Their --work must be on Btrfs, which copies the disks
without using time or space:

    truncate -s 40G lab.img && mkfs.btrfs lab.img && mkdir lab && sudo mount lab.img lab

Needs root, qemu-storage-daemon with FUSE, and loop devices.
"""
import contextlib, os, pathlib, random, struct, subprocess, time

FLUSH, FUA, DISCARD = 1, 2, 4
SECTOR = 512
MIB = 1 << 20


def run(*command, **options):
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True, **options)
    if done.returncode:
        raise RuntimeError(f"{command}: {done.stdout[-3000:]}{done.stderr[-3000:]}")
    return done.stdout.strip()


def clone(source, target):
    pathlib.Path(target).unlink(missing_ok=True)
    run("cp", "--reflink=always", source, target)


def umount(folder):
    """A file system that runs as a program can still be busy for a moment."""
    for _ in range(50):
        if not subprocess.run(["umount", folder], capture_output=True).returncode:
            return
        time.sleep(.1)
    run("umount", folder)


@contextlib.contextmanager
def loops(image, parts):
    """Loop devices for the parts of a disk, given as [(start, size)] in bytes. Gives their names."""
    names = []
    try:
        for start, size in parts:
            names.append(run("losetup", "--show", "-f", "--offset", start, "--sizelimit", size, image))
        yield names
    finally:
        for name in names:
            run("losetup", "-d", name)


class Recording:
    """with Recording(work, disk) as r: use the file r.path as the disk. Afterwards, disk is as it was before."""

    def __init__(self, work, disk):
        self.work, self.disk = pathlib.Path(work), pathlib.Path(disk)
        self.path, self.log, self.live = (self.work / n for n in ("recorded", "log", "live"))
        self.marks = {}

    def __enter__(self):
        for f in (self.path, self.log, self.live):
            f.unlink(missing_ok=True)
        clone(self.disk, self.live)
        self.path.touch()
        self.log.touch()
        self.daemon = subprocess.Popen(
            ["qemu-storage-daemon", "--blockdev",
             f"driver=blklogwrites,node-name=d,log-sector-size={SECTOR},file.driver=file,file.filename={self.live},"
             f"log.driver=file,log.filename={self.log}",
             "--export", f"type=fuse,id=e,node-name=d,mountpoint={self.path},writable=on"])
        for _ in range(100):
            if self.path.stat().st_size:
                return self
            time.sleep(.1)
        raise RuntimeError("the recorder did not start")

    def mark(self, name):
        """Remember this moment."""
        self.marks[name] = self.log.stat().st_size

    def __exit__(self, *_):
        self.mark("end")
        self.daemon.terminate()
        self.daemon.wait()

    def entries(self):
        """[(position in the log, first byte on the disk, length, flags, where its data is in the log)]"""
        found = []
        with open(self.log, "rb") as f:
            magic, _version, number, size = struct.unpack("<QQQI", f.read(28))
            assert magic == 0x6a736677736872 and size == SECTOR
            at = SECTOR
            for _ in range(number):
                f.seek(at)
                sector, count, flags, _length = struct.unpack("<QQQQ", f.read(32))
                found.append((at, sector * SECTOR, count * SECTOR, flags, at + SECTOR))
                at += SECTOR + (0 if flags & DISCARD else count * SECTOR)
        return found

    def cuts(self, first, last, number, seed=1):
        """Positions in the list of entries between two marks, spread over the time between them."""
        found = [n for n, e in enumerate(self.entries()) if self.marks[first] <= e[0] <= self.marks[last]]
        return sorted(random.Random(seed).sample(found, min(number, len(found))))

    def disks_after_a_cut(self, cuts, seed=1, torn=False):
        """Gives (cut, disk) for each cut, a position in the list of entries.

        torn: a disk can also stop in the middle of one write, between two sectors.
        """
        dice, entries = random.Random(seed), self.entries()
        durable, disk = self.work / "durable", self.work / "after-a-cut"
        clone(self.disk, durable)
        done = 0
        with open(self.log, "rb") as log:
            def write(f, entry, luck=1):
                _, start, length, flags, data = entry
                if length and not flags & DISCARD:
                    log.seek(data)
                    content = log.read(length)
                    if luck == 1:
                        os.pwrite(f.fileno(), content, start)
                        return
                    for at in range(0, length, SECTOR):
                        if dice.random() < luck:
                            os.pwrite(f.fileno(), content[at:at + SECTOR], start + at)

            for cut in cuts:
                flushed = max((n for n in range(done, cut) if entries[n][3] & FLUSH), default=done)
                with open(durable, "r+b", buffering=0) as f:
                    for entry in entries[done:flushed]:
                        write(f, entry)
                done = flushed
                clone(durable, disk)
                luck = dice.choice((0, .5, 1))      # nothing, some or all of what the disk had not written out
                with open(disk, "r+b", buffering=0) as f:
                    for entry in entries[done:cut]:
                        if torn and not entry[3] & FUA:
                            write(f, entry, luck)
                        elif entry[3] & FUA or dice.random() < luck:
                            write(f, entry)
                yield cut, disk
        durable.unlink()
        disk.unlink(missing_ok=True)
