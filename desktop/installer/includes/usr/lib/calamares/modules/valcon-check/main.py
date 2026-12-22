"""Stop before copying files if the chosen partitions can't start or protect the system."""
import sys

import libcalamares

sys.path.insert(0, "/usr/lib/valcon-apps")
from valcon_vault import store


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
    # Passphrases from manual partitioning are known only now. valcon-passphrase checks the others.
    for p in partitions:
        if p.get("claimed") and p.get("luksPassphrase"):
            try:
                store.check_password(p["luksPassphrase"])
            except store.VaultError as error:
                return ("The disk passphrase is too weak",
                        f"{str(error).replace('password', 'passphrase')} The partitions were made, but no files were "
                        "copied. Start the installer again and choose a longer one.")
    return None
