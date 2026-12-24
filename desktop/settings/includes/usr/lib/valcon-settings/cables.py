"""Which cable networks the user chose for the phone link.

NetworkManager keeps one "Wired connection" for every cable network, so its firewall zone alone can't tell
home from a client's office. The hardware address of the router can.
"""
import json
import os
import pathlib
import socket
import subprocess

FILE = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "valcon-phone.json"


def _ip(*args):
    done = subprocess.run(["/usr/sbin/ip", "-j", *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    try:
        return json.loads(done.stdout or "[]")
    except ValueError:
        return []


def router(device):
    """The hardware address of the router behind a cable, "" while it has not answered yet, None without a router."""
    for family in ("-4", "-6"):
        gateway = next((r["gateway"] for r in _ip(family, "route", "show", "default", "dev", device) if "gateway" in r), None)
        if gateway:
            break
    else:
        return None
    for near in _ip("neigh", "show", "to", gateway, "dev", device):
        if near.get("lladdr") and not {"FAILED", "INCOMPLETE"} & set(near.get("state", ())):
            return near["lladdr"].lower()
    # Any packet makes the kernel ask for the address. Port 9 throws away what it gets.
    with socket.socket(socket.AF_INET6 if ":" in gateway else socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, device.encode())
            s.sendto(b"", (gateway, 9, 0, socket.if_nametoindex(device)) if ":" in gateway else (gateway, 9))
        except OSError:
            pass
    return ""


def chosen():
    """{connection: [routers]}"""
    try:
        found = json.loads(FILE.read_text())
        return {uuid: [r for r in routers if isinstance(r, str)] for uuid, routers in found.items() if isinstance(routers, list)}
    except (OSError, ValueError, AttributeError):
        return {}


def choose(uuid, address, on):
    """Remember or forget one network. Returns whether this connection has a chosen network left."""
    now = chosen()
    routers = [r for r in now.pop(uuid, []) if r != address] + ([address] if on else [])
    if routers:
        now[uuid] = routers
    FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = FILE.with_suffix(".new")
    new.write_text(json.dumps(now))
    new.replace(FILE)
    return bool(routers)
