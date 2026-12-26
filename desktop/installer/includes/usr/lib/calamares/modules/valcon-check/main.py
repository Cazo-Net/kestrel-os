"""Stop before copying files if the chosen partitions can't start the system."""
import pathlib
import sys

import libcalamares

sys.path.insert(0, "/usr/share/valcon")
import windows_disks


def pretty_name():
    return "Checking the partitions."


def run():
    partitions = libcalamares.globalstorage.value("partitions")
    encrypted = {p["mountPoint"] for p in partitions if p.get("luksMapperName")}
    mounted = {p["mountPoint"] for p in partitions}
    if "/boot" in encrypted or ("/" in encrypted and "/boot" not in mounted):
        return ("Valcon could not start from these partitions",
                "An encrypted system needs a separate /boot partition that is not encrypted. "
                "Start the installer again and add one, 2 GiB with ext4, or choose Erase disk, "
                "which does it for you.")
    disk = (libcalamares.globalstorage.value("bootLoader") or {}).get("installPath")
    if libcalamares.globalstorage.value("firmwareType") == "bios" and windows_disks.no_place_for_bios(disk):
        return ("Valcon could not start from these partitions",
                f"{windows_disks.BIOS_ON_GPT.format(disk=disk)}\n\nThe partitions were made, but no files were copied.")
    efi = pathlib.Path(libcalamares.globalstorage.value("rootMountPoint"), "boot/efi")
    settings = efi / "EFI/debian/grub.cfg"
    if settings.exists() and windows_disks.is_debian(settings.read_text(errors="replace")):
        return ("Valcon could not start from these partitions",
                f"{windows_disks.DEBIAN}\n\nThe partitions were made, but no files were copied.")
    if "/boot/efi" in mounted and windows_disks.is_full(efi):
        return ("Valcon could not start from these partitions",
                f"{windows_disks.FULL_EFI}\n\nThe partitions were made, but no files were copied.")
    return None
