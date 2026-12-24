"""Windows support: Wine, and Mono for programs that need .NET. The user gets it with one click, and it is not a part of the image.

It lies in the user's own folder, so nothing here needs the administrator's password. Both come from their makers on GitHub
and are checked. Wine is the version of winehq.org, built by Kron4ek so that it runs 32-bit programs without a 32-bit Linux.
"""
import os
import pathlib
import shutil
import subprocess
import tempfile

from valcon_apps.addon import Problem, download, span, tell

from . import seal

PLACE = pathlib.Path(os.environ.get("XDG_DATA_HOME") or pathlib.Path.home() / ".local/share") / "valcon-windows"
# Tried together. Change them only after trying some programs.
VERSION = "wine-11.0-1"
WINE = ("https://github.com/Kron4ek/Wine-Builds/releases/download/11.0/wine-11.0-amd64-wow64.tar.xz",
        "39574efa1132c3ca0d5c77dd2eddbe4a49cca0d6cc2c290ff4924493a1c40314")
MONO = ("https://github.com/wine-mono/wine-mono/releases/download/wine-mono-10.4.1/wine-mono-10.4.1-x86.tar.xz",
        "a16606ef0724202e6a6848ece6e0cbba64d11e2f11aefe744af1d93c6d9f99bb")
DOWNLOAD_MB = 113
FREE_GB = 2.5
TAG = "Signature: 8a477f597d28d172789f06886806bc55\n# Valcon can fetch this again, so backups leave it out.\n"


def ready():
    """The folder with Wine and an untouched Windows, or None. An older version works until the new one is there."""
    found = sorted(folder.parent for folder in PLACE.glob("support-*/home"))
    return next((folder for folder in found if folder.name == f"support-{VERSION}"), found[-1] if found else None)


def add():
    if (old := ready()) and old.name == f"support-{VERSION}":
        return
    PLACE.mkdir(parents=True, exist_ok=True, mode=0o700)
    if shutil.disk_usage(PLACE).free < FREE_GB * 10**9:
        raise Problem(f"Windows support needs {FREE_GB} GB of free disk space.")
    with tempfile.TemporaryDirectory(dir=PLACE, prefix="new-") as new:
        new = pathlib.Path(new) / "support"
        wine = new / "wine"
        (wine / "share/wine/mono").mkdir(parents=True)
        (new / "CACHEDIR.TAG").write_text(TAG)
        file = new / "download"
        with span(0, .45):
            download(*WINE, file)
        tell(.45, "Unpacking")
        # Without what is only for building programs.
        unpack(file, wine, "--strip-components=1", "--exclude=*/include", "--exclude=*.a")
        with span(.55, .75):
            download(*MONO, file)
        tell(.75, "Unpacking")
        unpack(file, wine / "share/wine/mono")
        file.unlink()
        tell(.82, "Preparing Windows")
        (new / "home").mkdir()
        code = seal.start(seal.command(new, new / "home", [*seal.INSIDE, "prepare"]), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).wait()
        if code or not all((new / "home/.wine" / part).is_file() for part in ("system.reg", "drive_c/windows/syswow64/kernel32.dll")):
            raise Problem("Windows support could not be prepared.")
        target = PLACE / f"support-{VERSION}"
        shutil.rmtree(target, ignore_errors=True)
        new.rename(target)
    for other in PLACE.glob("support-*"):
        if other != target:
            shutil.rmtree(other, ignore_errors=True)


def unpack(archive, target, *options):
    if subprocess.run(["tar", "--extract", "--no-same-owner", "--file", archive, "--directory", target, *options]).returncode:
        raise Problem("The download could not be unpacked. Is the disk full?")
