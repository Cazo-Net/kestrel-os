"""Start a program that needs all the speed this computer has, such as a game."""
import contextlib
import os
import pathlib
import shutil
import subprocess

DEVICES = pathlib.Path("/sys/bus/pci/devices")
CALLED_GAMES = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "valcon/games/yes"   # Gaming's library.py writes it
NVIDIA, AMD, INTEL = "0x10de", "0x1002", "0x8086"


def start_unit(name, process):
    """Start a user unit that runs until this process ends."""
    subprocess.run(["systemctl", "--user", "start", "--no-block", f"{name}@{process}.service"])


def game_mode(process, app, game):
    """Start game mode with a program from the hub, if it is a game. It ends with this process. app: its name in the Start menu. game: what Valcon found.
    The window manager notices only a game that fills the screen. With one in a window, the screen would go dark while someone plays with a controller."""
    if game or (CALLED_GAMES / app).exists():
        start_unit("valcon-game-check", f"{process}:{app}")   # it goes by what the user said about this game


def told(card, what):
    """What Linux says about a graphics card, or nothing."""
    with contextlib.suppress(OSError):
        return (card / what).read_text().strip()
    return ""


def on_the_faster_one():
    """True if the screen's graphics card is the faster one already, as in most desktop computers."""
    cards = [device for device in DEVICES.glob("*") if told(device, "class").startswith("0x03")]
    main = next((card for card in cards if told(card, "boot_vga") == "1"), None)
    if not main:
        return False

    def memory(card):
        return int(told(card, "mem_info_vram_total") or 0)  # only AMD's driver says it

    def slower(card):
        maker = told(card, "vendor")
        # Intel's part in a processor is always on the first bus. AMD's can be anywhere, but has less memory of its own than a card.
        return maker == INTEL and card.name.startswith("0000:00:") or maker == AMD and 0 < memory(card) < memory(main)
    return told(main, "vendor") == NVIDIA or all(slower(card) for card in cards if card != main)


def fastest(*command):
    """The command that runs this on the faster one, if the computer has two graphics cards, as some laptops do."""
    # switcherooctl takes the card that the screen is not on. In a desktop computer, that is the slow one in the processor.
    return ["switcherooctl", "launch", *command] if shutil.which("switcherooctl") and not on_the_faster_one() else [*command]
