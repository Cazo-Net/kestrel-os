"""The graphics cards in this computer, and what each one needs."""
import functools
import pathlib
import re
import subprocess
from dataclasses import dataclass

NVIDIA, AMD, INTEL, VMWARE = 0x10de, 0x1002, 0x8086, 0x15ad
VIRTUAL = {VMWARE, 0x80ee, 0x1234, 0x1af4, 0x1b36, 0x1414}  # then VirtualBox, QEMU and Hyper-V
# NVIDIA's device numbers rise with each generation. Maxwell (GTX 750) needs its driver 580, and so does
# everything up to Volta. The current driver starts with Turing (GTX 16, RTX 20).
MAXWELL, TURING, AMPERE = 0x1340, 0x1e00, 0x2200
LAPTOPS = {"8", "9", "10", "14", "30", "31", "32"}  # DMI chassis types, tablets and 2-in-1s included
# AMD's RDNA graphics, 10.1.0 in the kernel's notation. Blender renders on these and newer ones.
FIRST_RENDERING = 100100


@dataclass
class Card:
    name: str
    vendor: int
    device: int
    driver: str  # the kernel driver that runs it now, or ""

    @property
    def model(self):
        """A shorter name, such as "GeForce RTX 2060" or "Intel UHD 630"."""
        return re.sub(r"^(NVIDIA|AMD) | Graphics(?= \w*\d|$)| Rev\. .*", "", self.name)

    @property
    def nvidia(self):
        return self.vendor == NVIDIA

    @property
    def virtual(self):
        return self.vendor in VIRTUAL


@functools.cache
def name_in_list(place, vendor, device):
    """The name of a card in the system's list of devices. It is asked once, because a window looks at the cards several times."""
    return subprocess.run(["udevadm", "info", "--query=property", "--property=ID_MODEL_FROM_DATABASE", "--value", place],
                          capture_output=True, text=True).stdout.strip()


def cards():
    found = []
    for place in sorted(pathlib.Path("/sys/bus/pci/devices").glob("*")):
        try:
            if not (place / "class").read_text().startswith("0x03"):
                continue
            vendor, device = (int((place / part).read_text(), 16) for part in ("vendor", "device"))
        except OSError:
            continue  # it was pulled out just now, as a card in a box of its own can be
        text = name_in_list(place, vendor, device)
        marketing = re.search(r"\[(.+)\]", text)  # such as "AD104 [GeForce RTX 4070]"
        maker = {NVIDIA: "NVIDIA ", AMD: "AMD ", INTEL: "Intel "}.get(vendor, "")
        found.append(Card(maker + (marketing[1] if marketing else text or "Graphics card"), vendor, device,
                          (place / "driver").resolve().name if (place / "driver").exists() else ""))
    return found


def stays_awake():
    """True in a laptop with an NVIDIA card that switches off while it is idle, but only when its driver is told to."""
    kind = pathlib.Path("/sys/class/dmi/id/chassis_type")
    return kind.exists() and kind.read_text().strip() in LAPTOPS and any(c.nvidia and TURING <= c.device < AMPERE for c in cards())


def fastest(found=None):
    """The card of these that games use, as far as its maker tells, or None. In laptops, Intel's card is the slower one."""
    order = [NVIDIA, AMD, INTEL]
    return min(cards() if found is None else found, key=lambda card: order.index(card.vendor) if card.vendor in order else 3, default=None)


def amd_renders():
    """True if this computer has AMD graphics that Blender can use for final renders."""
    for node in pathlib.Path("/sys/class/kfd/kfd/topology/nodes").glob("*/properties"):
        version = re.search(r"^gfx_target_version (\d+)", node.read_text(), re.M)
        if version and int(version[1]) >= FIRST_RENDERING:
            return True
    return False


def renderer():
    """What draws 3D on this desktop, as the graphics driver names it."""
    from PySide6.QtGui import QOffscreenSurface, QOpenGLContext
    context, surface = QOpenGLContext(), QOffscreenSurface()
    surface.create()
    if not context.create() or not context.makeCurrent(surface):
        return ""
    name = context.functions().glGetString(0x1F01)  # GL_RENDERER
    context.doneCurrent()
    return name or ""


def by_processor(name):
    return "llvmpipe" in name or "softpipe" in name
