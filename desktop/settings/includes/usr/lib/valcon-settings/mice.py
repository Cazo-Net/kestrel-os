"""What a gaming mouse keeps in its own memory: steps per inch, reports per second and lights.

ratbagd talks to the mouse. D-Bus starts it when the page for the mouse opens."""
from system import Failed, call, get, get_all, put

BUS, ROOT = "org.freedesktop.ratbag1", "/org/freedesktop/ratbag1"
# Round numbers to choose from, where a mouse can do hundreds of them.
USUAL = {400, 600, 800, 1000, 1200, 1600, 2000, 2400, 3200, 4000, 5000, 6400, 8000, 10000, 12000, 16000, 20000, 25600, 32000}
OFF, STEADY, CYCLE, BREATHING = range(4)
LIGHTS = {OFF: "Off", STEADY: "One color", CYCLE: "Changing colors", BREATHING: "Breathing"}
COLORED = STEADY, BREATHING


def _all(path, kind):
    return get_all(BUS, path, f"{BUS}.{kind}", system=True)


def _put(path, kind, name, signature, *value):
    put(BUS, path, f"{BUS}.{kind}", name, signature, *value, system=True)


def _dots(resolution):
    """Some mice have a number for each direction."""
    value = resolution["Resolution"]
    return value[0] if isinstance(value, list) else value


def _mouse(path):
    device = _all(path, "Device")
    profile_path, profile = next((p, found) for p in device["Profiles"] if (found := _all(p, "Profile"))["IsActive"])
    resolution = next(({"path": p, **found} for p in profile["Resolutions"] if (found := _all(p, "Resolution"))["IsActive"]), None)
    can = sorted(set(resolution["Resolutions"])) if resolution else []
    if len(can) > 12:
        can = [n for n in can if n in USUAL]
    lights = [{"path": p, **_all(p, "Led")} for p in profile["Leds"]]
    lights = [light for light in lights if set(light["Modes"]) - {OFF}]
    return {"path": path, "name": device["Name"], "profile": profile_path,
            "resolution": resolution and resolution["path"], "dots": resolution and _dots(resolution),
            "both": bool(resolution) and isinstance(resolution["Resolution"], list), "can": can,
            "rate": profile["ReportRate"], "rates": sorted(profile["ReportRates"]),
            "lights": [light["path"] for light in lights], "light": lights[0]["Mode"] if lights else None,
            "modes": [m for m in LIGHTS if all(m in light["Modes"] for light in lights)] if lights else [],
            "colorful": bool(lights) and lights[0]["ColorDepth"] > 0, "color": lights[0]["Color"] if lights else None}


def mice():
    """The mice here that keep settings of their own."""
    found = []
    try:
        for path in get(BUS, ROOT, f"{BUS}.Manager", "Devices", system=True):
            try:
                found.append(_mouse(path))
            except (Failed, StopIteration, KeyError):
                continue   # unplugged, or asleep
    except Failed:
        pass
    return found


def _keep(mouse):
    """Write the changes into the mouse."""
    if call(BUS, mouse["path"], f"{BUS}.Device", "Commit", system=True):
        raise Failed("The mouse didn't take that. Move it, so that it is awake, and try again.")


def set_dots(mouse, dots):
    _put(mouse["resolution"], "Resolution", "Resolution", "v", *(("(uu)", dots, dots) if mouse["both"] else ("u", dots)))
    _keep(mouse)


def set_rate(mouse, rate):
    _put(mouse["profile"], "Profile", "ReportRate", "u", rate)
    _keep(mouse)


def set_light(mouse, mode, color=None):
    for path in mouse["lights"]:
        _put(path, "Led", "Mode", "u", mode)
        if color:
            _put(path, "Led", "Color", "(uuu)", *color)
    _keep(mouse)
