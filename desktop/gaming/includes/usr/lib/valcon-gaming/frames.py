"""How many frames games may draw, and how often the monitors show a new one."""
import json
import os
import pathlib
import re
import subprocess
from dataclasses import dataclass

# MangoHud counts and limits the frames. It reads this file again when it changes, so a game that runs follows.
HUD = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "MangoHud/MangoHud.conf"
NEW = """\
# The Valcon Gaming window writes the first two lines. The rest is yours:
# https://github.com/flightlessmango/MangoHud#mangohud_config-parameters
fps_limit=0
no_display=1
fps_only
toggle_hud=Shift_R+F12
"""
ASK = ("kscreen-doctor", ["--json"])  # what tells about the monitors
SEEN = pathlib.Path(os.environ.get("XDG_STATE_HOME") or pathlib.Path.home() / ".local/state") / "valcon/monitors-seen"


def hud():
    """The frame limit, where 0 is none, and if games show the counter."""
    text = HUD.read_text() if HUD.exists() else NEW
    limit, hidden = re.search(r"^fps_limit=(\d+)", text, re.M), re.search(r"^no_display(?:=(\d+))?$", text, re.M)
    return int(limit[1]) if limit else 0, not hidden or hidden[1] == "0"


def set_hud(limit, shown):
    text = HUD.read_text() if HUD.exists() else NEW
    for name, value in (("no_display", int(not shown)), ("fps_limit", limit)):
        line = f"{name}={value}"
        text, found = re.subn(rf"^{name}(?:=.*)?$", line, text, flags=re.M)
        text = text if found else f"{line}\n{text}"
    HUD.parent.mkdir(parents=True, exist_ok=True)
    HUD.write_text(text)  # in place, because MangoHud watches this very file


@dataclass
class Monitor:
    name: str
    width: int
    height: int
    speed: float  # pictures per second
    fastest: float  # at the same size
    fastest_mode: str
    follows: bool | None  # if it waits for each frame of a full-screen game; None if it can't

    def set(self, setting, value):
        try:
            return subprocess.run([ASK[0], f"output.{self.name}.{setting}.{value}"], capture_output=True, timeout=5).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def follow(self, on):
        return self.set("vrrpolicy", "automatic" if on else "never")

    def will_follow(self):
        """If it waits for each frame, or does from the next game on."""
        return self.follows or self.follows is False and self.name not in seen()

    def use_fastest(self):
        return self.set("mode", self.fastest_mode)


def monitors(told):
    """The monitors in use, from what ASK told, with the main one first."""
    try:
        outputs = [o for o in json.loads(told)["outputs"] if o["connected"] and o["enabled"]]
    except (ValueError, KeyError):
        return []
    found = []
    for output in sorted(outputs, key=lambda o: o.get("priority", 0)):
        modes = {mode["id"]: mode for mode in output["modes"]}
        now = modes.get(output["currentModeId"])
        if now:
            fastest = max((m for m in modes.values() if m["size"] == now["size"]), key=lambda m: m["refreshRate"])
            found.append(Monitor(output["name"], now["size"]["width"], now["size"]["height"], now["refreshRate"],
                                 fastest["refreshRate"], fastest["id"],
                                 output["vrrPolicy"] != 0 if "vrrPolicy" in output else None))
    return found


def ask():
    """The monitors in use, with the main one first, or none if KDE doesn't answer. It takes about a twentieth of a second."""
    try:
        return monitors(subprocess.run([ASK[0], *ASK[1]], capture_output=True, text=True, timeout=5).stdout)
    except (OSError, subprocess.TimeoutExpired):
        return []


def limits(screens, chosen=0):
    """The frame limits that make sense on these monitors, with 0 for no limit and the one that is chosen now."""
    # A monitor that waits for each frame can do that only below its highest speed. A game that reaches it waits for the monitor
    # instead, and answers later. Three frames less are enough: https://www.blurbusters.com/gsync/gsync101-input-lag-tests-and-settings/5/
    tops = {round(m.speed) - 3 * bool(m.will_follow()) for m in screens} or {60}
    return sorted({0, chosen, *tops, *(number for number in (30, 60, 120) if number < max(tops))})


def seen():
    """The names of the monitors that had their turn in follow_games."""
    return SEEN.read_text().split() if SEEN.exists() else []


def follow_games():
    """Let the monitors wait for each frame of a full-screen game, if they can. KDE already runs them at their highest speed,
    but leaves this off."""
    had = seen()
    new = [m.name for m in ask() if m.follows is not None and m.name not in had and (m.follows or m.follow(True))]
    if new:  # only once for each, so that switching it off lasts
        SEEN.parent.mkdir(parents=True, exist_ok=True)
        whole = SEEN.with_name(f"{SEEN.name}-{os.getpid()}")  # two games can start at once, and neither may read half a list
        whole.write_text("\n".join(had + new) + "\n")
        whole.replace(SEEN)


def prepare():
    """Get ready to start games."""
    os.environ["MANGOHUD"] = "1"
    if not HUD.exists():
        set_hud(0, False)
    follow_games()
