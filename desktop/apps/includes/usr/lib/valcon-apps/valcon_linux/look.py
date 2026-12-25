"""What a downloaded program is, by its content and not by its name. The file is only read, and all of it is hostile."""
import os
import struct

from valcon_windows.look import key, read   # key: of the whole file, and each file is read only once for it in a process

ELF, X86_64 = b"\x7fELF", 62
LARGEST = 64 << 20   # of the facts about a package: a small download can unpack to gigabytes
# What is made for another system, or for another way to install: the first bytes, the endings it must have (none: any), and what to say.
OTHERS = (
    (b"\xed\xab\xee\xdb", (), "It is a package for Fedora and similar systems, and can't be installed here."),
    (b"hsqs", (".snap",), "It is a snap, which needs Ubuntu's own service. Valcon doesn't have that."),
    (b"xar!", (".pkg", ".mpkg"), "It is made for a Mac."),
    (b"PK\x03\x04", (".apk", ".apkm", ".apks", ".xapk"), "It is made for Android."),
    (b"PK\x03\x04", (".ipa",), "It is made for an iPhone or iPad."),
    (b"PK\x03\x04", (".msix", ".appx", ".msixbundle", ".appxbundle"), "It is an app package from Microsoft, which only Windows can open."),
)


def look(path):
    """A dictionary with "run" ("appimage", "deb" or "flatpak"), or with "stop", which says why it can't run here. Empty for everything else."""
    try:
        head, size = read(path, 1 << 16)
        if size > 512 and str(path).lower().endswith(".dmg"):
            with open(path, "rb") as file:
                file.seek(-512, os.SEEK_END)
                if file.read(4) == b"koly":
                    return {"stop": "It is made for a Mac."}
    except (OSError, ValueError):
        return {}
    if head[:4] == ELF and head[8:10] == b"AI" and len(head) > 64:
        if head[4] != 2 or struct.unpack_from("<H", head, 18)[0] != X86_64:
            return {"run": "appimage", "stop": "It is made for another kind of processor."}
        if head[10] != 2:
            return {"run": "appimage", "stop": "It is packed in an old way that Valcon can't open. Look for a newer version."}
        return {"run": "appimage"}
    if head[:21] == b"!<arch>\ndebian-binary":
        return {"run": "deb"}
    if head.lstrip()[:13] == b"[Flatpak Ref]":
        return {"run": "flatpak", **flatpak(head)}
    name = str(path).lower()
    return next(({"stop": words} for start, endings, words in OTHERS if head.startswith(start) and (not endings or name.endswith(endings))), {})


def flatpak(head):
    """Which app a .flatpakref file stands for, and where that comes from."""
    import configparser   # here, because every file that is opened passes look(), and only these few files need the three
    import re
    import urllib.parse
    ref = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    try:
        ref.read_string(head.decode("utf-8", "replace"))
        app, url = ref.get("Flatpak Ref", "Name", fallback=""), ref.get("Flatpak Ref", "Url", fallback="")
        host = urllib.parse.urlsplit(url).hostname or ""
    except (configparser.Error, ValueError):
        return {"app": "", "host": ""}
    return {"app": app if re.fullmatch(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+", app) else "", "host": host}


def package(path):
    """What a .deb file says about itself. Debian's own tool reads it, where it can reach nothing else. Empty if it is damaged."""
    import subprocess   # here, because only a package needs the two
    from valcon_apps import sandbox
    fields = ("Package", "Version", "Architecture", "Description")
    try:
        with open(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as file:
            told = subprocess.run(sandbox.wrap(["dpkg-deb", "--field", "/dev/stdin", *fields], room=LARGEST), stdin=file, capture_output=True, env={}, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    said, last = {}, ""
    for line in told.stdout[:1 << 16].decode("utf-8", "replace").splitlines():
        if line[:1] != " " and ": " in line:
            last, _, value = line.partition(": ")
            said[last.lower()] = value.strip()
    return said if not told.returncode and said.get("package") else {}
