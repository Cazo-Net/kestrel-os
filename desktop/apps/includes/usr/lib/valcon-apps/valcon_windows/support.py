"""Windows support: Wine, and Mono for programs that need .NET. The user gets it with one click, and it is not a part of the image.

It lies in the user's own folder, so nothing here needs the administrator's password. Both come from their makers on GitHub
and are checked. Wine is the version of winehq.org, built by Kron4ek so that it runs 32-bit programs without a 32-bit Linux.
"""
import os
import pathlib
import shutil
import subprocess
import tempfile
import zipfile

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
# Microsoft's .NET for the programs that need it, which are many of the newer ones. It is free software (MIT), and nuget.org is where Microsoft
# offers its parts one by one. Programs made for .NET 3 to 8 run with version 8, although Microsoft ended its support in November 2026: HandBrake
# breaks with version 10. That one is for programs made for .NET 9 and 10.
NET_VERSIONS = {8: "8.0.34", 10: "10.0.16"}
NET_PARTS = {"netcore": "Microsoft.NETCore.App", "windowsdesktop": "Microsoft.WindowsDesktop.App"}
NET = {
    ("x64", 8): {"netcore": "8924cfef40729b5e5eb75112146626c0b81e45d29436917d32c311c3f795d205",
                  "windowsdesktop": "3f522c10d9fd93f42035bfb9ad8ee8300ad8b634c5d00e409bff99dfbcec548f"},
    ("x86", 8): {"netcore": "46545c708dcdbda4f94853d632958bae57431eb1575181193af7748921830a06",
                  "windowsdesktop": "042f3d117444a9622d12d39e06f27d0524ac53c84b1f04cb17158a9aaa258e4a"},
    ("x64", 10): {"netcore": "e5ecd16b22cc7e7268a7974845e343f893749e17d60a0c5af3913401c534bcfc",
                   "windowsdesktop": "78f2004aa778cd044cdcb0250b4d389ff12c5263eb3be856dd2db9991bd4ecb2"},
    ("x86", 10): {"netcore": "ab57b90dc7e311f60ba0d3ba24bcff7cb0317fffd48d31fa5f19099b66bf495d",
                   "windowsdesktop": "8b43130f8aebc6da6b376b9bc6daaf37594be0b3a22e26a28172f19d69dbf467"},
}
NET_MB = 78   # each of these, about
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


def net():
    """The folder that every program sees as /dotnet. It is empty until one of them needs .NET."""
    folder = PLACE / "dotnet"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    (folder / "CACHEDIR.TAG").write_text(TAG)
    return folder


def net_missing(kind, wanted):
    """Which versions a program lacks that was made for this version of .NET. kind is x64 or x86. Empty if there is no better one.

    A program takes the lowest version that is not older than its own. So 8 is always there, or programs made for it would take 10.
    """
    fits = [version for version in NET_VERSIONS if version >= wanted]
    versions = [version for version in NET_VERSIONS if fits and version <= fits[0] and (kind, version) in NET]
    return [version for version in versions if not (net() / kind / "host/fxr" / NET_VERSIONS[version]).exists()]


def add_net(kind, version):
    """Get a version of .NET. Programs that run already see it too, and its last part is the one that they look for first."""
    number = NET_VERSIONS[version]
    if shutil.disk_usage(net()).free < 10**9:
        raise Problem("It needs 1 GB of free disk space.")
    with tempfile.TemporaryDirectory(dir=PLACE, prefix="new-") as new:
        new = pathlib.Path(new)
        for part in NET_PARTS:
            file, package = new / "download", f"microsoft.{part}.app.runtime.win-{kind}"
            download(f"https://api.nuget.org/v3-flatcontainer/{package}/{number}/{package}.{number}.nupkg", NET[kind, version][part], file)
            with zipfile.ZipFile(file) as archive:
                for entry in archive.namelist():
                    if entry.startswith((f"runtimes/win-{kind}/lib/", f"runtimes/win-{kind}/native/")):
                        place = new / ("fxr" if (name := os.path.basename(entry)) == "hostfxr.dll" else part)
                        place.mkdir(exist_ok=True)
                        (place / name).write_bytes(archive.read(entry))
        for part, place in (*((part, f"shared/{name}") for part, name in NET_PARTS.items()), ("fxr", "host/fxr")):
            target = net() / kind / place / number
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                (new / part).rename(target)
            except OSError:
                if not target.exists():   # or else another program needed it at the same time
                    raise


def unpack(archive, target, *options):
    if subprocess.run(["tar", "--extract", "--no-same-owner", "--file", archive, "--directory", target, *options]).returncode:
        raise Problem("The download could not be unpacked. Is the disk full?")
