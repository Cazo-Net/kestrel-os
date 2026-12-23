"""Get Heroic from Flathub, and run it. It opens Epic's, GOG's and Amazon's games. This is for the gaming account."""
import contextlib
import json
import os
import pathlib
import subprocess

from valcon_apps.addon import Problem, say, tell
from valcon_apps.launch import fastest, start_unit

NAME = "Heroic"
APP = "com.heroicgameslauncher.hgl"
FLATPAK = pathlib.Path.home() / ".local/share/flatpak"
ENTRY = pathlib.Path.home() / f".local/share/applications/{APP}.desktop"
# Heroic itself, and the part that limits and counts the frames of its games.
WANTED = [f"app/{APP}/x86_64/stable", "runtime/org.freedesktop.Platform.VulkanLayer.MangoHud/x86_64/26.08"]
# Valcon Store's own way to install from Flathub.
STORE = ["/usr/bin/python3", "-I", "-c", "import sys; sys.path.insert(0, '/usr/lib/valcon-apps'); "
         "from valcon_store.flathub import main; sys.exit(main(sys.argv[1:]))"]


def ready():
    """True if Heroic is here, with the part of the graphics driver that has to match the computer's own one."""
    if not (FLATPAK / "app" / APP / "current/active").exists():
        return False
    told = subprocess.run(["flatpak", "--gl-drivers"], capture_output=True, text=True).stdout.split()
    return all((FLATPAK / f"runtime/org.freedesktop.Platform.GL.{name}").exists() for name in told if name.startswith("nvidia-"))


def running():
    """The number of Heroic's process, or None."""
    told = subprocess.run(["flatpak", "ps", "--columns=pid,application"], capture_output=True, text=True).stdout
    return next((int(line.split()[0]) for line in told.splitlines() if line.split()[1:] == [APP]), None)


def showing():
    """True when the part of Heroic runs that draws its window."""
    return not subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", "heroic.*--type=renderer"], stdout=subprocess.DEVNULL).returncode


def games():
    """The process numbers of Wine's servers. There is one for each Windows game that runs."""
    found = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "wineserver"], capture_output=True, text=True).stdout
    return set(found.split())


def store(*job, **options):
    return subprocess.Popen([*STORE, *job], stdin=subprocess.DEVNULL, **options)


def fetch():
    say("\n== Getting Heroic")
    for job in (["install", *WANTED], ["update"]):  # the second one brings what a new graphics driver needs
        process, last = store(*job, stdout=subprocess.PIPE, text=True), {}
        try:
            for line in process.stdout:
                last = json.loads(line)
                if job[0] == "install" and "percent" in last:
                    size = last["bytes"] / 10**6
                    tell(last["percent"] / 100, f"Downloading, {size * last['percent'] / 100:.0f} of {size:.0f} MB")
        finally:
            process.terminate()  # does nothing if it has ended
            process.wait()
        if "done" not in last:
            raise Problem(last.get("error") or "The download did not arrive. Check your connection and try again.")
    # Heroic's own menu entry would leave out the frame limit.
    ENTRY.parent.mkdir(parents=True, exist_ok=True)
    ENTRY.write_text("[Desktop Entry]\nType=Application\nName=Heroic\nComment=Play games from Epic, GOG and Amazon\n"
                     f"Exec=valcon-gaming play heroic %U\nIcon={APP}\nCategories=Game;\nMimeType=x-scheme-handler/heroic;\n")
    say("\nHeroic is ready.")


def run(links):
    """Open Heroic and wait until it ends. Each Windows game has the computer to itself while it runs."""
    process, helped = subprocess.Popen(fastest("flatpak", "run", "--user", APP, *links)), set()
    store("update", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # a new version starts the next time
    while True:
        now = games()
        for game in now - helped:
            start_unit("valcon-game", game)
        helped = now
        with contextlib.suppress(subprocess.TimeoutExpired):
            return process.wait(3)
