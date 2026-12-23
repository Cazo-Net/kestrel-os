"""The test for a slow connection: measure each part of the way on its own, and name the one that is slow.

The way is computer, router, internet. The router is asked with ping, and the server with the time
that it takes to open a connection, because many networks drop pings. Both are measured twice: at
rest, and while a download fills the line.
"""
import json
import pathlib
import re
import socket
import statistics
import subprocess
import threading
import time

from system import Failed, has, run

SERVER = "deb.debian.org"   # the computer gets its updates from there anyway
FILE = "/debian/dists/stable/main/Contents-all.gz"
NAMES = ("www.debian.org", "packages.debian.org", "security.debian.org", "lists.debian.org", "bugs.debian.org")
SECONDS, MOST = 8, 100_000_000   # the download ends at whichever comes first
STREAMS = 4   # a single one can't fill a fast line


def ping(address, seconds):
    """(milliseconds, part lost) to the router, or (None, 1) when it doesn't answer pings."""
    count = max(int(seconds / 0.2), 5)
    said = run("ping", "-n", "-i", "0.2", "-c", count, "-W", "1", address, check=False, timeout=seconds + 10)
    times = [float(t) for t in re.findall(r"time=([\d.]+)", said)]
    return (statistics.median(times), 1 - len(times) / count) if times else (None, 1)


def knock(address):
    """Milliseconds until the server accepts a connection."""
    start = time.monotonic()
    with socket.create_connection((address, 80), timeout=4):
        return (time.monotonic() - start) * 1000


def knocks(address, seconds):
    """The usual time out of many, or None when nobody opens."""
    times, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            times.append(knock(address))
        except OSError:
            times.append(4000)
        time.sleep(0.2)
    good = statistics.median(times)
    return good if good < 4000 else None


def lookups():
    """Milliseconds for one name, or None. Nothing in this computer remembers the answers."""
    times = []
    for name in NAMES:
        start = time.monotonic()
        try:
            socket.getaddrinfo(name, 80)
        except OSError:
            continue
        times.append((time.monotonic() - start) * 1000)
    return statistics.median(times) if times else None


class Download:
    """Fetch the same file again and again, and throw it away."""

    def __init__(self, address):
        self.address, self.got, self.stop = address, 0, threading.Event()
        self.start = time.monotonic()
        self.threads = [threading.Thread(target=self.fetch, daemon=True) for _ in range(STREAMS)]
        for thread in self.threads:
            thread.start()

    def fetch(self):
        import http.client     # only here, because it takes a while to load
        while not self.stop.is_set():
            try:
                line = http.client.HTTPConnection(self.address, timeout=5)
                line.request("GET", FILE, headers={"Host": SERVER})
                answer = line.getresponse()
                if answer.status != 200:
                    return
                while (part := answer.read(65536)) and not self.stop.is_set():
                    self.got += len(part)   # a lost count now and then changes nothing here
                    if self.got > MOST:
                        self.finish()
                line.close()
            except (OSError, http.client.HTTPException):
                time.sleep(0.2)

    def finish(self):
        if not self.stop.is_set():
            self.seconds = time.monotonic() - self.start
            self.stop.set()

    def speed(self):
        """Megabits per second"""
        self.finish()
        return self.got * 8 / self.seconds / 1e6


def link(device):
    """What the first part of the way is made of."""
    if device["kind"] == "wifi":
        from pages.network import nm
        for used, signal, frequency in nm("-f", "IN-USE,SIGNAL,FREQ", "device", "wifi", "list", "--rescan", "no", "ifname", device["name"]):
            if used == "*":
                return {"kind": "wifi", "signal": int(signal or 0), "slow_band": int(frequency.split()[0]) < 3000}
        return {"kind": "wifi", "signal": None, "slow_band": False}
    try:
        speed = int(pathlib.Path(f"/sys/class/net/{device['name']}/speed").read_text())
    except (OSError, ValueError):
        speed = -1
    return {"kind": "cable" if device["kind"] == "ethernet" else "mobile", "speed": speed}


