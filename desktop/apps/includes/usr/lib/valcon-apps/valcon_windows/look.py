"""What a file for Windows is, by its content and not by its name. The file is only read, and all of it is hostile."""
import hashlib
import os
import pathlib
import re
import stat
import struct

from valcon_store import windows

MSI = bytes.fromhex("d0cf11e0a1b11ae1")


def read(path, size):
    """The first bytes of a usual file. A pipe or a device would make the store wait forever."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(fd, "rb") as file:
        about = os.fstat(fd)
        if not stat.S_ISREG(about.st_mode):
            raise OSError("not a file")
        return file.read(size), about.st_size


def key(path):
    """The same program is known again after it was moved or renamed."""
    start, size = read(path, 1 << 20)
    return hashlib.sha256(start + str(size).encode()).hexdigest()[:24]


def look(path):
    """A dictionary with "run" ("exe" or "msi"). "stop" says in words why it can't run here. Empty if it isn't for Windows."""
    try:
        head, _size = read(path, 1 << 16)
    except (OSError, ValueError):
        return {}
    if head[:8] == MSI and str(path).lower().endswith(".msi"):
        return {"run": "msi"}
    if head[:2] != b"MZ":
        return {}
    facts = {"run": "exe"}
    at = struct.unpack_from("<I", head, 60)[0] if len(head) >= 64 else 0
    header = head[at:at + 400]
    if header[:2] == b"NE":
        return {**facts, "stop": "It is made for Windows 3. Windows itself can't run such programs any more."}
    if header[:4] != b"PE\0\0" or len(header) < 120:
        return {**facts, "stop": "It is made for DOS. The app DOSBox can run it."}
    machine, flags, subsystem = (struct.unpack_from("<H", header, place)[0] for place in (4, 22, 24 + 68))
    if machine not in (0x14C, 0x8664):
        return {**facts, "stop": "It is made for another kind of processor."}
    if flags & 0x2000:
        return {**facts, "stop": "It is only a part of a program. Open the program itself."}
    if subsystem == 1:
        return {**facts, "stop": "It is a driver, and drivers for Windows work only in Windows."}
    facts["bits"], facts["console"] = 32 if machine == 0x14C else 64, subsystem == 3
    return facts


def same_name(title):
    """Only letters and digits, because a program's next version writes its name a little differently."""
    return re.sub(r"[^\w+]|_", "", title.lower())


def product(path):
    """The name of the program, which its next version has too."""
    names = (windows.words(name) for name in (windows.product(path), os.path.basename(path)))
    return next(filter(None, (same_name(" ".join(word for word in name if word not in windows.ABOUT)) for name in names)), "")


def imports(path):
    """The libraries that a program names as needed, in small letters."""
    data, _size = read(path, 64 << 20)
    try:
        pe = struct.unpack_from("<I", data, 60)[0]
        sections, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
        wide = struct.unpack_from("<H", data, pe + 24)[0] == 0x20B
        table = [struct.unpack_from("<4I", data, pe + 24 + optional + 40 * n + 8) for n in range(min(sections, 96))]

        def offset(address):
            return next(raw + address - start for size, start, raw_size, raw in table if start <= address < start + max(size, raw_size))
        at, found = offset(struct.unpack_from("<I", data, pe + 24 + (112 if wide else 96) + 8)[0]), set()
        for n in range(300):
            if not (name := struct.unpack_from("<I", data, at + 20 * n + 12)[0]):
                break
            start = offset(name)
            found.add(data[start:start + 100].partition(b"\0")[0].decode("ascii", "replace").lower())
        return found
    except (struct.error, StopIteration):
        return set()


def beside(path):
    """What lies beside a program and belongs to it, such as a library that it needs. An empty text if it stands alone."""
    path, near = pathlib.Path(path), {}
    try:
        with os.scandir(path.parent) as entries:
            for entry in entries:
                near[entry.name.lower()] = entry.name
                if len(near) > 3000:
                    break
        needed = imports(path)
    except OSError:
        return ""
    stem = path.stem.lower()
    own = [f"{stem}_data", f"{stem}.dll", f"{stem}.runtimeconfig.json", f"{stem}.exe.config", f"{stem}.pak", f"{stem}.pck", f"{stem}.dat", f"{stem}.ini"]
    return next((near[name] for name in [*sorted(needed), *own] if name in near), "")
