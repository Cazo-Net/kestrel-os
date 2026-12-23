"""Get Steam from Valve, and run it. This is for the gaming account."""
import contextlib
import os
import pathlib
import re
import signal
import subprocess
import tempfile
import time

from valcon_apps.addon import Problem, say, span, tell
from valcon_apps.awake import Awake
from valcon_apps.launch import fastest, start_unit

KEY, NAME = "steam", "Steam"
HOME = pathlib.Path.home()
STEAM = HOME / ".steam/debian-installation"  # where Debian's steam-installer puts it
LOG = STEAM / "logs/bootstrap_log.txt"
READY = HOME / ".local/state/valcon/steam-ready"
COMMAND = "/usr/games/steam"
QUIET = "/usr/lib/valcon-gaming/quiet"  # has a zenity that opens no boxes, but writes down what Steam says
UNPACKED = 3.4  # how much bigger Steam's files are than the download
MUCH = 5_000_000  # bytes a minute, less than any download that is worth waiting for, and more than Steam writes while it waits


def ready():
    """True once Steam is complete. From then on it keeps itself up to date."""
    return READY.exists() and (STEAM / "steam.sh").exists()


def running():
    """The number of Steam's process, or None."""
    try:
        number = int((HOME / ".steam/steam.pid").read_text())
        name = pathlib.Path(f"/proc/{number}/comm").read_text().strip()
    except (OSError, ValueError):
        return None
    return number if name.startswith("steam") else None


def showing():
    """True when Steam's own browser runs, which draws all its windows."""
    return not subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "steamwebhelper"], stdout=subprocess.DEVNULL).returncode


def games():
    """The process numbers of the helpers that Steam keeps above its running games, one for each."""
    found = set()
    for entry in os.scandir("/proc"):
        with contextlib.suppress(OSError):  # it has ended by now
            if entry.name.isdigit() and entry.stat().st_uid == os.getuid():
                first, helps, _ = pathlib.Path(entry, "cmdline").read_bytes().partition(b"\0SteamLaunch\0")
                if helps and first.endswith(b"/reaper"):
                    found.add(entry.name)
    return found


class Download:
    """Keeps the computer awake while Steam downloads a game, because Steam lets it go to sleep in the middle:
    https://github.com/ValveSoftware/steam-for-linux/issues/13803"""

    def __init__(self):
        self.awake, self.looked, self.busy, self.written = Awake("Steam"), 0, 0, 0

    def look(self):
        """Once a minute, see how much Steam has written to the disk. After five quiet minutes, the download is over."""
        now = time.monotonic()
        if now - self.looked < 60:
            return
        before, self.looked, self.written = self.written, now, written()
        if self.written - before > MUCH:
            self.busy = now
            self.awake.hold("A game is downloading")
        elif now - self.busy > 300:
            self.awake.let_go()


def written():
    """How many bytes Steam has written to the disk since it started."""
    with contextlib.suppress(OSError):  # it hasn't started, or has ended
        return int(re.search(r"^write_bytes: (\d+)", pathlib.Path(f"/proc/{running()}/io").read_text(), re.M)[1])
    return 0


def run(links):
    """Open Steam and wait until it ends. Each game has the computer to itself while it runs."""
    process, helped, download = subprocess.Popen(fastest(COMMAND, *links)), set(), Download()
    while True:
        now = games()
        for game in now - helped:
            start_unit("valcon-game", game)
        helped = now
        download.look()
        with contextlib.suppress(subprocess.TimeoutExpired):
            return process.wait(3)


def fetch():
    """Download Steam without its own windows: Debian's installer gets a small part, and that part gets the rest."""
    say("\n== Getting Steam")
    # Steam's old part first gets its new version, and that one gets the 64-bit client. The last round finds nothing new.
    for start, end in ((0, .5), (.5, 1), (1, 1), (1, 1)):
        with span(start, end):
            if not update():
                READY.parent.mkdir(parents=True, exist_ok=True)
                READY.touch()
                return say("\nSteam is ready.")
    raise Problem("Steam does not finish its update. Try again later.")


def update():
    """Let Steam update itself once. True if it found something to update."""
    seen = LOG.stat().st_size if LOG.exists() else 0
    says = tempfile.NamedTemporaryFile("r")
    environment = {**os.environ, "PATH": f"{QUIET}:{os.environ['PATH']}", "STEAM_SAYS": says.name}
    environment.pop("DISPLAY", None)  # In spite of -textmode, the 64-bit client shows its progress in a grey window.
    process = subprocess.Popen([COMMAND, "-textmode", "-exitsteam"], env=environment, stdin=subprocess.DEVNULL,
                               start_new_session=True)
    started, updated, size, wrong = False, False, 0, ""
    try:
        while True:
            ended = process.poll() is not None
            if LOG.exists():
                with LOG.open(errors="replace") as file:
                    file.seek(seen if LOG.stat().st_size >= seen else 0)
                    lines = file.read().splitlines()
                    seen = file.tell()
                for line in lines:
                    text = line.partition("] ")[2]
                    if got := re.match(r"Downloading update \((\d+) of (\d+) KB\)", text):
                        updated, size = True, int(got[2])
                        tell(.6 * int(got[1]) / size, f"Downloading, {int(got[1]) // 1000} of {size // 1000} MB")
                    elif text.startswith("Extracting package"):
                        tell(.6, "Unpacking")
                    elif text.startswith("Installing update"):
                        updated = True  # also without a download, when the last try was stopped after it
                        tell(.9, "Installing")
                    elif text.startswith("Startup - Steam Client launched"):
                        started = True
                    elif text.startswith("Error: "):
                        wrong = text[7:]
                    if text and not got:
                        say(text)
            if ended:
                break
            unpacked = folder_size(STEAM / "package/tmp") if size else 0
            if unpacked and (STEAM / "package/tmp").exists():
                tell(.6 + .3 * min(1, unpacked / (size * 1024 * UNPACKED)), "Unpacking")
            time.sleep(.5)
    finally:
        if process.poll() is None:  # This was stopped. Steam goes on from there the next time.
            os.killpg(process.pid, signal.SIGTERM)
            process.wait()
    if wrong or not started:
        reason = says.read().strip()
        say(reason)
        raise Problem(wrong or " ".join(reason.partition("\n\n")[0].split())
                      or "Valve's download did not arrive. Check your connection and try again.")
    return updated


def folder_size(folder):
    size = 0
    for place, _, names in os.walk(folder):
        for name in names:
            with contextlib.suppress(FileNotFoundError):  # Steam moves its files away while they are counted
                size += os.lstat(os.path.join(place, name)).st_size
    return size
