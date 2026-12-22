"""Refuse a disk passphrase that is easy to guess, before anything is written to the disk."""
import sys

import libcalamares

sys.path.insert(0, "/usr/lib/valcon-apps")
from valcon_vault import store


def pretty_name():
    return "Checking the disk passphrase."


def run():
    # The disk page leaves it here, scrambled. obscure() also undoes that.
    hidden = libcalamares.globalstorage.value("luksPassphrase")
    try:
        if hidden:
            store.check_password(libcalamares.utils.obscure(hidden))
    except store.VaultError as error:
        return ("The disk passphrase is too weak",
                f"{str(error).replace('password', 'passphrase')} Nothing on the disk was changed. "
                "Start the installer again and choose a longer one.")
    return None
