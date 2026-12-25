#!/usr/bin/env python3
"""Compare two builds of the desktop image, file by file, and say exactly what differs.

    sudo ./compare_images.py FIRST.iso SECOND.iso      (needs xorriso)

The same image gives the same checksum. When it doesn't, this opens both, read-only, and compares every
file in the image and in the system that it holds: kind, owner, rights, time, links, extended attributes
and content. It ends with 0 only when the two images are the same byte for byte.
"""
import concurrent.futures
import contextlib
import hashlib
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SYSTEM = "live/filesystem.squashfs"


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def xorriso(image, *command):
    return subprocess.run(["xorriso", "-indev", image, *command], check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout


@contextlib.contextmanager
def opened(image):
    """The files of the image without the system, and the system in it, as two folders."""
    # Each line is "File data lba: EXTENT , START , BLOCKS , SIZE , NAME". A file over 4 GB has more than one.
    extents = [[int(n) for n in line.split(":", 1)[1].split(",")[1:3]]
               for line in xorriso(image, "-find", f"/{SYSTEM}", "-exec", "report_lba", "--").splitlines() if line.startswith("File data lba:")]
    assert extents and all(a + n == b for (a, n), (b, _) in zip(extents, extents[1:])), f"{SYSTEM} is not in one piece in {image}"
    with tempfile.TemporaryDirectory(prefix="valcon-compare-") as folder:
        files, system = Path(folder, "files"), Path(folder, "system")
        system.mkdir()
        # Not every system can mount an ISO, so the few other files are copied out.
        xorriso(image, "-rm", f"/{SYSTEM}", "--", "-osirrox", "on", "-extract", "/", files, "-rollback_end")
        offset, size = extents[0][0] * 2048, sum(n for _, n in extents) * 2048
        subprocess.run(["mount", "-t", "squashfs", "-o", f"ro,loop,offset={offset},sizelimit={size}", image, system], check=True)
        try:
            yield files, system
        finally:
            subprocess.run(["umount", system], check=True)


def entries(root):
    """Each path below root with what lstat says about it."""
    found, todo = {}, [""]
    while todo:
        folder = todo.pop()
        with os.scandir(root / folder) as listing:
            for entry in listing:
                path = f"{folder}/{entry.name}" if folder else entry.name
                found[path] = entry.stat(follow_symlinks=False)
                if entry.is_dir(follow_symlinks=False):
                    todo.append(path)
    return found


def attributes(path):
    try:
        return {name: os.getxattr(path, name, follow_symlinks=False) for name in os.listxattr(path, follow_symlinks=False)}
    except OSError:
        return {}


def difference(a, b, one, two):
    """In what the file A differs from the file B, as a list of words."""
    if stat.S_IFMT(one.st_mode) != stat.S_IFMT(two.st_mode):
        return ["kind"]
    found = []
    if one.st_mode != two.st_mode:
        found.append("rights")
    if (one.st_uid, one.st_gid) != (two.st_uid, two.st_gid):
        found.append("owner")
    if int(one.st_mtime) != int(two.st_mtime):
        found.append("time")
    if stat.S_ISREG(one.st_mode):
        if one.st_nlink != two.st_nlink:
            found.append("hard links")
        if one.st_size != two.st_size or digest(a) != digest(b):
            found.append("content")
    elif stat.S_ISLNK(one.st_mode):
        if os.readlink(a) != os.readlink(b):
            found.append("link")
    elif one.st_rdev != two.st_rdev:
        found.append("device")
    if attributes(a) != attributes(b):
        found.append("attributes")
    return found


def compare(first, second, name):
    """Print the differences between two folders, and return how many there are."""
    one, two = entries(first), entries(second)
    lines = [f"only in the first: {path}" for path in one.keys() - two.keys()]
    lines += [f"only in the second: {path}" for path in two.keys() - one.keys()]
    both = sorted(one.keys() & two.keys())
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        for path, found in zip(both, pool.map(lambda p: difference(first / p, second / p, one[p], two[p]), both)):
            if found:
                lines.append(f"{', '.join(found)}: {path}")
    print(f"{name}: {len(both)} files and folders in both, {len(lines)} differences")
    for line in sorted(lines):
        print("  " + line)
    return len(lines)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    images = [Path(p) for p in sys.argv[1:]]
    sums = [digest(p) for p in images]
    for path, value in zip(images, sums):
        print(value, path)
    if sums[0] == sums[1]:
        print("The two images are the same, byte for byte.")
        return 0
    with opened(images[0]) as (files, system), opened(images[1]) as (files2, system2):
        count = compare(files, files2, "The image without the system")
        count += compare(system, system2, "The system in it")
    if not count:
        print("Every file is the same. What differs lies outside of the files: their order, or how they are packed.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
