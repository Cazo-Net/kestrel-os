"""Stop before the disk changes if that would damage Windows, or if Valcon could not start beside Debian.

The partitioning library runs ntfsresize with --force, which skips these checks.
"""
import sys

import libcalamares

sys.path.insert(0, "/usr/share/valcon")
import windows_disks


def pretty_name():
    return "Checking the systems that are already here."


def run():
    storage = libcalamares.globalstorage
    choice = (storage.value("partitionChoices") or {}).get("install")
    disk = (storage.value("bootLoader") or {}).get("installPath")
    problem = windows_disks.problem(windows_disks.find(), choice, disk)
    if not problem and choice == "alongside" and windows_disks.on_battery():
        problem = windows_disks.BATTERY
    if not problem and storage.value("firmwareType") == "efi":
        problem = (windows_disks.debian_problem(choice) or windows_disks.full_problem(choice)
                   or windows_disks.crossed_problem(choice))
    if problem:
        return ("Nothing was changed on this computer", problem)
    return None
