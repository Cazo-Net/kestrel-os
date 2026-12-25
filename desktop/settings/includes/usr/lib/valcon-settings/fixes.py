"""The "Fix it" buttons: look for what is wrong, repair it, and say in plain words what it was.

Each function returns one or two sentences for the user. It changes as little as it can: starting
a service or an adapter again comes last, because programs notice that.
"""
import json
import re
import time

from system import Failed, NoAnswer, as_root, has, run

REPAIR = "/usr/lib/valcon-settings/repair"
SOUND = ("wireplumber.service", "pipewire-pulse.service", "pipewire.service")
QUIET, COMFORTABLE = 10, 40   # percent
# The computer asks this server for its updates anyway.
SERVER = "deb.debian.org"


def wait_for(look, seconds):
    end = time.monotonic() + seconds
    while True:
        try:
            if found := look():
                return found
        except Failed:
            pass
        if time.monotonic() > end:
            return None
        time.sleep(0.5)


# Sound

def pactl(*words):
    return run("pactl", *words, timeout=5)


def outputs():
    """(speakers and headphones, the one in use)"""
    sinks = [s for s in json.loads(pactl("-f", "json", "list", "sinks") or "[]") if s["name"] != "auto_null"]
    name = pactl("get-default-sink")
    return sinks, next((s for s in sinks if s["name"] == name), None)


def plugged_in(sink):
    port = next((p for p in sink.get("ports") or [] if p["name"] == sink.get("active_port")), None)
    return not port or port.get("availability") != "not available"


def loudness(thing):
    return max((int(c["value_percent"].strip("% ")) for c in thing["volume"].values()), default=0)


def small_things():
    """What stops the sound although the service is well. None when there is no output at all."""
    sinks, now = outputs()
    if not sinks:
        return None
    done = []
    if not now or not plugged_in(now):
        better = next((s for s in sinks if s is not now and plugged_in(s)), None)
        if better:
            pactl("set-default-sink", better["name"])
            done.append(f"The sound went to {now['description']}, where nothing is plugged in. It goes to {better['description']} now." if now
                        else f"The sound goes to {better['description']} now.")
            now = better
    if not now:
        return None
    if now["mute"]:
        pactl("set-sink-mute", now["name"], "0")
        done.append("The sound was muted. It is on again.")
    level = loudness(now)
    if level < QUIET:
        level = COMFORTABLE
        done.append(f"The volume was almost at zero. It is at {level} % now.")
    # Some adapters forget their volume while the computer sleeps, and a change sets it again.
    pactl("set-sink-volume", now["name"], f"{level - 1}%")
    pactl("set-sink-volume", now["name"], f"{level}%")
    for program in json.loads(pactl("-f", "json", "list", "sink-inputs") or "[]"):
        if program["mute"]:
            pactl("set-sink-input-mute", program["index"], "0")
            done.append(f"{program['properties'].get('application.name', 'A program')} was muted. It is not any more.")
    return done


def sound():
    try:
        done = small_things()
        if done:
            return " ".join(done)
    except NoAnswer:
        pass
    except Failed:   # the service is not there
        pass
    # A stuck service doesn't end when asked to.
    run("systemctl", "--user", "kill", "--signal=KILL", *SOUND, check=False, timeout=15)
    run("systemctl", "--user", "reset-failed", *SOUND, check=False, timeout=15)
    run("systemctl", "--user", "restart", *reversed(SOUND), timeout=30)
    # It knows its outputs a moment before it knows which one is in use.
    if not wait_for(lambda: outputs()[1], 8) and not outputs()[0]:
        return ("The sound service was started again, but this computer shows no speakers or headphones. "
                "Unplug them and plug them in again, or restart the computer.")
    done = small_things() or []
    return " ".join(["The sound service was started again. If a program stays silent, close it and open it again.", *done])


# Bluetooth

