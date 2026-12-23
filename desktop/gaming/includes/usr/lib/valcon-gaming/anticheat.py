"""Some games have a strict anti-cheat, such as Fortnite. It only runs on a computer whose whole start it can check. This says
if this computer qualifies, and offers such a start."""
import pathlib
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


def read(path):
    try:
        return path.read_bytes()
    except OSError:
        return b""


def checks():
    """The conditions, as (name, True if this computer meets it, what that means or what to do)."""
    signed = read(SYS / SECURE_BOOT)[-1:] == b"\1"
    chip = read(SYS / "class/tpm/tpm0/tpm_version_major").strip() == b"2"
    shield = any((SYS / "class/iommu").glob("*")) or any((SYS / "firmware/acpi/tables" / name).exists() for name in ("DMAR", "IVRS"))
    own = drivers.nvidia_here()
    return [
        ("Secure Boot", signed, "On" if signed else "Turn it on in your computer's BIOS."),
        ("TPM 2.0", chip, "Found" if chip else "Turn it on in the BIOS. It is also called fTPM or PTT."),
        ("Memory protection", shield, "Found" if shield else "Turn on IOMMU in the BIOS. It is also called VT-d or AMD-Vi."),
        ("Drivers", not own, "All signed by Debian" if not own else "NVIDIA's driver is signed on this computer, and Epic "
         "doesn't accept that. No setting changes it."),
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
