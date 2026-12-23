#!/usr/bin/python3 -I
"""Let an app talk to the lights and extra buttons of mice, keyboards and other gear, or end that.

Started through pkexec: "allow" or "forbid", and the ID of one of the apps below. Linux keeps this
kind of access to itself, so without it such an app from Flathub starts and finds nothing. The rule
is only for the owner of this computer, not for the account that games run in. It leaves out the
part of a keyboard that says which keys are pressed, or any program could read passwords there.
"""
import grp
import json
import os
import pathlib
import subprocess
import sys

# USB numbers of the makers of gaming gear.
GEAR = {"03f0": "HyperX", "046d": "Logitech", "048d": "ITE, in many main boards and laptops", "04d9": "Holtek, in many keyboards",
        "054c": "Sony", "0951": "HyperX", "0b05": "ASUS", "0c45": "Sonix, in many keyboards", "0cf2": "Lian Li", "0fd9": "Elgato",
        "1038": "SteelSeries", "1044": "Gigabyte", "1462": "MSI", "145f": "Trust", "1532": "Razer", "187c": "Alienware", "1b1c": "Corsair",
        "1e71": "NZXT", "1e7d": "Roccat", "2516": "Cooler Master", "258a": "SinoWealth, in Glorious and other mice", "264a": "Thermaltake",
        "26ce": "ASRock", "31e3": "Wooting", "3434": "Keychron", "3842": "EVGA"}
APPS = {"org.openrgb.OpenRGB": GEAR, "com.feaneron.Boatswain": {"0fd9": "Elgato"}}
RULES = pathlib.Path("/etc/udev/rules.d")


def rule(app):
    lines = [f"# Written by Valcon Store: what {app} may talk to",
             'SUBSYSTEM!="hidraw", GOTO="valcon_end"', 'ACTION=="remove", GOTO="valcon_end"',
             "# the part of a keyboard that sends the keys", 'ATTRS{bInterfaceProtocol}=="01", GOTO="valcon_end"']
    lines += [f'ATTRS{{idVendor}}=="{number}", GROUP="sudo", MODE="0660"' for number in APPS[app]]
    return "\n".join([*lines, 'LABEL="valcon_end"', ""])


def close():
    """Take back what a rule gave: udev itself leaves the rights of plugged-in gear as they are."""
    sudo = grp.getgrnam("sudo").gr_gid
    for device in pathlib.Path("/dev").glob("hidraw*"):
        if device.stat().st_gid == sudo:
            os.chown(device, 0, 0)
            device.chmod(0o600)


def main(argv):
    if len(argv) != 2 or argv[0] not in ("allow", "forbid") or argv[1] not in APPS:
        print(json.dumps({"error": "This app has no devices to set up"}))
        return 2
    path = RULES / f"71-valcon-{argv[1]}.rules"
    try:
        if argv[0] == "allow":
            new = path.with_suffix(".new")
            new.write_text(rule(argv[1]))
            new.chmod(0o644)
            new.replace(path)
        else:
            path.unlink(missing_ok=True)
            close()
        for command in ("control", "--reload"), ("trigger", "--settle", "--action=add", "--subsystem-match=hidraw"):
            subprocess.run(["/usr/bin/udevadm", *command], check=True, capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    except (OSError, KeyError, subprocess.SubprocessError) as why:
        print(json.dumps({"error": str(why)}))
        return 1
    print(json.dumps({"done": True}))
    return 0


if __name__ == "__main__":
    os.environ.clear()
    raise SystemExit(main(sys.argv[1:]))
