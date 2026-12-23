"""Get programs that come as a Flatpak, and run them. Heroic opens Epic's, GOG's and Amazon's games. GeForce NOW plays
games that run on NVIDIA's computers, and sends the picture. This is for the gaming account."""
import contextlib
import json
import os
import pathlib
import subprocess

from valcon_apps.addon import Problem, say, tell
from valcon_apps.launch import fastest, start_unit

FLATPAK = pathlib.Path.home() / ".local/share/flatpak"
MENU = pathlib.Path.home() / ".local/share/applications"
# Valcon Store's own way to install Flatpaks.
STORE = ["/usr/bin/python3", "-I", "-c", "import sys; sys.path.insert(0, '/usr/lib/valcon-apps'); "
         "from valcon_store.flathub import main; sys.exit(main(sys.argv[1:]))"]


def store(*job, **options):
    return subprocess.Popen([*STORE, *job], stdin=subprocess.DEVNULL, **options)


class Launcher:
    def __init__(self, key, name, app, comment, wanted, window, source=()):
        self.KEY, self.NAME, self.app, self.comment = key, name, app, comment
        self.wanted = [*source, *wanted]
        self.window = window  # what the command looks like of the part that draws its window

    def ready(self):
        """True if it is here, with the part of the graphics driver that has to match the computer's own one."""
        if not (FLATPAK / "app" / self.app / "current/active").exists():
            return False
        told = subprocess.run(["flatpak", "--gl-drivers"], capture_output=True, text=True).stdout.split()
        return all((FLATPAK / f"runtime/org.freedesktop.Platform.GL.{name}").exists() for name in told if name.startswith("nvidia-"))

    def running(self):
        """The number of its process, or None."""
        told = subprocess.run(["flatpak", "ps", "--columns=pid,application"], capture_output=True, text=True).stdout
        return next((int(line.split()[0]) for line in told.splitlines() if line.split()[1:] == [self.app]), None)

    def showing(self):
        """True when the part of it runs that draws its window."""
        return not subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", self.window], stdout=subprocess.DEVNULL).returncode

    def games(self):
        """The numbers of the processes that need the whole computer: Wine's servers, one for each Windows game."""
        found = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "wineserver"], capture_output=True, text=True).stdout
        return set(found.split())

    def fetch(self):
        say(f"\n== Getting {self.NAME}")
        for job in (["install", *self.wanted], ["update"]):  # the second one brings what a new graphics driver needs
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
        # Its own menu entry would leave out what Valcon does for games.
        MENU.mkdir(parents=True, exist_ok=True)
        (MENU / f"{self.app}.desktop").write_text(
            f"[Desktop Entry]\nType=Application\nName={self.NAME}\nComment={self.comment}\n"
            f"Exec=valcon-gaming play {self.KEY} %U\nIcon={self.app}\nCategories=Game;\nMimeType=x-scheme-handler/{self.KEY};\n")
        say(f"\n{self.NAME} is ready.")

    def run(self, links):
        """Open it and wait until it ends. Each game has the computer to itself while it runs."""
        process, helped = subprocess.Popen(fastest("flatpak", "run", "--user", self.app, *links)), set()
        store("update", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # a new version starts the next time
        while True:
            now = self.games()
            for game in now - helped:
                start_unit("valcon-game", game)
            helped = now
            with contextlib.suppress(subprocess.TimeoutExpired):
                return process.wait(3)


class Stream(Launcher):
    """The game runs elsewhere, so the program itself is what must not be disturbed."""

    def games(self):
        return {str(number)} if (number := self.running()) else set()


HEROIC = Launcher(
    "heroic", "Heroic", "com.heroicgameslauncher.hgl", "Play games from Epic, GOG and Amazon",
    # Heroic itself, and the part that limits and counts the frames of its games.
    ["app/com.heroicgameslauncher.hgl/x86_64/stable", "runtime/org.freedesktop.Platform.VulkanLayer.MangoHud/x86_64/26.08"],
    "heroic.*--type=renderer")
GEFORCENOW = Stream(
    "geforcenow", "GeForce NOW", "com.nvidia.geforcenow", "Play Fortnite, Call of Duty and more over the internet",
    ["app/com.nvidia.geforcenow/x86_64/master"], "GeForceNOW.*--type=renderer",
    source=["--from", "/usr/share/valcon-gaming/geforcenow.flatpakrepo"])  # NVIDIA's own place, with its key
