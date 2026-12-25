"""Steam on the user's own desktop, like any app. It comes from Flathub, and runs in Flatpak's sandbox: games see neither
the user's files, nor the drives that are plugged in, nor the other programs that run."""
import os
import re
import shutil
import subprocess

import steam
from flatpaks import FLATPAK, MENU, Launcher, store
from games import look_after
from valcon_apps.addon import Problem
from valcon_apps.launch import fastest

APP = "com.valvesoftware.Steam"
COUNTER = "runtime/org.freedesktop.Platform.VulkanLayer.MangoHud/x86_64/26.08"  # limits and counts the frames
FOLDER = steam.HOME / f".var/app/{APP}/.local/share/Steam"
SETTINGS = FLATPAK / "overrides" / APP
# Flathub gives Steam these, for libraries on other disks and for background music. A client's files can be on such a disk, and
# UDisks could open one that is plugged in.
CLOSED = [*(f"--nofilesystem={place}" for place in ("/mnt", "/media", "/run/media", "xdg-music", "xdg-pictures")),
          "--system-no-talk-name=org.freedesktop.UDisks2"]
FREE_GB, UNPACK_GB = 8, 5  # the sandbox takes 2.4 GB, and Steam 5 GB while it unpacks itself
# Flathub's start script asks for a package with which every program can make virtual keyboards. Valcon leaves that out.
ASKED = steam.HOME / f".var/app/{APP}/.local/share/steam-wrapper/messages/no-input-dev-perms"


class Steam(Launcher):
    OPEN = ""
    WINDOW = "steam"  # without it the bar takes Steam's windows for "Gaming mode", whose entry is named steam.desktop

    def ready(self):
        return super().ready() and steam.ready(FOLDER)

    def left(self):
        """True if anything of it is on the disk, also after a download or a removal that was cut short."""
        return (FLATPAK / "app" / APP / "current").is_symlink() or (steam.HOME / ".var/app" / APP).exists()

    def stopped(self):
        """What to say when it stopped right after it started."""
        told = subprocess.run(["flatpak", "info", "--user", "--show-permissions", APP], capture_output=True, text=True).stdout
        files = re.search(r"^filesystems=(.*)", told, re.M)
        if files and {file.partition(":")[0] for file in files[1].split(";")} & {"home", "host", "~", str(steam.HOME)}:
            # Flathub's start script refuses that.
            return "Steam doesn't start while it may open your whole home folder. Take that back in Valcon Settings, under App permissions."
        return "Steam stopped right after it started."

    def process(self):
        """The number of Steam's own process, or None."""
        told = subprocess.run(["pgrep", "-u", str(os.getuid()), "-o", "-x", "steam"], capture_output=True, text=True).stdout
        return int(told) if told else None

    def games(self):
        return steam.games()

    def showing(self):
        return steam.showing()

    def fetch(self):
        needed = UNPACK_GB if (FLATPAK / "app" / APP / "current").exists() else FREE_GB
        if not FOLDER.exists() and shutil.disk_usage(steam.HOME).free < needed * 10**9:
            raise Problem(f"At least {needed} GB of free disk space is needed, before any games.")
        super().fetch()
        if not SETTINGS.exists():  # it can be changed under "App permissions" in Settings, and stays that way
            subprocess.run(["flatpak", "override", "--user", *CLOSED, APP], check=True)
        ASKED.parent.mkdir(parents=True, exist_ok=True)
        ASKED.touch()
        # Without --die-with-parent, the sandbox would go on when this is stopped.
        run = ["flatpak", "run", "--user", "--die-with-parent", "--nosocket=x11", "--nosocket=wayland"]
        if not steam.READY.exists() and not (FOLDER / "bootstrap.tar.xz").exists():
            # This unpacks Steam's first part. Without a screen it goes no further. Its script adds a copy of the archive when all
            # is unpacked. If that was cut short, steam.sh has to go, or the script takes the rest for complete.
            (FOLDER / "steam.sh").unlink(missing_ok=True)
            subprocess.run([*run, APP], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        steam.fetch(start=[*run, f"--command={FOLDER}/ubuntu12_32/steam", APP], folder=FOLDER)

    def remove(self):
        """Delete it with its games, and what only it needed."""
        subprocess.run(["flatpak", "kill", APP], stderr=subprocess.DEVNULL)
        for data, part in (["--delete-data"], APP), ([], COUNTER):
            subprocess.run(["flatpak", "uninstall", "--user", "--noninteractive", *data, part], stderr=subprocess.DEVNULL)
        shutil.rmtree(steam.HOME / ".var/app" / APP, ignore_errors=True)  # a download that was cut short
        for left in (MENU / f"{APP}.desktop", SETTINGS, steam.READY):
            left.unlink(missing_ok=True)
        subprocess.run(["flatpak", "uninstall", "--user", "--noninteractive", "--unused"], stderr=subprocess.DEVNULL)
        if self.left():
            raise Problem("Some of Steam could not be deleted. Restart the computer, and remove it again.")

    def run(self, links):
        process = subprocess.Popen(fastest("flatpak", "run", "--user", APP, *links))
        store("update", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # a new version starts the next time
        return look_after(process, self.games, steam.Download(self.process).look)


STEAM = Steam("steam", "Steam", APP, "Play your games",
              [f"app/{APP}/x86_64/stable", COUNTER], "")
