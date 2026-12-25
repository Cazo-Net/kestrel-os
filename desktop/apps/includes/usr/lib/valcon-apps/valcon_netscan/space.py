"""An approved network: what may be scanned, and what was found there.

It uses the client folders of Valcon AI and Valcon Recon, so a scope that was approved in one
of them counts in all three, and so does an end date or an exclusion.
"""
import fcntl
import ipaddress
import json
import os
import re
import socket
import struct
from pathlib import Path

from valcon_ai.engagement import Engagement, now
from valcon_ai.scope import Scope, ScopeError, is_net, parse_host
from valcon_ai.text import line

HOME = Path.home() / "engagements"
MOST = 4096     # addresses in one scan
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\Z")


class Busy(Exception):
    """This network is already open in another window."""


def networks(scope):
    """The addresses and networks in a scope. Names are for Valcon Recon."""
    return [n for n in (parse_host(t) for t in scope.targets if not t.startswith("*.")) if is_net(n)]


def addresses(scope):
    """Every address that may be scanned, checked one by one against the scope."""
    nets = networks(scope)
    if sum(n.num_addresses for n in nets) > MOST:
        raise ScopeError(f"This scope has more than {MOST} addresses. Approve a smaller network, such as 192.168.1.0/24.")
    found = {}
    for net in nets:
        for address in net.hosts() if net.num_addresses > 2 else net:
            try:
                scope.check(str(address))
            except ScopeError:
                continue  # excluded
            found[str(address)] = None
    if not found:
        raise ScopeError("This scope has no addresses to scan. Names are scanned with Valcon Recon.")
    return list(found)


def read(path):
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def here(route="/proc/net/route", arp="/proc/net/arp"):
    """The local network: its addresses, network card and gateway, as far as the kernel knows. None without one."""
    rows = [r.split() for r in read(route).splitlines()[1:]]
    number = lambda text: ipaddress.ip_address(struct.pack("=I", int(text, 16)))
    gateway = next(((r[0], number(r[2])) for r in sorted(rows, key=lambda r: int(r[6])) if int(r[3], 16) & 3 == 3 and r[1] == "00000000"), None)
    for r in rows:
        if r[1] == "00000000" or int(r[3], 16) & 2 or r[7] == "FFFFFFFF":
            continue
        net = ipaddress.ip_network((number(r[1]), str(number(r[7]))))
        if gateway and r[0] == gateway[0] and gateway[1] in net:
            mac = next((p[3] for p in map(str.split, read(arp).splitlines()[1:]) if p[0] == str(gateway[1])), "")
            return {"network": str(net), "card": r[0], "gateway": str(gateway[1]), "mac": mac}
    return None