def measure():
    from pages.network import devices
    device = next((d for kind in ("ethernet", "wifi", "gsm") for d in devices() if d["kind"] == kind and d["state"] == "connected"), None)
    if not device:
        raise Failed("No network is connected.")
    found = link(device)
    found["vpn"] = json.loads(run("valcon-privacy", "status", "--json", check=False) or "{}").get("vpn") if has("valcon-privacy") else None
    router = run("nmcli", "-g", "IP4.GATEWAY", "device", "show", device["name"])
    found["names"] = lookups()
    try:
        address = socket.getaddrinfo(SERVER, 80, type=socket.SOCK_STREAM)[0][4][0]
    except OSError:
        address = None
    if not address or not (still := knocks(address, 2)):
        raise Failed("The internet can't be reached, so there is no speed to measure. Choose Fix it below.")
    found["server"] = still
    found["router"], found["lost"] = ping(router, 2) if router else (None, 1)
    download = Download(address)
    try:
        time.sleep(1.5)   # until the line is full
        busy = {}
        side = threading.Thread(target=lambda: busy.update(router=ping(router, SECONDS - 3)[0] if router else None))
        side.start()
        found["server_busy"] = knocks(address, SECONDS - 3)
        side.join()
    finally:
        found["down"] = download.speed()
    found["router_busy"] = busy.get("router")
    return found


def verdict(m):
    """One or two sentences on what is slow, and what to do."""
    wifi = m["kind"] == "wifi"
    near = m["router"]
    far = m["server"] - (near or 0)
    wait = (m["server_busy"] or 4000) - m["server"]
    wait_near = (m["router_busy"] or 0) - (near or 0)
    closer = "Go closer to the router" + (", or join its 5 GHz network if it has one." if wifi and m["slow_band"] else ", or use a cable.")
    if wifi and (m["signal"] is not None and m["signal"] < 40 or near and (near > 30 or m["lost"] > 0.1)):
        return f"The Wi-Fi between this computer and the router is the slow part. {closer}"
    if near and (near > 10 or m["lost"] > 0.1):
        return "The way to your router is the slow part, although it is a cable. Try another cable or another socket of the router."
    if m["names"] is None or m["names"] > 200 and m["names"] > 3 * m["server"]:
        return ("Looking up names is the slow part, so each new page starts late. "
                "Try other DNS servers in the advanced settings above, for example 9.9.9.9.")
    if wait > 150:
        if wifi and wait_near > wait / 2:
            return f"The Wi-Fi gets slow as soon as something downloads, so calls and games stutter. {closer}"
        return ("The connection gets slow as soon as something downloads, so calls and games stutter. "
                "Look for “QoS” or “Smart Queue” in your router's settings, and limit big downloads.")
    if m["kind"] == "cable" and 0 < m["speed"] <= 100 and m["down"] > 0.8 * m["speed"]:
        return f"The cable is the limit: it runs at {m['speed']} Mbit/s only. A better cable, or another socket of the router, usually gives 1000."
    if m["down"] < 10 or far > 150:
        if m["vpn"]:
            return "The way through the VPN is the slow part. Choose a server nearer to you, or turn the VPN off and test again to compare."
        return ("Your own network is quick. The slow part is behind the router: the line, or your internet provider. "
                "Test again at another time of day, and show your provider these numbers.")
    return "Nothing is slow right now. If one web site is slow, the site itself is the reason."


def ms(value):
    return "no answer" if value is None else "under 1 ms" if value < 1 else f"{value:.0f} ms"


def numbers(m):
    """What was measured, one line each."""
    down = f"{m['down']:.0f}" if m["down"] >= 10 else f"{m['down']:.1f}"
    return "\n".join((f"Download: {down} Mbit/s" + (" through the VPN" if m["vpn"] else ""),
                      f"To the router: {ms(m['router'])}, while downloading {ms(m['router_busy'])}",
                      f"To the internet: {ms(m['server'])}, while downloading {ms(m['server_busy'])}",
                      f"Looking up a name: {ms(m['names'])}"))


def test():
    try:
        found = measure()
    except subprocess.SubprocessError as problem:
        raise Failed(str(problem)) from None
    return f"{verdict(found)}\n\n{numbers(found)}"
