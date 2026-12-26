"""What works on this computer with Valcon.

The installer shows it before anything is installed: the live system has the same kernel, drivers
and firmware as an installed one, so what works here works there. On an installed system Valcon
Settings shows it, as an ordinary user. This only reads: nothing is changed, saved or sent.
"""
import json
import pathlib
import re
import subprocess

WORKS, PARTLY, FAILS, UNSURE = "works", "partly", "fails", "unsure"
MISSING = "missing"  # nothing there, or no driver that notices it; check() makes one row of these
GB = 2**30
SMALLEST_DISK, LEAST_MEMORY = 12, 1.81  # in GB, as in the installer's welcome.conf; computers report a little less memory than they have
LAPTOPS = {"8", "9", "10", "14", "30", "31", "32"}  # DMI chassis types, tablets and 2-in-1s included
# PCI classes that never need a driver, or where a missing one makes no difference to a person:
# memory, bridges, system parts, processors, sensors and signal processing.
QUIET = ("05", "06", "08", "0b", "0c05", "0780", "11", "12", "13")


class Computer:
    """The places to look. Tests use a made-up root folder and made-up command output."""

    def __init__(self, root="/", run=None, installed=False):
        self.installed = installed
        self.root = pathlib.Path(root)
        self.run = run or self.command
        self.pci = self.read_pci()

    @staticmethod
    def command(*words):
        try:
            return subprocess.run(words, capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def read(self, path):
        try:
            return (self.root / path).read_text(errors="replace").strip()
        except OSError:
            return ""

    def list(self, pattern):
        return sorted(self.root.glob(pattern))

    def read_pci(self):
        """[{slot, class, name, driver}] with the class as its four digits."""
        found = []
        for block in self.run("lspci", "-Dvmmnnk").split("\n\n"):
            part = dict(line.split(":\t", 1) for line in block.splitlines() if ":\t" in line)
            if "Slot" not in part:
                continue
            plain = [re.sub(r" \[[0-9a-f]{4}\]$", "", part.get(k, "")) for k in ("Vendor", "Device")]
            found.append({"slot": part["Slot"], "class": part.get("Class", "")[-5:-1], "name": " ".join(plain).strip(),
                          "driver": part.get("Driver", "")})
        return found

    def kind(self, *classes):
        return [d for d in self.pci if d["class"].startswith(classes)]


def names(devices):
    return ", ".join(dict.fromkeys(d["name"] for d in devices))


def processor(c):
    text = c.read("proc/cpuinfo")
    model = re.search(r"^model name\s*:\s*(.+)$", text, re.M)
    count = len(re.findall(r"^processor\s*:", text, re.M))
    return "Processor", WORKS, f"{model[1] if model else 'Found'}, {count} thread{'s' * (count != 1)}."


def memory(c):
    kb = re.search(r"^MemTotal:\s+(\d+)", c.read("proc/meminfo"), re.M)
    if not kb:
        return "Memory", UNSURE, "Its size could not be read."
    size = int(kb[1]) * 1024 / GB
    if size < LEAST_MEMORY and not c.installed:
        return "Memory", FAILS, f"{size:.1f} GB. Valcon needs at least 2 GB."
    if size < 3.6 and c.installed:
        return "Memory", PARTLY, f"{size:.1f} GB. Slow with many programs open. 4 GB or more is better."
    if size < 3.6:
        return "Memory", PARTLY, f"{size:.1f} GB. Enough to install, but slow with many programs open. 4 GB or more is better."
    return "Memory", WORKS, f"{size:.0f} GB."


def disks(c):
    listed = json.loads(c.run("lsblk", "--json", "--bytes", "--paths", "-o", "NAME,TYPE,SIZE,LOG-SEC,RO,MODEL,MOUNTPOINTS") or "{}")

    def is_live(part):  # the stick or disc that Valcon started from
        return "/run/live/medium" in (part.get("mountpoints") or []) or any(map(is_live, part.get("children", [])))

    def about(d):
        return f"{(d.get('model') or '').strip()}, {d['size'] / 1000**3:.0f} GB.".removeprefix(", ")

    found = [d for d in listed.get("blockdevices", [])
             if d["type"] == "disk" and not d["ro"] and d["size"] > 0 and not re.match(r"/dev/(zram|ram|fd)", d["name"])
             and not is_live(d)]
    if c.installed:  # its health needs the administrator, and its size was enough
        return [(f"Disk {d['name'].removeprefix('/dev/')}", WORKS, f"{about(d)} This check doesn't read its health.") for d in found] or [
            ("Disk", UNSURE, "No disk could be read.")]
    if not found:
        if c.kind("0104"):
            return [("Disk", FAILS, "The computer hides its disk in RAID or Intel RST mode. In the BIOS setup, set the storage "
                     "mode to AHCI. If you want to keep Windows, read how to do that safely first, because Windows can stop starting.")]
        return [("Disk", FAILS, "No disk was found, so Valcon can't be installed on this computer.")]
    rows = []
    for d in found:
        title = f"Disk {d['name'].removeprefix('/dev/')}"
        try:
            healthy = json.loads(c.run("sudo", "-n", "smartctl", "-H", "-j", d["name"]))["smart_status"]["passed"]
        except (ValueError, KeyError, TypeError):
            healthy = None
        if healthy is False:
            rows.append((title, FAILS, f"{about(d)} The disk reports that it is failing. Save its files and don't install on it."))
        elif d["size"] > 2**32 * (d.get("log-sec") or 512) and not c.list("sys/firmware/efi"):
            rows.append((title, FAILS, f"{about(d)} Larger than 2 TB. Valcon can be installed on it only when the computer starts with "
                         "UEFI. Restart, and in the computer's start menu choose the entry of the USB stick that begins with UEFI."))
        elif d["size"] < SMALLEST_DISK * GB:
            rows.append((title, FAILS, f"{about(d)} Too small: Valcon needs {SMALLEST_DISK} GB."))
        else:
            rows.append((title, WORKS, f"{about(d)} " + ("It reports that it is healthy." if healthy else "It doesn't report its health.")))
    if all(state == FAILS for _, state, _ in rows):
        return rows
    # A stick or a second disk that is too small is no reason to worry.
    return [r for r in rows if r[1] != FAILS or "Too small" not in r[2]]


def wifi(c):
    cards = [p.parent.name for p in c.list("sys/class/net/*/phy80211")]
    if cards:
        for switch in c.list("sys/class/rfkill/*"):
            place = switch.relative_to(c.root)
            if c.read(place / "type") == "wlan" and c.read(place / "hard") == "1":
                return "Wi-Fi", UNSURE, "Found, but switched off by a key or a switch on the computer. Turn it on and check again."
            if c.read(place / "type") == "wlan" and c.read(place / "soft") == "1":
                return "Wi-Fi", UNSURE, "Found, but Wi-Fi is turned off or flight mode is on. Turn it on and check again."
        seen = {line for line in c.run("nmcli", "-t", "-f", "SSID", "device", "wifi", "list", "--rescan", "no").splitlines() if line}
        if seen:
            return "Wi-Fi", WORKS, f"It sees {len(seen)} network{'s' * (len(seen) != 1)} nearby."
        return "Wi-Fi", UNSURE, "The driver works, but no network is in sight. Check again near one."
    if devices := c.kind("0280"):
        return "Wi-Fi", FAILS, f"No working driver for {names(devices)}. Use a cable, a phone or another Wi-Fi adapter."
    return "Wi-Fi", MISSING, ""


def wired(c):
    ports = [p for p in c.list("sys/class/net/*/device") if not (p.parent / "phy80211").exists()]
    missing = [d for d in c.kind("0200") if not d["driver"]]
    if missing:
        return "Network cable", FAILS, f"No driver for {names(missing)}."
    if not ports:
        return None  # many laptops have no socket
    if any(c.read(p.parent.relative_to(c.root) / "carrier") == "1" for p in ports):
        return "Network cable", WORKS, "Connected."
    return "Network cable", UNSURE, "The driver works, but no cable is connected."


def draws_in_software(c):
    """Whether the desktop draws without the graphics card, as the window manager tells it."""
    told = c.run("busctl", "--user", "call", "org.kde.KWin", "/KWin", "org.kde.KWin", "supportInformation")
    return bool(re.search("llvmpipe|softpipe|Compositing Type: QPainter", told))


def graphics(c):
    own_driver = f" For fast games and 3D, add NVIDIA's own driver in the Graphics app{'' if c.installed else ' after installing'}."
    rows = []
    fast = set() if draws_in_software(c) else {p.resolve().name for p in c.list("sys/class/drm/renderD*/device")}
    left_out = "nomodeset" in c.read("proc/cmdline").split()  # "if the screen stays black" in the boot menu
    why = "you started without its driver" if left_out else "no driver fits this card"
    for card in c.kind("03"):
        if not card["driver"]:
            state, text = PARTLY, f"Only a basic picture, without 3D: {why}."
            if card["name"].startswith("NVIDIA"):
                text += own_driver
        elif card["driver"] == "nouveau":
            state, text = PARTLY, "The picture works." + own_driver
        elif card["slot"] in fast or any(name.startswith("virtio") for name in fast):
            state, text = WORKS, "With 3D."
        else:
            state, text = PARTLY, "The picture works, but without fast 3D."
        rows.append(("Graphics", state, f"{card['name']}. {text}"))
    return rows or [("Graphics", UNSURE, "The picture works. The card is unknown.")]


def sound(c):
    outputs = [line for line in c.read("proc/asound/pcm").splitlines() if "playback" in line]
    if any(not re.search("hdmi|displayport", line, re.I) for line in outputs):
        return "Sound", UNSURE, "The driver works. Only you can hear whether the speakers do: " + (
            "test them on the Sound page." if c.installed else "play the test sound.")
    if outputs:
        return "Sound", PARTLY, "Only through a monitor or TV cable. No speakers or headphones were found."
    if devices := c.kind("0401", "0403"):
        return "Sound", FAILS, f"No working driver for {names(devices)}."
    return "Sound", MISSING, ""


def bluetooth(c):
    if c.list("sys/class/bluetooth/hci*"):
        return "Bluetooth", WORKS, "Found and ready. Pairing was not tried."
    return "Bluetooth", MISSING, ""


def camera(c):
    intel = "Intel IPU"  # its image processor shows up as a row of cameras, even when nothing drives the camera behind it
    cameras = [c.read(p / "name") for p in c.list("sys/class/video4linux/video*")]
    if any(not name.startswith(intel) for name in cameras):
        return "Camera", UNSURE, "The driver works. No picture was taken, so try it before you rely on it."
    if any(name.startswith("Intel IPU7") for name in cameras):
        return "Camera", FAILS, "Built in behind Intel's newest image processor, which Valcon can't use yet."
    if not cameras:
        return "Camera", MISSING, ""
    if all(c.read(p / "name").startswith(intel) for p in c.list("sys/class/video4linux/v4l-subdev*")):
        return "Camera", FAILS, "Built in behind Intel's image processor, and no driver fits the camera itself."
    return "Camera", UNSURE, "Built in behind Intel's image processor. Try it in Firefox: Lakton, the camera app, can't show this kind."


def laptop(c):
    if c.read("sys/class/dmi/id/chassis_type") not in LAPTOPS:
        return []
    rows = [("Sleep", UNSURE, "Closing the lid and waking up can't be tested from here. Try it before you rely on it.")]
    if "touchpad" in c.read("proc/bus/input/devices").lower():
        rows.append(("Touchpad", WORKS, "Found."))
    else:
        rows.append(("Touchpad", UNSURE, "None found by name. If it moves the pointer, it works." if c.installed else
                     "None found by name. If it moves the pointer now, it will after installing."))
    return rows


def starting(c):
    if not c.list("sys/firmware/efi"):
        return "Starting up", WORKS, "This computer starts with BIOS. Valcon supports it."
    secure = c.list("sys/firmware/efi/efivars/SecureBoot-*")
    try:
        on = bool(secure) and secure[0].read_bytes()[-1:] == b"\x01"
    except OSError:
        on = False
    return "Starting up", WORKS, f"UEFI, Secure Boot {'on' if on else 'off'}. Valcon starts either way."


def others(c):
    """Devices that nothing uses. Some of them need no driver, so this is never called a failure."""
    idle = [d["name"] for d in c.pci if not d["driver"] and not d["class"].startswith((*QUIET, "01", "02", "03", "0401", "0403"))]
    for part in c.list("sys/bus/usb/devices/*:*"):
        device = part.relative_to(c.root).parent / part.name.split(":")[0]
        # A device counts only if none of its parts has a driver.
        if not any((p / "driver").exists() for p in c.list(f"{device}:*")):
            idle.append(c.read(device / "product") or f"USB device {c.read(device / 'idVendor')}:{c.read(device / 'idProduct')}")
    idle = list(dict.fromkeys(idle))
    if idle:
        return "Other devices", UNSURE, f"No driver is in use for: {', '.join(idle)}. Fingerprint readers and printers can be listed here and still work."


def check(c=None):
    """[(name, state, text)] for everything, the problems first."""
    c = c or Computer()
    rows = []
    for look in (disks, memory, processor, graphics, wifi, wired, sound, bluetooth, camera, laptop, starting, others):
        try:
            found = look(c)
        except Exception as error:  # an odd computer must not keep anyone from installing
            found = (look.__name__.capitalize(), UNSURE, f"This check stopped with an error: {error}")
        rows += found if isinstance(found, list) else [found] if found else []
    if missing := [name for name, state, _ in rows if state == MISSING]:
        rows = [r for r in rows if r[1] != MISSING]
        rows.append(("Not found", UNSURE, f"{', '.join(missing)}. If this computer has one of these, it is switched off or Valcon has no driver for it."))
    return sorted(rows, key=lambda r: (FAILS, PARTLY, UNSURE, WORKS).index(r[1]))


def verdict(rows, installed=False):
    failed = [name for name, state, _ in rows if state == FAILS]
    if installed:
        partly = sum(state == PARTLY for _, state, _ in rows)
        if failed:
            return f"{len(failed)} thing{'s don' if len(failed) != 1 else ' doesn'}'t work"
        return f"{partly} thing{' works' if partly == 1 else 's work'} only partly" if partly else "No faults found"
    if any(name == "Memory" for name in failed) or (
            any(n.startswith("Disk") for n in failed) and not any(n.startswith("Disk") and s == WORKS for n, s, _ in rows)):
        return "Valcon can't be installed on this computer as it is"
    if failed:
        return f"Valcon can be installed, but {len(failed)} thing{'s' * (len(failed) != 1)} won't work"
    return "This computer is ready for Valcon"


if __name__ == "__main__":
    result = check()
    print(verdict(result))
    for name, state, text in result:
        print(f"{state:7} {name}: {text}")
