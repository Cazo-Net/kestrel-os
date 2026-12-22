"""Stop before the disk changes if shrinking Windows would damage it.

The partitioning library runs ntfsresize with --force, which skips these checks.
"""
import sys

import libcalamares

sys.path.insert(0, "/usr/share/valcon")
import windows_disks


def pretty_name():
    return "Checking that Windows is safe to keep."


def run():
    storage = libcalamares.globalstorage
    choice = (storage.value("partitionChoices") or {}).get("install")
    disk = (storage.value("bootLoader") or {}).get("installPath")
    problem = windows_disks.problem(windows_disks.find(), choice, disk)
    if problem:
        return ("Nothing was changed on this computer", problem)
    return None
