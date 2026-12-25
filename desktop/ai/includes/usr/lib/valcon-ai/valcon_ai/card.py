"""The graphics card, for a model that runs on it: is there one, and what does the model's sandbox need to see for it.

llama-server reaches the card through Vulkan. It gets the card's own devices, and of /sys only what names that card.
There is still no network, no display and nothing of the user's.
"""
import os
from pathlib import Path

PACKAGE = "libggml1-backend-vulkan"
BACKEND = Path("/usr/lib/x86_64-linux-gnu/ggml/backends1/libggml-vulkan.so")
SYS, DEV, ETC = Path("/sys"), Path("/dev"), Path("/etc")
# As much of the model as fits goes to the card, and 1 GB of its memory stays free for the desktop. The conversation keeps
# its length. The fourth level of the log names the card. It has no words of the conversation in it.
OPTIONS = ["--n-gpu-layers", "auto", "--fit", "on", "--log-verbosity", "4"]


def usable(node):
    return os.access(node, os.R_OK | os.W_OK)


def find():
    """The cards that this user may use: (address on the PCI bus, folder in /sys, [render nodes], NVIDIA's own driver)."""
    found = []
    for place in sorted((SYS / "bus/pci/devices").glob("*")):
        try:
            if not (place / "class").read_text().startswith("0x03"):
                continue
        except OSError:
            continue
        nodes = [n.name for n in sorted(place.glob("drm/renderD*")) if usable(DEV / "dri" / n.name)]
        nvidia = (place / "driver").resolve().name == "nvidia" and usable(DEV / "nvidiactl")
        if nodes or nvidia:
            found.append((place.name, place.resolve(), nodes, nvidia))
    return found


def missing():
    """Why the model cannot run on a graphics card here, or ""."""
    if not BACKEND.is_file():
        return f"The part for graphics cards is not installed. Get it with: sudo apt install {PACKAGE}"
    if not find():
        return "There is no graphics card here that the model can use. The Graphics app shows the cards and their drivers."
    return ""


def binds():
    """What bubblewrap shows of the cards, beside the drivers and their manifests in /usr."""
    args, cards = [], find()
    for address, folder, nodes, _ in cards:
        args += ["--ro-bind", str(folder), str(folder), "--symlink", str(folder), str(SYS / "bus/pci/devices" / address)]
        for node in nodes:  # the drivers go from a device's number to its card
            number = (folder / "drm" / node / "dev").read_text().strip()
            args += ["--dev-bind", str(DEV / "dri" / node), str(DEV / "dri" / node),
                     "--symlink", str(folder / "drm" / node), str(SYS / "dev/char" / number)]
    if any(nvidia for *_, nvidia in cards):
        for node in [DEV / "nvidiactl", DEV / "nvidia-modeset", DEV / "nvidia-uvm", *sorted(DEV.glob("nvidia[0-9]*"))]:
            if node.exists():
                args += ["--dev-bind", str(node), str(node)]
        # Debian's packages lead to NVIDIA's libraries through links in alternatives. NVIDIA's own installer puts its manifest in vulkan.
        for name in ("alternatives", "vulkan"):
            args += ["--ro-bind-try", str(ETC / name), str(ETC / name)]
    return args
