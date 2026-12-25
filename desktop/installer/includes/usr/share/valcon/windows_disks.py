"""What the installer needs to know about Windows and Debian on the disks of this computer."""
import json
import os
import subprocess
from pathlib import Path

# Exit codes of ntfs-3g.probe
INCONSISTENT, HIBERNATED, UNCLEAN = 13, 14, 15
CHECK_DUE = 100  # our own: Windows has marked the partition for a disk check

SHUT_DOWN = (
    "Windows was not shut down completely. Fast Startup, which is on in most Windows computers, "
    "keeps Windows half open on the disk, and changing the disk now could damage your files.\n\n"
    "Start Windows, hold Shift while you choose Shut down, then start the installer again. If this "
    "message comes back, turn Fast Startup off in Control Panel, Power Options, Choose what the power "
    "buttons do."
)
CHECK_DISK = (
    "The Windows partition {path} has errors or waits for a disk check, and making it smaller now could damage your files.\n\n"
    "Start Windows, open Command Prompt as administrator, run \"chkdsk C: /f\" and restart Windows. "
    "Then shut it down and start the installer again."
)
FULL_TABLE = (
    "The disk {disk} uses the old MBR layout, which holds four main partitions, and Valcon needs two "
    "of its own. There is no room for them beside Windows. Use another disk for Valcon."
)
BATTERY = (
    "This computer runs on its battery. Making room beside Windows moves Windows' own files, and must not stop "
    "halfway.\n\nConnect the charger, then start the installer again."
)
DEBIAN = (
    "Debian, or a system made from it, starts from the EFI partition that Valcon would use, and Valcon "
    "can't start beside it yet: Debian's start program reads its settings from one fixed place there.\n\n"
    "To keep that system, don't install Valcon on this computer yet. \"Erase disk\" works, on a disk "
    "without files you need."
)
EFI_PARTITION = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "0xef"


def output(*command):
    return subprocess.run(command, capture_output=True, text=True).stdout


def state(path):
    """One of the codes above, or 0 for a partition that can be made smaller."""
    code = subprocess.run(["ntfs-3g.probe", "--readwrite", path], capture_output=True).returncode
    if code == 0:
        info = subprocess.run(["ntfsinfo", "--mft", path], capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
        if info.returncode and "scheduled for check" in info.stdout + info.stderr:
            return CHECK_DUE
    return code


def find():
    """NTFS and BitLocker partitions as [{path, disk, type, table, size, state}]."""
    found = []
    listed = json.loads(output("lsblk", "--json", "--bytes", "--paths", "--list",
                               "-o", "NAME,PKNAME,TYPE,FSTYPE,PTTYPE,SIZE"))["blockdevices"]
    for part in listed:
        kind = part["fstype"]
        if part["type"] != "part" or kind not in ("ntfs", "BitLocker"):
            continue
        found.append({"path": part["name"], "disk": part["pkname"], "type": kind, "table": part["pttype"],
                      "size": part["size"], "state": state(part["name"]) if kind == "ntfs" else 0})
    return found


def on_battery(supplies=Path("/sys/class/power_supply")):
    """Whether a battery is what keeps this computer running. Batteries of a mouse or a headset don't count."""
    def says(supply, name):
        try:
            return (supply / name).read_text().strip()
        except OSError:
            return ""

    found = list(supplies.glob("*"))
    if any(says(s, "online") not in ("", "0") for s in found):
        return False
    return any(says(s, "type") == "Battery" and says(s, "scope") != "Device" and says(s, "status") == "Discharging" for s in found)


def primaries(disk):
    """Used slots of the four in an MBR partition table, an extended partition included."""
    table = json.loads(output("sfdisk", "--json", disk) or "{}").get("partitiontable", {})
    return sum(int(p["node"].removeprefix(disk).lstrip("p")) <= 4 for p in table.get("partitions", []))


def problem(partitions, choice, disk=None):
    """Why this choice in the installer must not go ahead, or None."""
    if choice not in ("alongside", "replace", "manual"):
        return None
    for part in partitions:
        if part["type"] != "ntfs":
            continue
        if part["state"] in (HIBERNATED, UNCLEAN):
            return SHUT_DOWN
        if part["state"] == INCONSISTENT or part["state"] == CHECK_DUE and choice == "alongside":
            return CHECK_DISK.format(**part)
        if choice == "alongside" and part["table"] == "dos" and disk in (None, "", part["disk"]) \
                and primaries(part["disk"]) > 2:
            return FULL_TABLE.format(**part)
    return None


def is_debian(settings):
    """Whether this text of EFI/debian/grub.cfg starts another system than Valcon."""
    return "# Written by Valcon" not in settings


def debian_problem(choice):
    """Why Valcon could not start from any EFI partition that is there, or None.

    With manual partitioning, or when only some of them have a Debian, valcon-check looks at the
    chosen one once it is mounted.
    """
    if choice not in ("alongside", "replace"):
        return None
    # Mounted where no other program sees it. The desktop looks at new mounts, and then they can't be removed.
    read = "mount -o ro \"$0\" /mnt && cat /mnt/EFI/debian/grub.cfg"
    found = []
    for part in json.loads(output("lsblk", "--json", "--paths", "--list", "-o", "NAME,PARTTYPE"))["blockdevices"]:
        if (part["parttype"] or "").lower() in EFI_PARTITION:
            result = subprocess.run(["unshare", "--mount", "sh", "-c", read, part["name"]], capture_output=True, text=True, errors="replace")
            found.append(result.returncode == 0 and is_debian(result.stdout))
    return DEBIAN if found and all(found) else None