def own_addresses(nets):
    """This computer's address on the way to each network. No packet is sent."""
    found = set()
    for net in nets:
        try:
            with socket.socket(socket.AF_INET6 if net.version == 6 else socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((str(net[min(1, net.num_addresses - 1)]), 9))
                found.add(s.getsockname()[0])
        except OSError:
            continue
    return found


def saved():
    """The client folders with something to scan here, the last used first."""
    found = []
    for path in HOME.glob("*/scope.toml") if HOME.is_dir() else ():
        try:
            scope = Scope.load(path)
        except (ScopeError, OSError, ValueError):   # ValueError: it was saved in another encoding than UTF-8
            continue
        if networks(scope):
            result = path.parent / "network.json"
            found.append(((result if result.exists() else path).stat().st_mtime, path.parent, scope))
    return [(folder, scope) for _, folder, scope in sorted(found, key=lambda f: f[0], reverse=True)]


class Network(Engagement):
    """One approved network and the devices seen there."""

    def __init__(self, folder):
        super().__init__(folder)
        self.lock = open(self.folder / ".network-lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.lock.close()
            raise Busy(f"{line(self.scope.client, 60)} is already open in another window.") from None
        self.file = self.folder / "network.json"
        self.devices, self.places, self.scans, self.number = {}, [], [], 0
        try:
            data = json.loads(self.file.read_text())
            number = data["scans"][-1]["number"] if data["scans"] else 0
            self.devices, self.places, self.scans, self.number = data["devices"], data["places"], data["scans"], number
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError):
            os.replace(self.file, self.file.with_name("network-damaged.json"))
        self.came = {}   # address: key of its device, in this scan

    def close(self):
        self.lock.close()

    def save(self):
        new = self.file.with_name("network.json.new")
        with open(new, "w") as f:
            json.dump({"devices": self.devices, "places": self.places, "scans": self.scans}, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, self.file)

    def elsewhere(self, place):
        """Whether the approved local addresses now belong to another network than before.

        192.168.1.0/24 at home and in a hotel are different networks with the same addresses.
        """
        if not place or not place["mac"] or not any(n.overlaps(ipaddress.ip_network(place["network"])) for n in networks(self.scope)
                                                    if n.version == 4):
            return False
        return bool(self.places) and place["mac"] not in self.places

    def remember(self, place):
        if place and place["mac"] and place["mac"] not in self.places:
            self.places.append(place["mac"])

    def job(self, ports):
        """Check the scope as it is now, and return what the engine may contact."""
        self.reload_scope()
        self.scope.check_open()
        return {"addresses": addresses(self.scope), "ports": list(ports)}

    def begin(self, depth):
        self.log("started", scan=f"network, {depth}", number=self.number + 1, targets=self.scope.targets)
        self.number += 1
        self.came = {}
        self.scans.append({"number": self.number, "started": now(), "depth": depth, "result": "unfinished"})

    def finish(self, result):
        self.scans[-1] |= {"ended": now(), "result": result, "devices": len(self.came)}
        self.log("finished", number=self.number, result=result)
        self.save()

    def feed(self, text):
        """Take in one line from the engine, which spoke to unknown devices: believe only what fits. Returns the key that changed."""
        try:
            m = json.loads(text)
            kind = m["kind"]
            address = str(ipaddress.ip_address(m["address"])) if "address" in m else ""
            if kind == "device":
                self.scope.check(address)
                mac = m["mac"] if MAC.match(m["mac"]) else ""
                key = mac if mac and not any(k == mac and a != address for a, k in self.came.items()) else address
                d = self.devices.setdefault(key, {"first": self.number, "name": "", "label": "", "ports": {}})
                d |= {"address": address, "mac": mac, "maker": line(m["maker"], 80), "last": self.number, "seen": now()}
                self.came[address] = key
            elif kind == "name":
                key = self.came[address]
                self.devices[key]["name"] = line(m["name"], 80)
            elif kind == "port":
                key, port = self.came[address], int(m["port"])
                if not 0 < port < 65536:
                    return None
                p = self.devices[key]["ports"].setdefault(str(port), {"first": self.number, "text": ""})
                p["last"], p["text"] = self.number, line(m["text"], 200) or p["text"]
            else:
                return None
            return key
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError, ScopeError):
            return None

    # What the window shows

    def ports(self, d):
        """The ports that were open the last time that the device was seen."""
        return {int(p): v for p, v in sorted(d["ports"].items(), key=lambda i: int(i[0])) if v["last"] == d["last"]}

    def is_new(self, d):
        """Seen for the first time in the latest scan, and not in the very first one, where everything is new."""
        return self.number > 1 and d["first"] == self.number

    def listed(self):
        """Devices of the latest scan first, by address, then those that did not answer."""
        def order(item):
            a = ipaddress.ip_address(item[1]["address"])
            return item[1]["last"] != self.number, a.version, int(a)
        return sorted(self.devices.items(), key=order)

    def table(self):
        """All devices as rows of text, for a spreadsheet."""
        rows = [("Address", "Name", "Your name for it", "Hardware address", "Maker", "Open ports", "Last seen")]
        for _, d in self.listed():
            rows.append((d["address"], d["name"], d["label"], d["mac"], d["maker"], " ".join(map(str, self.ports(d))), d["seen"]))
        return rows