def bluetooth():
    from pages.bluetooth import look, turn
    from system import call
    found = []
    if run("systemctl", "is-active", "bluetooth.service", check=False) == "active":
        try:
            run("busctl", "--system", "--timeout=4", "call", "org.bluez", "/", "org.freedesktop.DBus.Peer", "Ping")
            found = look()[1]
        except Failed:   # stuck
            pass
    joined = {d["path"] for d in found if d.get("Connected")}
    as_root(REPAIR, "bluetooth")
    if not wait_for(lambda: look()[0], 10):
        raise Failed("The Bluetooth adapter did not come back. Turn the computer off, wait ten seconds, and turn it on again.")
    turn(True)
    # Headphones wait to be called. Keyboards and mice come back by themselves.
    back, silent = [], []
    for device in look()[1]:
        if device["path"] in joined or device.get("Icon", "").startswith("audio"):
            name = device.get("Alias") or device.get("Address", "")
            try:
                call("org.bluez", device["path"], "org.bluez.Device1", "Connect", system=True)
                back.append(name)
            except Failed:
                silent.append(name)
    said = "Bluetooth was started again."
    if back:
        return f"{said} Connected: {', '.join(back)}."
    if silent:
        return f"{said} {', '.join(silent)} did not answer. Turn it off and on, and choose Connect."
    return said


# Internet

def answer():
    """What a web server says: "yes", "portal" for a network that wants a sign-in first, or ""."""
    import http.client     # only here, because it takes a while to load
    try:
        found = run("getent", "ahosts", SERVER, timeout=8).split()
    except Failed:
        return "no names"
    if not found:
        return "no names"
    try:
        ask = http.client.HTTPConnection(SERVER, timeout=8)
        ask.request("HEAD", "/debian/")
        said = ask.getresponse()
    except (OSError, http.client.HTTPException):
        return ""
    where = said.getheader("Location") or ""
    return "portal" if said.status >= 300 and "debian.org" not in where else "yes"


def internet():
    """(what to say, whether starting the adapter again could help)"""
    from pages.network import details, devices
    active = next((d for d in devices() if d["state"] == "connected"), None)
    if not active:
        return "No network is connected. Choose a Wi-Fi network above, or plug in a cable.", True
    said = answer()
    if said != "yes" and has("valcon-privacy") and run("valcon-privacy", "signin", "--check", check=False, timeout=45) == "portal":
        said = "portal"   # also seen where the lookups above don't work before the sign-in
    import proxy
    kind, way = proxy.now()
    if kind == "address" and said != "portal":
        if not proxy.answers(way):
            return f"Your programs go through the proxy {way}, which does not answer in this network. Turn it off under Proxy in the advanced settings.", False
        if said != "yes":
            return f"This network lets nothing out except through a proxy. {way} answers, and your programs use it.", False
    if said == "yes":
        return "The internet works.", False
    if said == "portal":
        return "This network wants you to sign in first. Choose Sign in above.", False
    privacy = json.loads(run("valcon-privacy", "status", "--json", check=False) or "{}") if has("valcon-privacy") else {}
    if privacy.get("state") == "blocked":
        return f"{privacy['title']}. {privacy['detail']}", False
    if said == "no names" and privacy.get("names"):
        return "Private name lookups get no answer in this network. Turn them off above to use the network's own server.", False
    own = details(run("nmcli", "-g", "GENERAL.CON-UUID", "device", "show", active["name"])).get("ipv4.dns", "--")
    if said == "no names" and own not in ("", "--"):
        return f"The DNS server set by hand, {own}, does not answer. Empty that field in the advanced settings above.", False
    router = run("nmcli", "-g", "IP4.GATEWAY", "device", "show", active["name"])
    if router:
        run("ping", "-c", "2", "-W", "2", router, check=False, timeout=10)
        near = run("ip", "neigh", "show", router, check=False)
        if near and "FAILED" not in near and "INCOMPLETE" not in near:
            if privacy.get("vpn"):
                return "The network works, but nothing comes through the VPN. Turn it off, or choose another one.", False
            return "Your router answers, but the internet behind it doesn't. Turn the router off, wait ten seconds, and turn it on again.", False
    return "The router does not answer. Go closer to it, or turn it off and on again.", True


def network():
    from pages.network import devices
    try:
        run("nmcli", "general", "status", timeout=6)
        said, adapter = internet()
    except Failed:   # NetworkManager is stuck or ended
        adapter = True
    if not adapter:
        return said + " Nothing was changed."
    as_root(REPAIR, "network")
    wait_for(lambda: any(d["state"] == "connected" for d in devices()), 30)
    said, still = internet()
    return ("The network adapter was started again, but that did not help. " if still else "The network adapter was started again. ") + said
