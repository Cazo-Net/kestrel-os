"""Restart into the Windows beside Valcon, for games that run nowhere else. The computer's own firmware starts Windows, for
the next start only. So Valcon's start menu has no part in it, which could make BitLocker or a strict anti-cheat stop."""
import re
import subprocess

from valcon_apps.addon import Problem, run


def entry():
    """The number that the firmware knows Windows by, or None."""
    try:
        told = subprocess.run(["efibootmgr", "--verbose"], capture_output=True, text=True, env={"PATH": "/usr/sbin:/usr/bin", "LC_ALL": "C"}).stdout
    except OSError:
        return None
    found = re.search(r"^Boot([0-9A-F]{4})\*? .*bootmgfw\.efi", told, re.M | re.I)
    return found and found[1]


def choose():
    """Make the next start one into Windows."""
    if not (number := entry()):
        raise Problem("There is no Windows that this computer can start.")
    run("efibootmgr", "--quiet", "--bootnext", number)
