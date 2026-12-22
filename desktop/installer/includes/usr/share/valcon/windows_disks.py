"""What the installer needs to know about Windows on the disks of this computer."""
import json
import subprocess

# Exit codes of ntfs-3g.probe
INCONSISTENT, HIBERNATED, UNCLEAN = 13, 14, 15

SHUT_DOWN = (
    "Windows was not shut down completely. Fast Startup, which is on in most Windows computers, "
    "keeps Windows half open on the disk, and changing the disk now could damage your files.\n\n"
    "Start Windows, hold Shift while you choose Shut down, then start the installer again. If this "
    "message comes back, turn Fast Startup off in Control Panel, Power Options, Choose what the power "
    "buttons do."
)
CHECK_DISK = (
    "The Windows partition {path} has errors, and making it smaller now could damage your files.\n\n"
    "Start Windows, open Command Prompt as administrator, run \"chkdsk C: /f\" and restart Windows. "
    "Then shut it down and start the installer again."
)
FULL_TABLE = (
    "The disk {disk} uses the old MBR layout, which holds four main partitions, and Valcon needs two "
    "of its own. There is no room for them beside Windows. Use another disk for Valcon."
)


def output(*command):
    return subprocess.run(command, capture_output=True, text=True).stdout


def find():
    """NTFS and BitLocker partitions as [{path, disk, type, table, size, state}]."""
    found = []
    listed = json.loads(output("lsblk", "--json", "--bytes", "--paths", "--list",
                               "-o", "NAME,PKNAME,TYPE,FSTYPE,PTTYPE,SIZE"))["blockdevices"]
    for part in listed:
        kind = part["fstype"]
        if part["type"] != "part" or kind not in ("ntfs", "BitLocker"):
            continue
        state = 0
        if kind == "ntfs":
            state = subprocess.run(["ntfs-3g.probe", "--readwrite", part["name"]], capture_output=True).returncode
        found.append({"path": part["name"], "disk": part["pkname"], "type": kind, "table": part["pttype"],
                      "size": part["size"], "state": state})
    return found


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
        if part["state"] == INCONSISTENT:
            return CHECK_DISK.format(**part)
        if choice == "alongside" and part["table"] == "dos" and disk in (None, "", part["disk"]) \
                and primaries(part["disk"]) > 2:
            return FULL_TABLE.format(**part)
    return None
