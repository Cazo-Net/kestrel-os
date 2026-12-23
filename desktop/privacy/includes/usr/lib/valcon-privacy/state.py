"""Work out what the privacy switch really does right now.

Nothing here comes from what the user asked for. The routes and DNS servers are the ones the
system uses at this moment, and the block and the server's answers come from
valcon-privacy-watch.service, which asks the kernel.
"""
import ipaddress
import json
import re
import subprocess
import time

from vpn import TUNNEL, NM

# Addresses to ask the routing table about. Nothing is sent to them. Two for each kind, because
# some VPNs replace the default route with two halves.
PLACES = {"IPv4": ("9.9.9.9", "198.41.0.4"), "IPv6": ("2620:fe::fe", "2001:503:ba3e::2:30")}
STALE = 10
# Private name lookups: this computer asks its own Unbound, which asks one of these.
NAMES = "127.0.0.54"
SERVICES = {"quad9": ("9.9.9.9", "2620:fe::fe"), "cloudflare": ("1.1.1.1", "2606:4700:4700::1111")}


def way(address):
    """"vpn", "outside" or "none": where a packet to this address would go."""
    p = subprocess.run(["ip", "-o", "route", "get", address], capture_output=True, text=True)
    device = re.search(r" dev (\S+)", p.stdout)
    if p.returncode or not device or re.match(r"(unreachable|prohibit|blackhole)", p.stdout):
        return "none"
    return "vpn" if device[1] == TUNNEL else "outside"


def ways(addresses):
    found = {way(a) for a in addresses}
    return "outside" if "outside" in found else "vpn" if "vpn" in found else "none"


def address():
    """This computer's own address inside the VPN, or None. A VPN started in a terminal counts too."""
    p = subprocess.run(["ip", "-j", "-d", "address", "show", "up"], capture_output=True, text=True)
    try:
        links = [link for link in json.loads(p.stdout) if link.get("linkinfo", {}).get("info_kind") in ("tun", "wireguard")]
    except ValueError:
        return None
    links.sort(key=lambda link: link["ifname"] != TUNNEL)
    found = [a for link in links for a in link["addr_info"] if a["scope"] == "global"]
    found.sort(key=lambda a: a["family"] != "inet")
    return found[0]["local"] if found else None


def servers_in_use():
    try:
        lines = open("/etc/resolv.conf").read().splitlines()
    except OSError:
        return []
    return [f[1] for f in (line.split() for line in lines) if len(f) > 1 and f[0] == "nameserver"]


def names():
    """The service that private name lookups are set to, or None."""
    try:
        chosen = open("/etc/unbound/valcon-names.conf").readline().strip("# \n").split(":")[0]
    except OSError:
        return None
    return chosen if chosen in SERVICES else None


def dns():
    servers = servers_in_use()
    if NAMES in servers and names():
        return ways(SERVICES[names()])
    servers = [s for s in servers if not ipaddress.ip_address(s.split("%")[0]).is_loopback] or servers
    return ways(servers) if servers else "none"


def watched():
    """What the root service saw, or None if it is not running."""
    try:
        seen = json.load(open("/run/valcon-privacy/status.json"))
    except (OSError, ValueError):
        return None
    return seen if abs(time.time() - seen["time"]) < STALE else None


def read(switch):
    active = switch.active()
    connected = bool(active) and active.get_state() == NM.ActiveConnectionState.ACTIVATED
    seen = watched()
    routes = {kind: ways(places) for kind, places in PLACES.items()} | {"DNS": dns()}
    block = "unknown" if seen is None and block_wanted() else "on" if seen and seen["in_force"] else \
            "paused" if seen and seen.get("paused") else \
            "failed" if seen and seen["wanted"] else "off"
    answers = None
    if connected and seen:
        silent = seen["unanswered"] and time.time() - seen["unanswered"] > 10
        answers = not silent and (not seen["wireguard"] or time.time() - seen["handshake"] < 195)
    result = {"vpn": active.get_id() if active else None, "connected": connected, "block": block, "answers": answers, "routes": routes,
              "address": address(), "names": names() if NAMES in servers_in_use() else None}
    outside = [kind for kind, w in routes.items() if w == "outside"]
    if block in ("unknown", "failed"):
        kind, title = "unknown", "The block is not working"
        detail = "You asked to block traffic outside the VPN, but that can't be confirmed. Treat this connection as not private."
    elif block == "paused":
        kind, title = "waiting", "The block rests while you sign in"
        detail = "Until you are signed in to this network, traffic can leave this computer outside the VPN. Then the block comes back."
    elif not connected and block == "on":
        kind = "blocked"
        title = "Connecting. Internet is blocked until then" if active else "Internet is blocked"
        detail = "The VPN is not connected, so nothing leaves this computer. Turn the VPN on, or remove the block. " \
                 "If this network wants a sign-in first, as in a hotel, choose “Sign in to a network”."
    elif active and not connected:
        kind, title, detail = "waiting", "Connecting", "Until it is connected, traffic goes over your normal connection."
    elif not connected:
        kind, title, detail = "off", "Off", "Traffic goes over your normal connection."
    elif answers is False:
        kind, title, detail = "waiting", "The VPN server is not answering", "Traffic sent into the VPN is not getting through."
    elif "vpn" not in routes.values() or outside:
        kind = "partial"
        if block == "on":
            title = "On for some addresses. The rest is blocked"
            detail = "This VPN reaches only certain networks, such as a client's. Everything else is blocked."
            if outside == ["IPv6"]:
                kind, title = "on", "On"
                detail = "All traffic goes through the VPN. It carries no IPv6, so IPv6 is blocked."
        elif "IPv4" in outside:
            title = "On for some addresses only"
            detail = "This VPN reaches only certain networks, such as a client's. The rest goes over your normal connection."
        else:
            title = f"On, but {' and '.join(outside)} goes outside" if outside else "On, but nothing uses it"
            detail = "Turn on the block below to stop that."
    else:
        kind, title, detail = "on", "On", "All traffic goes through the VPN."
        if block == "off":
            detail += " If it drops, traffic goes over your normal connection again."
    return {"state": kind, "title": title, "detail": detail, **result}


def block_wanted():
    try:
        open("/etc/valcon-privacy/block.json").close()
        return True
    except OSError:
        return False
