"""Puts installed Windows apps on the home screen, by the shortcuts (.lnk) that their installers leave in the Start menu."""
import hashlib
import os
import pathlib
import struct

HOME = pathlib.Path.home()
DRIVE = HOME / ".wine/drive_c"
MENUS = [DRIVE / "ProgramData/Microsoft/Windows/Start Menu/Programs", DRIVE / "users/Public/Desktop"] + [
    DRIVE / "users" / HOME.name / part for part in ("AppData/Roaming/Microsoft/Windows/Start Menu/Programs", "Desktop")]
ENTRIES = HOME / ".local/share/applications"
ICONS = HOME / ".local/share/valcon-lab/icons"
SKIP = ("uninstall", "help", "readme", "website", "manual", "license", "release notes", "documentation")


def unix_path(windows):
    """C:\\Program Files\\App\\app.exe as a path on this system, whatever its capital letters."""
    windows = windows.replace("%ProgramFiles%", "C:\\Program Files").replace("%ProgramFiles(x86)%", "C:\\Program Files (x86)")
    if windows[1:2] != ":":
        return None
    path = {"c": DRIVE, "z": pathlib.Path("/")}.get(windows[0].lower())
    for part in filter(None, windows[2:].split("\\")):
        if path is None:
            return None
        if not (path / part).exists():
            try:
                part = next(name for name in os.listdir(path) if name.lower() == part.lower())
            except (OSError, StopIteration):
                return None
        path = path / part
    return path


def read_shortcut(data):
    """Target, folder, arguments and icon of a .lnk file (Microsoft's MS-SHLLINK)."""
    if data[:4] != b"\x4c\0\0\0":
        raise ValueError("not a shortcut")
    flags, at = struct.unpack_from("<I", data, 20)[0], 76
    if flags & 1:
        at += 2 + struct.unpack_from("<H", data, at)[0]
    found = {"target": ""}
    if flags & 2:
        size, header, kinds, _volume, base = struct.unpack_from("<5I", data, at)
        if kinds & 1:
            if header >= 0x24:
                start = at + struct.unpack_from("<I", data, at + 28)[0]
                end = start
                while data[end:end + 2] not in (b"\0\0", b""):
                    end += 2
                found["target"] = data[start:end].decode("utf-16-le", "replace")
            if not found["target"]:
                found["target"] = data[at + base:data.index(b"\0", at + base)].decode("cp1252", "replace")
        at += size
    for bit, name in ((4, "about"), (8, "relative"), (16, "folder"), (32, "arguments"), (64, "icon")):
        if flags & bit:
            count, wide = struct.unpack_from("<H", data, at)[0], 2 if flags & 128 else 1
            found[name] = data[at + 2:at + 2 + count * wide].decode("utf-16-le" if wide == 2 else "cp1252", "replace")
            at += 2 + count * wide
    return {name: text.replace("\0", "") for name, text in found.items()}


def read_icon(data):
    """The first icon of a Windows program, as the content of an .ico file."""
    if data[:4] == b"\0\0\1\0":
        return data
    pe = struct.unpack_from("<I", data, 60)[0]
    sections, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    wide = struct.unpack_from("<H", data, pe + 24)[0] == 0x20B
    place = struct.unpack_from("<I", data, pe + 24 + (112 if wide else 96) + 2 * 8)[0]
    # Of each section: its size in memory, its address, its size in the file and its place in the file.
    table = [struct.unpack_from("<4I", data, pe + 24 + optional + 40 * n + 8) for n in range(sections)]

    def offset(address):
        return next(raw + address - start for size, start, raw_size, raw in table if start <= address < start + max(size, raw_size))
    root = offset(place)

    def children(directory):
        named, numbered = struct.unpack_from("<2H", data, root + directory + 12)
        return [struct.unpack_from("<2I", data, root + directory + 16 + 8 * n) for n in range(named + numbered)]

    def content(where):
        while where & 0x80000000:
            where = children(where & 0x7FFFFFFF)[0][1]
        address, size = struct.unpack_from("<2I", data, root + where)
        return data[offset(address):offset(address) + size]
    kinds = dict(children(0))
    group = content(children(kinds[14] & 0x7FFFFFFF)[0][1])
    images = dict(children(kinds[3] & 0x7FFFFFFF))
    count = struct.unpack_from("<H", group, 4)[0]
    head, body = group[:6], b""
    for n in range(count):
        entry = group[6 + 14 * n:20 + 14 * n]
        image = content(images[struct.unpack_from("<H", entry, 12)[0]])
        head += entry[:8] + struct.pack("<2I", len(image), 6 + 16 * count + len(body))
        body += image
    return head + body


def icon_for(shortcut, target):
    """A file with the app's icon, or a name from the icon theme."""
    asked = unix_path(shortcut.get("icon", ""))
    for source in filter(None, (asked, target)):
        try:
            icon = read_icon(source.read_bytes())
        except (OSError, ValueError, KeyError, IndexError, StopIteration, struct.error):
            continue
        ICONS.mkdir(parents=True, exist_ok=True)
        file = ICONS / (hashlib.sha256(icon).hexdigest()[:20] + ".ico")
        file.write_bytes(icon)
        return str(file)
    return "application-x-executable"


def quoted(text):
    """One argument in the Exec line of a .desktop file."""
    for sign in "\\\"`$":
        text = text.replace(sign, "\\" + sign)
    return '"' + text.replace("%", "%%").replace("\\", "\\\\") + '"'


def shortcuts():
    return sorted(file for menu in MENUS if menu.is_dir() for file in menu.rglob("*.lnk"))


def update():
    """Write an entry for every installed app and remove those whose app is gone. True if something changed."""
    import shlex
    wanted, targets = {}, set()
    for file in shortcuts():
        name = file.stem
        if any(word in name.lower() for word in SKIP):
            continue
        try:
            shortcut = read_shortcut(file.read_bytes())
        except (OSError, ValueError, struct.error):
            continue
        target = unix_path(shortcut["target"])
        if not target or target.suffix.lower() not in (".exe", ".bat", ".cmd") or (target, shortcut.get("arguments")) in targets:
            continue
        targets.add((target, shortcut.get("arguments")))
        try:
            arguments = shlex.split(shortcut.get("arguments", ""), posix=False)
        except ValueError:
            arguments = []
        command = " ".join(["valcon-open", quoted(str(target)), *(quoted(a.strip('"')) for a in arguments)])
        name = name.replace("\n", " ")
        wanted["valcon-win-" + hashlib.sha256(str(file).encode()).hexdigest()[:16] + ".desktop"] = (
            f"[Desktop Entry]\nType=Application\nName={name}\nExec={command}\nIcon={icon_for(shortcut, target)}\nX-Valcon-Kind=windows\n")
    ENTRIES.mkdir(parents=True, exist_ok=True)
    changed = False
    for old in ENTRIES.glob("valcon-win-*.desktop"):
        if old.name not in wanted:
            old.unlink()
            changed = True
    for name, text in wanted.items():
        entry = ENTRIES / name
        if not entry.exists() or entry.read_text() != text:
            entry.write_text(text)
            changed = True
    return changed
