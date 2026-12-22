"""How many frames games may draw, and how often the monitors show a new one. This is for the gaming account."""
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
        return subprocess.run(["kscreen-doctor", f"output.{self.name}.{setting}.{value}"], capture_output=True).returncode == 0

    def follow(self, on):
        return self.set("vrrpolicy", "automatic" if on else "never")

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


def prepare():
    """Get ready to start games. KDE already runs each monitor at its highest speed, but leaves variable refresh off."""
    os.environ["MANGOHUD"] = "1"
    if not HUD.exists():
        set_hud(0, False)
    try:
        told = subprocess.run([ASK[0], *ASK[1]], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return
    seen = SEEN.read_text().split() if SEEN.exists() else []
    new = [m for m in monitors(told) if m.follows is not None and m.name not in seen and m.follow(True)]
    if new:  # only once for each, so that switching it off lasts
        SEEN.parent.mkdir(parents=True, exist_ok=True)
        SEEN.write_text("\n".join(seen + [m.name for m in new]) + "\n")
