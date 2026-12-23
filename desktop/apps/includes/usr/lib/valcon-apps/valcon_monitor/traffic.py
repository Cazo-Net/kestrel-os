"""Who on this computer talks to whom, and how much.

The counter in the kernel (see apps/traffic/) tells which socket sent and received how much.
This finds the app behind each socket, and a name and an owner for each address. Nothing here
sends anything: the names come from answers and greetings that pass by anyway, and the owners
from a list on this computer.
"""
import datetime
import ipaddress
import os
import re
import socket
import struct
import time
from collections import deque
from pathlib import Path

import psutil

from valcon_apps import tables
from valcon_apps.ui import plain
from valcon_apps.wire import dns_answer, tls_name
from valcon_netscan.ports import KNOWN

from . import model

SOCKET = "/run/valcon-traffic"
FLOWS, NAMES, SECOND, MADE = 1, 2, 3, 4   # what a message has, as in traffic.h
FLOW = struct.Struct("=QQ16sHHIII4QI16sI")
BIRTH = struct.Struct("=QII")
SAID = struct.Struct("=Q16sII")
DNS, TLS = 1, 2
MAPPED = bytes(10) + b"\xff\xff"      # before an IPv4 address
KINDS = {socket.IPPROTO_TCP: "TCP", socket.IPPROTO_UDP: "UDP", socket.IPPROTO_ICMP: "Ping", socket.IPPROTO_ICMPV6: "Ping", socket.IPPROTO_IGMP: "Groups"}

KEEP = 120             # seconds of history, as many as a chart shows
FEW = 200              # other computers that are listed for one app before the oldest are added up
MANY = 20_000          # entries in a memory of names or sockets, before the older half goes
CLEAR = {21, 23, 80, 512, 513, 514, 1883}   # ports that are not encrypted unless the connection starts with TLS
OVER_UDP = {67: "Network setup (DHCP)", 68: "Network setup (DHCP)", 123: "Time (NTP)", 137: "Windows names", 443: "Web (HTTP/3)", 500: "VPN (IPsec)",
            546: "Network setup (DHCP)", 547: "Network setup (DHCP)", 1194: "VPN (OpenVPN)", 3478: "Calls (STUN)", 4500: "VPN (IPsec)",
            5355: "Local names", 51820: "VPN (WireGuard)"}
INSTALLED = ("/usr/", "/opt/", "/app/")


class NoCounter(Exception):
    """Why there is nothing to see, in words for the user."""


class Counter:
    """The connection to valcon-traffic, which counts as long as this is open."""

    def __init__(self, path=SOCKET):
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET | socket.SOCK_NONBLOCK)
        try:
            self.socket.connect(path)
        except OSError as e:
            self.socket.close()
            raise NoCounter("The traffic counter is not installed or not switched on." if isinstance(e, FileNotFoundError) else
                            "Your account may not see this computer's traffic. An administrator can add it to the group “netdev”."
                            if isinstance(e, PermissionError) else f"The traffic counter does not answer: {e.strerror}.") from None

    def fileno(self):
        return self.socket.fileno()

    def read(self):
        """The messages that have arrived."""
        while True:
            try:
                message = self.socket.recv(1 << 17)
            except BlockingIOError:
                return
            except OSError:
                message = b""
            if not message:
                raise NoCounter("The traffic counter could not start or has stopped. “sudo journalctl -u valcon-traffic” says why.")
            yield message

    def close(self):
        self.socket.close()


