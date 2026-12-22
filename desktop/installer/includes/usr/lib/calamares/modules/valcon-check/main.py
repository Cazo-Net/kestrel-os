"""Stop before copying files if the chosen partitions can't start the system."""
import libcalamares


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
    return None
