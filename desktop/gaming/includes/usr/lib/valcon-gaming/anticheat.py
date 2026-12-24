"""Some games have a strict anti-cheat, such as Fortnite. It only runs on a computer whose whole start it can check. This says
if this computer qualifies, and offers such a start."""
import pathlib
import re
import struct
import subprocess

from valcon_apps import addon
from valcon_graphics import drivers

EPIC = "https://www.easy.ac/support/articles#linux-setup"
# What Epic asks for on Debian. Debian's own core already has the rest.
OPTIONS = "lockdown=integrity iommu.passthrough=0 intel_iommu=on sysctl.kernel.kexec_load_disabled=1"
ENTRY = pathlib.Path("/etc/grub.d/44_valcon-anticheat")
NAME = "valcon-anticheat"  # what the start menu calls it by
SYS = pathlib.Path("/sys")
SECURE_BOOT = "firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"

KEYS = "firmware/efi/efivars"
X509 = bytes.fromhex("a159c0a5e494a74a87b5ab155c2bf072")  # how the firmware marks a certificate in a list of keys
# The names of keys that Epic accepts: https://onlineservices.epicgames.com/news/introducing-easy-anti-cheat-linux-v2
ACCEPTED = {"Debian Secure Boot CA", "Canonical Ltd. Master Certificate Authority", "Fedora Secure Boot CA", "openSUSE Secure Boot CA",
            "SUSE Linux Enterprise Secure Boot CA", "Rocky Linux Secure Boot Root CA", "AlmaLinux Secure Boot CA"}


def read(path):
    try:
        return path.read_bytes()
    except OSError:
        return b""


def certificates(data):
    """The certificates in a list as the firmware keeps it."""
    while len(data) >= 28:
        size, head, each = struct.unpack_from("<III", data, 16)
        if size < 28 or each < 17:
            return
        for at in range(28 + head, min(size, len(data)) - each + 1, each):
            if data[:16] == X509:
                yield data[at + 16:at + each]
        data = data[size:]


def owner(certificate):
    """The name that a certificate was made out to. It comes after the name of who made it."""
    names = re.findall(rb"\x06\x03\x55\x04\x03[\x0c\x13\x14\x16](.)", certificate, re.S)
    if not names:
        return "a key without a name"
    at = [found.end() for found in re.finditer(rb"\x06\x03\x55\x04\x03[\x0c\x13\x14\x16].", certificate, re.S)][-1]
    text = certificate[at:at + names[-1][0]].decode("utf-8", "replace")
    return "".join(c if c.isprintable() else " " for c in text)[:80]


def own_keys():
    """The names of the keys that were added to this computer and that Epic doesn't know. One is enough for it to refuse, also if
    nothing uses that key any more. The boot loader leaves the list here, in several parts if it is long."""
    lists = sorted((SYS / KEYS).glob("MokListRT*-605dab50-e046-4300-abb6-3dd810dd8b23"))
    names = [owner(one) for place in lists for one in certificates(read(place)[4:])]
    return [name for name in dict.fromkeys(names) if name not in ACCEPTED]


def checks():
    """The conditions, as (name, True if this computer meets it, what that means or what to do)."""
    signed = read(SYS / SECURE_BOOT)[-1:] == b"\1"
    chip = read(SYS / "class/tpm/tpm0/tpm_version_major").strip() == b"2"
    shield = any((SYS / "class/iommu").glob("*")) or any((SYS / "firmware/acpi/tables" / name).exists() for name in ("DMAR", "IVRS"))
    own, keys = drivers.nvidia_here(), own_keys()
    signers = "All signed by Debian"
    if own:
        signers = "NVIDIA's driver is signed on this computer, and Epic doesn't accept that. No setting changes it."
    elif keys:
        signers = f"This computer also trusts a key that Epic doesn't know: {keys[0]}. It has to go first: mokutil --delete."
    return [
        ("Secure Boot", signed, "On" if signed else "Turn it on in your computer's BIOS."),
        ("TPM 2.0", chip, "Found" if chip else "Turn it on in the BIOS. It is also called fTPM or PTT."),
        ("Memory protection", shield, "Found" if shield else "Turn on IOMMU in the BIOS. It is also called VT-d or AMD-Vi."),
        ("Drivers", not own and not keys, signers),
    ]


def strict():
    """True if the computer runs with such a start now."""
    return set(OPTIONS.split()) <= set(read(pathlib.Path("/proc/cmdline")).decode().split())


def offer(data):
    """Put the start in the start menu, and choose it for the next restart only."""
    if not pathlib.Path("/boot/grub/grub.cfg").exists():
        raise addon.Problem("This system doesn't start with Valcon's start menu.")
    if failed := [f"{name}: {text}" for name, good, text in checks() if not good]:
        raise addon.Problem("This computer doesn't qualify yet. " + " ".join(failed))
    addon.put(data / "boot-menu-anticheat", ENTRY)
    ENTRY.chmod(0o755)
    addon.run("update-grub")
    addon.run("grub-reboot", NAME)


def withdraw():
    if ENTRY.exists():
        ENTRY.unlink()
        if pathlib.Path("/boot/grub/grub.cfg").exists():
            subprocess.run(["grub-editenv", "/boot/grub/grubenv", "unset", "next_entry"])
            addon.run("update-grub")