def limit(memory):
    """Forget the older half of a full dict."""
    if len(memory) > MANY:
        for key in list(memory)[:MANY // 2]:
            del memory[key]


def address_of(raw):
    if raw.startswith(MAPPED):
        return socket.inet_ntop(socket.AF_INET, raw[12:])
    return socket.inet_ntop(socket.AF_INET6, raw)


class Groups:
    """Control groups by the kernel's number for them, which is also the number of their folder."""

    def __init__(self, root="/sys/fs/cgroup"):
        self.root, self.paths, self.looked = root, {}, None

    def find(self, number):
        if number not in self.paths and (self.looked is None or time.monotonic() - self.looked > 1):
            self.looked, left = time.monotonic(), [self.root]
            while left:
                try:
                    for entry in os.scandir(left.pop()):
                        if entry.is_dir(follow_symlinks=False):
                            self.paths[entry.inode()] = entry.path
                            left.append(entry.path)
                except OSError:
                    pass
        return self.paths.get(number, "")


class Owners:
    """Who runs the network that an address is in, from IPFire's list on this computer. That is often not who runs the website."""

    def __init__(self, path="/usr/share/libloc-location/location.db", routes="/proc/net/route"):
        self.known, self.routes, self.routers = {}, routes, set()
        try:
            import location
            self.list = location.Database(path)
        except (ImportError, OSError):
            self.list = None
        self.refresh()

    def refresh(self):
        """See whether the computer is on another network by now."""
        try:
            lines = [line.split() for line in Path(self.routes).read_text().splitlines()[1:]]
            routers = {socket.inet_ntoa(struct.pack("=I", int(w[2], 16))) for w in lines if w[1] == "00000000" and w[2] != "00000000"}
        except (OSError, ValueError, IndexError):
            routers = set()
        if routers != self.routers:
            self.routers = routers
            self.known.clear()

    def find(self, address):
        """The owner's name, and the country's two letters."""
        found = self.known.get(address)
        if found is None:
            limit(self.known)
            found = self.known[address] = self.look_up(ipaddress.ip_address(address))
        return found

    def look_up(self, ip):
        if str(ip) in self.routers:
            return "Your router", ""
        if ip.is_multicast or str(ip) == "255.255.255.255":
            return "Every device on this network", ""
        if not ip.is_global:
            return "Private network", ""
        network = self.list and self.list.lookup(str(ip))
        if not network:
            return "", ""
        system = self.list.get_as(network.asn) if network.asn else None
        code = network.country_code or ""
        return plain(system.name, 60) if system else "", code if re.fullmatch("[A-Z]{2}", code) else ""


class App:
    """A program, a service, or whatever else talks."""

    def __init__(self, title, note="", icon=""):
        self.title, self.note, self.icon = plain(title, 60) or "Unknown program", plain(note, 100), icon
        self.files, self.processes = {}, {}     # program files, and process numbers with their start times
        self.talks = {}


class Talk:
    """What one app says to one other computer, or to all that go by one name."""

    __slots__ = ("app", "name", "incoming", "others", "addresses", "ports", "cards", "tls", "total", "fresh", "now", "past", "began", "seen", "minute")

    def __init__(self, app, name, incoming):
        self.app, self.name, self.incoming, self.others = app, name, incoming, 0   # no name: many computers, added up
        self.addresses, self.ports, self.cards, self.tls = {}, {}, set(), False
        self.total, self.fresh, self.now, self.minute = [0, 0], [0, 0], (0.0, 0.0), [0, 0]   # received, sent
        self.past = deque(maxlen=KEEP + 1)
        self.began = self.seen = time.time()

    def service(self):
        """What it is about, going by the port."""
        if not self.ports:
            return ""
        if len(self.ports) > 20:
            return f"{len(self.ports)}{'+' * (len(self.ports) >= 1000)} ports"
        (protocol, port), *others = sorted(self.ports, key=self.ports.get, reverse=True)
        kind = KINDS.get(protocol, f"Protocol {protocol}")
        text = kind == "UDP" and OVER_UDP.get(port) or KNOWN.get(port, ("",))[0] or (f"{kind} port {port}" if port else kind)
        return text + (f" and {len(others)} more" if others else "")

    def clear(self):
        """Whether others on the way can probably read it."""
        return not self.tls and any(protocol == socket.IPPROTO_TCP and port in CLEAR for protocol, port in self.ports)

    def swallow(self, other):
        """Add another talk to this one, which stands for many."""
        self.others += 1
        for mine, theirs in ((self.total, other.total), (self.fresh, other.fresh), (self.minute, other.minute)):
            mine[:] = [a + b for a, b in zip(mine, theirs)]
        for service, n in other.ports.items():
            self.port(service, n)
        self.cards |= other.cards
        past = {beat: rates for beat, *rates in self.past}
        for beat, *rates in other.past:
            past[beat] = [a + b for a, b in zip(past.get(beat, (0, 0)), rates)]
        self.past = deque(((beat, *past[beat]) for beat in sorted(past)), maxlen=self.past.maxlen)
        self.began, self.seen = min(self.began, other.began), max(self.seen, other.seen)

    def port(self, service, n):
        if service in self.ports or len(self.ports) < 1000:
            self.ports[service] = self.ports.get(service, 0) + n


class Traffic:
    """Everything that was counted since this was made."""

    def __init__(self, programs, apps, load, root="/proc", groups=None):
        self.programs, self.installed, self.load, self.root = programs, apps, load, root
        self.groups, self.owners = groups or Groups(), Owners()
        self.names, self.hellos = {}, {}     # an address's name, and the name that a socket's connection began with
        self.apps = {}
        self.sockets, self.pairs = {}, {}    # whose a socket or a pair of addresses is, and whether the other side called
        self.found = {}                      # processes looked up in this second
        self.makers = {}                     # who made a socket, as it was then: it can be gone when the first bytes are counted
        self.table, self.tabled = {}, 0      # sockets as the kernel lists them
        self.moving, self.touched = set(), set()
        self.past = deque(maxlen=KEEP + 1)   # received and sent by the whole computer in each second
        self.total, self.now, self.missed, self.beat = [0, 0], (0.0, 0.0), 0, 0
        self.began = time.time()
        self.cards, self.counted, self.gaps, self.start, self.last = {}, [0, 0], deque(maxlen=5), None, None

    @property
    def talks(self):
        return [talk for app in self.apps.values() for talk in app.talks.values()]

    def take(self, message):
        """Read a message of the counter. Returns whether a second is complete."""
        kind = message[0]
        if kind == FLOWS:
            for flow in FLOW.iter_unpack(memoryview(message)[8:]):
                self.flow(*flow)
        elif kind == MADE:
            for cookie, pid, _ in BIRTH.iter_unpack(memoryview(message)[8:]):
                if p := self.process(pid):
                    limit(self.makers)
                    self.makers[cookie] = p
        elif kind == NAMES:
            self.name(message)
        elif kind == SECOND:
            self.second(*struct.unpack_from("=QQ", message, 8))
        return kind == SECOND

    def name(self, message):
        cookie, remote, what, size = SAID.unpack_from(message, 8)
        data = message[8 + SAID.size:][:size]
        if what == DNS:
            name, addresses = dns_answer(data)
        else:
            name, addresses = tls_name(data), [address_of(remote)]   # it may go on over UDP, which hides the name
            limit(self.hellos)
            self.hellos[cookie] = name
        if name:
            limit(self.names)
            self.names.update((a, name) for a in addresses)

    def flow(self, cookie, group, remote, remote_port, port, card, protocol, _, received, sent, received_packets, sent_packets, pid, name, _unused):
        address = address_of(remote)
        app, incoming = self.sockets.get(cookie) or self.ask(cookie, group, protocol, port, address, remote_port, pid, name)
        place = self.hellos.get(cookie) or self.names.get(address) or address
        talk = app.talks.get((place, incoming)) or self.meet(app, place, address, incoming)
        if len(talk.addresses) < 1000:
            talk.addresses[address] = True
        talk.port((protocol, port if incoming else remote_port), received + sent)
        talk.cards.add(card)
        talk.tls = talk.tls or cookie in self.hellos
        self.add(talk, received, sent)
        if self.is_counted(card):
            self.counted[0] += received + 14 * received_packets   # the card also counts the hardware addresses on each packet
            self.counted[1] += sent + 14 * sent_packets

    def add(self, talk, received, sent):
        talk.fresh[0] += received
        talk.fresh[1] += sent
        self.touched.add(talk)

    def meet(self, app, place, address, incoming):
        """A new talk. One that had only an address goes on under its name."""
        talk = app.talks.pop((address, incoming), None)
        if talk:
            talk.name = place
        else:
            talk = Talk(app, place, incoming)
        app.talks[(place, incoming)] = talk
        if len(app.talks) > FEW:
            self.fold(app)
        return talk

    def fold(self, app):
        """Add up the computers that an app did not talk to for longest, so that a scan of a whole network stays readable."""
        old = sorted((t for t in app.talks.values() if t.name), key=lambda t: t.seen)[:FEW // 4]
        for talk in old:
            many = app.talks.get(("", talk.incoming))
            if many is None:
                many = app.talks[("", talk.incoming)] = Talk(app, "", talk.incoming)
            many.swallow(talk)
            del app.talks[(talk.name, talk.incoming)]
            for some in (self.moving, self.touched):
                if talk in some:
                    some.remove(talk)
                    some.add(many)

    def second(self, passed, missed):
        """Turn what came in since the last time into speeds."""
        self.beat += 1
        self.missed = missed
        self.found.clear()
        whole = self.add_rest()
        for talk in self.moving - self.touched:
            talk.now = (0.0, 0.0)
        now = time.time()
        for talk in self.touched:
            for way, n in enumerate(talk.fresh):
                talk.total[way] += n
                talk.minute[way] += n
            talk.now = tuple(n * 1e9 / passed for n in talk.fresh)
            talk.past.append((self.beat, *talk.now))
            talk.fresh, talk.seen = [0, 0], now
        self.moving, self.touched = self.touched, set()
        self.total = [a + b for a, b in zip(self.total, whole)]
        self.now = tuple(n * 1e9 / passed for n in whole)
        self.past.append(self.now)

    def add_rest(self):
        """Count what passed the network cards but belongs to no program here, such as the traffic of a virtual machine.

        Returns what the cards received and sent in this second. The two counts are not taken at
        the same moment, so only a gap that stays for some seconds is real.
        """
        now = self.load.total(psutil.net_io_counters(pernic=True) or {}, "class/net", "bytes_recv", "bytes_sent")
        if self.last is None or any(n < last for n, last in zip(now, self.last)):   # a card was unplugged
            self.start, self.last, self.counted = now, now, [0, 0]
            self.gaps.clear()
        whole = [n - last for n, last in zip(now, self.last)]
        self.last = now
        self.gaps.append(tuple(n - s - c for n, s, c in zip(now, self.start, self.counted)))
        if len(self.gaps) == self.gaps.maxlen:
            rest = [max(0, min(g[way] for g in self.gaps)) for way in (0, 1)]
            if sum(rest) > 20_000:
                app = self.apps.setdefault("rest", App("Not from a program", "Virtual machines, or packets that no program here asked for", "network-wired"))
                self.add(app.talks.setdefault(("", False), Talk(app, "", False)), *rest)
                self.counted = [c + r for c, r in zip(self.counted, rest)]
                self.gaps = deque(([g - r for g, r in zip(gap, rest)] for gap in self.gaps), maxlen=self.gaps.maxlen)
        return whole

    def is_counted(self, card):
        """Whether a card counts for the whole computer. What goes through a VPN passes a second time, inside the VPN's own packets."""
        if card not in self.cards:
            names = dict(socket.if_nameindex())
            self.cards[card] = names.get(card) in self.load.counted("class/net", names.values())
        return self.cards[card]

    @staticmethod
    def card_name(card):
        try:
            return socket.if_indextoname(card)
        except OSError:
            return ""   # it is gone, or belongs to a container

    # The app behind a socket

    def ask(self, cookie, group, protocol, port, address, remote_port, pid, name):
        kind, pair = KINDS.get(protocol), (protocol, port, address, remote_port)
        incoming = kind == "UDP" and port < model.FIRST_OWN_PORT and remote_port > 1023 and port != remote_port
        if kind in ("TCP", "UDP") and (not pid or kind == "TCP" and port < model.FIRST_OWN_PORT):
            # The socket is older than the counter, or was made when another computer called, or waits for that.
            self.look_at_table()
            incoming = incoming or kind == "TCP" and (kind, port) in self.table
            pid = pid or self.table.get((kind, port, address, remote_port)) or self.table.get((kind, port)) or 0
        p, path, name = self.makers.get(cookie) or self.process(pid), self.groups.find(group), name.split(b"\0")[0].decode(errors="replace")
        if not p and not pid and not name and not model.unit(path):
            # The kernel itself. It also says goodbye for programs that have ended or closed their socket.
            return self.pairs.get(pair) or (self.app("kernel", "Linux", "Upkeep of the network, such as answers to pings", "preferences-system"), incoming)
        app = self.app_of(p, path, name)
        if p:
            if len(app.processes) < 1000:
                app.processes[p.pid] = p.started
            if p.exe and len(app.files) < 20:
                app.files[p.exe] = True
        limit(self.sockets)
        limit(self.pairs)
        self.sockets[cookie] = self.pairs[pair] = app, incoming
        return app, incoming

    def process(self, pid):
        if pid not in self.found:
            self.found[pid] = self.programs.find(pid) if pid else None
        return self.found[pid]

    def look_at_table(self):
        if self.beat - self.tabled < 3 and self.table:
            return
        self.tabled, self.table = self.beat, {}
        for s in model.sockets(self.root):
            if s.remote:
                self.table[(s.kind, s.port, str(s.remote), s.remote_port)] = s.pid
            elif s.kind == "UDP" or s.state == "Waiting":
                self.table[(s.kind, s.port)] = s.pid

    def app(self, key, *how):
        app = self.apps.get(key)
        if app is None:
            app = self.apps[key] = App(*how)
        return app

    def app_of(self, p, path, name):
        """The app of a process, or of what is left of one: its control group, and the name that the kernel had for it."""
        unit = p.unit if p else model.unit(path)
        owner = re.search(r"/user-(\d+)\.slice", path)
        uid = p.uid if p else int(owner[1]) if owner else 0
        name, file = (p.name, p.exe.removesuffix(" (deleted)")) if p else (name, "")
        script = model.script_in(p.command) if model.LANGUAGE(file) else ""
        file = script and p.script or file   # what counts is the script, and not its language
        if file and not file.startswith(INSTALLED):   # it can call itself what it likes, so it does not go under an app's name
            return self.app((uid, file), name, f"Runs from {os.path.dirname(file)}")
        if p and p.terminal or unit.startswith("tab(") or not p and self.installed.is_terminal(unit):
            return self.app((uid, "", name), name, "Started in a terminal", "utilities-terminal")
        if script and not p.script:
            return self.app((uid, "", name), name, "A script that was started without its full path")
        if unit.endswith(".service"):
            return self.app((uid, unit), unit.removesuffix(".service"), self.installed.about(unit), "preferences-system")
        if unit:
            title, icon = self.installed.find(unit)
            return self.app((uid, unit), title or name or unit, "", icon)
        return self.app((uid, "", name), name, "" if uid else "Part of the system")

    # What to show

    def history(self, talks=None):
        """Received and sent in each of the last seconds, by the whole computer or by some talks."""
        if talks is None:
            return list(self.past)
        sums = [[0.0, 0.0] for _ in self.past]
        for talk in talks:
            for beat, received, sent in talk.past:
                back = self.beat - beat
                if back < len(sums):
                    sums[-1 - back][0] += received
                    sums[-1 - back][1] += sent
        return [tuple(s) for s in sums]

    COLUMNS = ("Program", "Program file", "Direction", "Other computer", "Address", "Network owner", "Country", "Service", "Received bytes", "Sent bytes")

    def place(self, talk):
        """The other computer in words."""
        return plain(talk.name, 253) or (f"{talk.others:,} other computers" if talk.others else "Not known")

    def row(self, talk, received, sent):
        address, *others = talk.addresses or ("",)
        owner, country = self.owners.find(address) if address else ("", "")
        return (talk.app.title, plain(", ".join(talk.app.files), 500), "Incoming" if talk.incoming else "Outgoing", self.place(talk),
                f"{address} and {len(others)} more" if others else address, owner, country, talk.service(), received, sent)

    def rows(self):
        """Everything, for a spreadsheet. The biggest come first."""
        def moment(t):
            return datetime.datetime.fromtimestamp(t).isoformat(" ", "seconds")
        talks = sorted(self.talks, key=lambda t: sum(t.total), reverse=True)
        return [("First seen", "Last seen", *self.COLUMNS), *((moment(t.began), moment(t.seen), *self.row(t, *t.total)) for t in talks)]


class Record:
    """Keeps who talked to whom in a table on this computer, one line for each talk and minute. It only exists while the user records."""

    FOLDER = Path.home() / ".local/share/valcon-monitor/traffic"

    def __init__(self, traffic):
        self.traffic, self.minute = traffic, self.now()
        self.FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
        for talk in traffic.talks:
            talk.minute = [0, 0]   # what was before does not count
        self.write([])             # an error should come now and not in a minute

    @staticmethod
    def now():
        return datetime.datetime.now().replace(second=0, microsecond=0)

    @property
    def file(self):
        return self.FOLDER / f"{self.minute:%Y-%m-%d}.csv"

    def tick(self):
        if self.now() != self.minute:
            self.flush()

    def flush(self):
        """Write down the minute that has passed. Also the last call when the recording ends."""
        rows = []
        for talk in self.traffic.talks:
            if any(talk.minute):
                rows.append((self.minute.isoformat(" ", "minutes"), *self.traffic.row(talk, *talk.minute)))
                talk.minute = [0, 0]
        self.write(rows)
        self.minute = self.now()

    def write(self, rows):
        with open(os.open(self.file, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600), "a", newline="") as f:
            if not f.tell():
                rows = [("Time", *Traffic.COLUMNS), *rows]
            tables.write(f, rows)
