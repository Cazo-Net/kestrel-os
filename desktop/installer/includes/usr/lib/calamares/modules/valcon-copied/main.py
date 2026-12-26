"""Stop if files are missing after copying. A damaged USB stick or download gives read errors, and Calamares goes on after them."""
import subprocess

import libcalamares

SOURCE = "/run/live/rootfs/filesystem.squashfs/"     # what unpackfs has just copied, as the live system has it open
DAMAGED = (
    "Files of Valcon could not be read: {count}, such as {name}. The USB stick, or the image on it, is damaged.\n\n"
    "Download the image again, compare its checksum, write it to another USB stick and install once more. "
    "The new system on this disk is not complete and does not start."
)


def pretty_name():
    return "Checking the copied files."


def missing(source, target):
    """Files that are not there, or not as large as they should be. Only names and sizes are read, so this takes seconds."""
    done = subprocess.run(["rsync", "--recursive", "--links", "--dry-run", "--size-only", "--out-format=%i %n",
                           *(f"--exclude=/{folder}/" for folder in ("proc", "sys", "dev", "run")), source, f"{target}/"],
                          capture_output=True, text=True, errors="replace")
    found = [line.split(" ", 1)[1] for line in done.stdout.splitlines() if line.startswith((">f", "cL"))]
    # A folder that can't be read has no names to compare.
    return found or ([done.stderr.splitlines()[0] if done.stderr else "a folder"] if done.returncode else [])


def run():
    if found := missing(SOURCE, libcalamares.globalstorage.value("rootMountPoint")):
        libcalamares.utils.warning("not copied: " + ", ".join(found[:50]))
        return "Valcon was not copied completely", DAMAGED.format(count=len(found), name=found[0])
    return None
