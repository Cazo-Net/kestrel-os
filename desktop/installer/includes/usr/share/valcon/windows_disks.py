"""What the installer needs to know about Windows and Debian on the disks of this computer."""
import json
import os
import re
import shutil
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
    "Start Windows once. If an installation was cut off before, Windows then checks its disk by itself, and your files "
    "are still there. Then hold Shift while you choose Shut down, and start the installer again.\n\n"
    "If this message comes back, open Command Prompt in Windows as administrator, run \"chkdsk C: /f\" and restart Windows."
)
FULL_TABLE = (
    "The disk {disk} uses the old MBR layout, which holds four main partitions, and Valcon needs two "
    "of its own. There is no room for them beside Windows. Use another disk for Valcon."
)
LEFTOVERS = (
    "The disk {disk} uses the old MBR layout, which holds four main partitions, and all four are in use. If an "
    "installation of Valcon was cut off before, two of them are left from it.\n\n"
    "Start Windows and open Disk Management. Delete the two partitions of the earlier installation, which have no letter and no "
    "Windows file system. Then start the installer again, choose \"Replace a partition or use free space\" and pick the free space."
)
FULL_EFI = (
    "The EFI partition, which holds the start files of Windows, is almost full. Valcon needs 10 MB there for its own.\n\n"
    "Use another disk for Valcon, with \"Erase disk\"."
)
CROSSED_EFI = (
    "The EFI partition, which holds the start files of Windows, has errors, perhaps from an installation of Valcon that "
    "was cut off. Installing now could damage the start of Windows.\n\n"
    "Start Windows, open Command Prompt as administrator, run \"mountvol S: /S\" and then \"chkdsk S: /f\". "
    "Then hold Shift while you choose Shut down, and start the installer again."
)
EFI_NEED = 10  # MB. Valcon's start files take 5, and twice that where it also fills EFI/BOOT.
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

    found = [s for s in supplies.glob("*") if says(s, "scope") != "Device"]
    if any(says(s, "online") not in ("", "0") for s in found):
        return False
    return any(says(s, "type") == "Battery" and says(s, "status") == "Discharging" for s in found)


def primaries(disk):
    """Used slots of the four in an MBR partition table, an extended partition included."""
    table = json.loads(output("sfdisk", "--json", disk) or "{}").get("partitiontable", {})
    return sum(int(p["node"].removeprefix(disk).lstrip("p")) <= 4 for p in table.get("partitions", []))


def extended(disk):
    """Whether an MBR partition table has a partition that holds more partitions."""
    table = json.loads(output("sfdisk", "--json", disk) or "{}").get("partitiontable", {})
    return any(p["type"] in ("5", "f", "85") for p in table.get("partitions", []))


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
        if choice == "replace" and part["table"] == "dos" and disk in (None, "", part["disk"]) \
                and primaries(part["disk"]) == 4 and not extended(part["disk"]):
            return LEFTOVERS.format(**part)
    return None


def is_debian(settings):
    """Whether this text of EFI/debian/grub.cfg starts another system than Valcon. A power cut can leave an empty one."""
    return bool(settings.strip("\0 \n")) and "# Written by Valcon" not in settings


def efi_partitions():
    listed = json.loads(output("lsblk", "--json", "--paths", "--list", "-o", "NAME,PARTTYPE,MOUNTPOINT"))["blockdevices"]
    return [p for p in listed if (p["parttype"] or "").lower() in EFI_PARTITION]


def in_efi(path, command):
    """Run a command with an EFI partition on /mnt.

    Mounted where no other program sees it. The desktop looks at new mounts, and then they can't be removed.
    """
    return subprocess.run(["unshare", "--mount", "sh", "-c", f"mount -o ro \"$0\" /mnt && {command}", path],
                          capture_output=True, text=True, errors="replace")


def debian_problem(choice):
    """Why Valcon could not start from any EFI partition that is there, or None.

    With manual partitioning, or when only some of them have a Debian, valcon-check looks at the
    chosen one once it is mounted.
    """
    if choice not in ("alongside", "replace"):
        return None
    found = []
    for part in efi_partitions():
        result = in_efi(part["name"], "cat /mnt/EFI/debian/grub.cfg")
        found.append(result.returncode == 0 and is_debian(result.stdout))
    return DEBIAN if found and all(found) else None


def is_full(folder):
    """Whether this mounted EFI partition has no room for Valcon. The files of an earlier Valcon make room."""
    return not (Path(folder) / "EFI/valcon/grubx64.efi").exists() and shutil.disk_usage(folder).free < EFI_NEED * 2**20


def full_problem(choice):
    """Why Valcon's start files don't fit on any EFI partition that is there, or None. valcon-check looks at the chosen one."""
    if choice not in ("alongside", "replace"):
        return None
    room = "[ -e /mnt/EFI/valcon/grubx64.efi ] || df --output=avail --block-size=1 /mnt | tail -n 1"
    found = [in_efi(part["name"], room).stdout.strip() for part in efi_partitions()]
    return FULL_EFI if found and all(f.isdigit() and int(f) < EFI_NEED * 2**20 for f in found) else None


def is_crossed(path):
    """Whether a file on this EFI partition points to space that counts as free, or that another file has."""
    try:
        found = subprocess.run(["fsck.fat", "-n", path], capture_output=True, text=True, errors="replace", timeout=20).stdout
    except subprocess.TimeoutExpired:  # it can go on forever where a folder's space has another file now
        return True
    return re.search(r"free cluster \(|share clusters|chain length is \d|[Ss]tart cluster|Bad short file name", found) is not None


def crossed_problem(choice):
    """Why an EFI partition with files of an earlier Valcon must be repaired first, or None.

    FAT has no journal. After a power cut, one of Valcon's files can point to space that counts as free. Windows
    may use that space, and writing Valcon's file again would then damage a file of Windows. fsck.fat could too:
    it takes Windows' file for a folder of Valcon and corrects the names in it.
    """
    if choice == "erase":
        return None
    for part in efi_partitions():
        if not part["mountpoint"] and in_efi(part["name"], "[ -e /mnt/EFI/valcon ]").returncode == 0 and is_crossed(part["name"]):
            return CROSSED_EFI
    return None
