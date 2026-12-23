#!/usr/bin/env python3
"""Tests of the monitor's traffic page: python3 test_traffic.py [folder for screenshots]. Needs a display and python3-psutil."""
import contextlib
import csv
import datetime
import os
import pathlib
import random
import socket
import ssl
import struct
import sys
import tempfile
import time
import unittest
from unittest import mock

LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))
sys.path.append(str(LIB.parents[4] / "desktops/kde/includes/usr/lib/valcon"))     # what all of Valcon's windows are made of
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QSystemTrayIcon

from valcon_apps import tables, ui, wire
from valcon_monitor import live, model, traffic, window

app = QApplication([])
TCP, UDP, PING = socket.IPPROTO_TCP, socket.IPPROTO_UDP, socket.IPPROTO_ICMP


def raw(address):
    return traffic.MAPPED + socket.inet_aton(address) if "." in address else socket.inet_pton(socket.AF_INET6, address)


def flows(*all_):
    """A message of the counter about some sockets."""
    message = struct.pack("=Q", traffic.FLOWS)
    for f in all_:
        f = {"cookie": 1, "group": 0, "remote": "93.184.216.34", "remote_port": 443, "port": 40000, "card": 1, "protocol": TCP,
             "received": 1000, "sent": 100, "packets": (0, 0), "pid": 0, "name": b""} | f
        message += traffic.FLOW.pack(f["cookie"], f["group"], raw(f["remote"]), f["remote_port"], f["port"], f["card"], f["protocol"], 0,
                                     f["received"], f["sent"], *f["packets"], f["pid"], f["name"], 0)
    return message


def said(what, data, cookie=1, remote="93.184.216.34"):
    return struct.pack("=Q", traffic.NAMES) + traffic.SAID.pack(cookie, raw(remote), what, len(data)) + data


def second(passed=10 ** 9, missed=0):
    return struct.pack("=QQQ", traffic.SECOND, passed, missed)


def dns(name, *answers, flags=0x8180):
    """An answer of a name server. The name of each answer points back to the question."""
    message = struct.pack("!6H", 7, flags, 1, len(answers), 0, 0) + b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0\0\1\0\1"
    for a in answers:
        kind, value = (1, socket.inet_aton(a)) if a.count(".") == 3 else (28, socket.inet_pton(socket.AF_INET6, a)) if ":" in a else (5, b"\1x\xc0\x0c")
        message += b"\xc0\x0c" + struct.pack("!HHIH", kind, 1, 60, len(value)) + value
    return message


def hello(name):
    """What OpenSSL says first when it opens a connection."""
    out = ssl.MemoryBIO()
    s = ssl.create_default_context().wrap_bio(ssl.MemoryBIO(), out, server_hostname=name)
    with contextlib.suppress(ssl.SSLWantReadError):
        s.do_handshake()
    return out.read()


class TestNames(unittest.TestCase):
    def test_answers(self):
        self.assertEqual(wire.dns_answer(dns("www.Example.org", "alias", "93.184.216.34", "2606:2800::1")), ("www.example.org", ["93.184.216.34", "2606:2800::1"]))
        self.assertEqual(wire.dns_answer(dns("example.org")), ("example.org", []))
        self.assertEqual(wire.dns_answer(dns("example.org", "1.2.3.4", flags=0x0100)), ("", []))   # a question
        self.assertEqual(wire.dns_answer(dns("<b>x</b>.org", "1.2.3.4")), ("", []))
        loop = dns("a", "1.2.3.4")[:12] + b"\xc0\x0c" + b"\0\1\0\1"
        self.assertEqual(wire.dns_answer(loop), ("", []))

    def test_greetings(self):
        data = hello("www.example.org")
        self.assertEqual(wire.tls_name(data), "www.example.org")
        self.assertEqual(wire.tls_name(data.replace(b"www.example.org", b"\"><script>x.org")), "")
        self.assertEqual(wire.tls_name(hello("192.0.2.1")), "")   # an address is not sent as a name

    def test_junk(self):
        chance = random.Random(1)
        for good, read in ((dns("www.example.org", "alias", "93.184.216.34"), wire.dns_answer), (hello("www.example.org"), wire.tls_name)):
            for n in range(len(good)):
                read(good[:n])
            for _ in range(3000):
                bad = bytearray(good)
                for _ in range(chance.randint(1, 6)):
                    bad[chance.randrange(len(bad))] = chance.randrange(256)
                read(bytes(bad))
            read(chance.randbytes(2000))


class TestTraffic(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.top = pathlib.Path(self.tmp.name)
        (self.top / "proc/net").mkdir(parents=True)
        (self.top / "cgroup").mkdir()
        files = self.top / "files"
        files.mkdir()
        (files / "firefox-esr.desktop").write_text("[Desktop Entry]\nName=Firefox ESR\nIcon=firefox-esr\nCategories=Network;\n[Desktop Action x]\nName=No\n")
        (files / "org.kde.konsole.desktop").write_text("[Desktop Entry]\nName=Konsole\nCategories=Qt;System;TerminalEmulator;\n")
        (files / "ssh.service").write_text("[Unit]\nDescription=OpenBSD Secure Shell server\n[Service]\nDescription=No\n")
        apps = model.Apps()
        apps.FOLDERS = apps.SERVICES = (files,)
        self.load = mock.Mock(total=lambda *a: tuple(self.passed), counted=lambda kind, names: {"lo"})
        self.passed = [0, 0]
        self.t = traffic.Traffic(model.Programs(self.top / "proc"), apps, self.load, self.top / "proc", traffic.Groups(self.top / "cgroup"))
        self.t.owners.list = None

    USER = "user.slice/user-1000.slice/user@1000.service/app.slice/"
    FIREFOX = USER + "app-firefox\\x2desr@77.service"

    def group(self, path):
        folder = self.top / "cgroup" / path
        folder.mkdir(parents=True, exist_ok=True)
        return folder.stat().st_ino

    def process(self, pid, name, cgroup="", exe="/usr/bin/true", command=(), terminal=0):
        d = self.top / "proc" / str(pid)
        d.mkdir(exist_ok=True)
        rest = ["S", 1, 0, 0, terminal] + [0] * 14 + [100 + pid] + [0] * 10
        (d / "stat").write_text(f"{pid} ({name}) " + " ".join(map(str, rest)))
        (d / "cmdline").write_bytes(b"".join(c.encode() + b"\0" for c in command or (exe,)))
        (d / "cgroup").write_text(f"0::/{cgroup}\n")
        (d / "exe").unlink(missing_ok=True)
        (d / "exe").symlink_to(exe)
        return {"pid": pid, "group": self.group(cgroup), "name": name.encode()}

    def listen(self, *rows):
        """What the kernel lists: (port, remote address, remote port)."""
        text = "  sl  local_address rem_address\n"
        for port, remote, remote_port in rows:
            there = f"{struct.unpack('=I', socket.inet_aton(remote))[0]:08X}:{remote_port:04X}"
            text += f" 0: 00000000:{port:04X} {there} {'01' if remote_port else '0A'} 0:0 0:0 0 0 0 900 1\n"
        (self.top / "proc/net/tcp").write_text(text)

    def told(self, *messages):
        for m in (*messages, second()):
            self.t.take(m)
        return {(t.app.title, t.name, t.incoming): t for t in self.t.talks}

    def test_apps(self):
        firefox = self.process(20, "firefox-esr", self.FIREFOX)
        helper = self.process(21, "Socket Process", self.FIREFOX)
        shell = self.process(30, "curl", self.USER + "app-org.kde.konsole-5.scope/tab(6).scope", terminal=34816)
        server = self.process(40, "sshd", "system.slice/ssh.service")
        found = self.told(flows(firefox | {"cookie": 1}, helper | {"cookie": 2}, shell | {"cookie": 3}, server | {"cookie": 4}))
        self.assertEqual(set(found), {(a, "93.184.216.34", False) for a in ("Firefox ESR", "curl", "ssh")})
        one = found[("Firefox ESR", "93.184.216.34", False)]
        self.assertEqual((one.total, one.now, one.app.icon, set(one.app.processes)), ([2000, 200], (2000.0, 200.0), "firefox-esr", {20, 21}))
        notes = {a.title: a.note for a in self.t.apps.values()}
        self.assertEqual(notes, {"Firefox ESR": "", "curl": "Started in a terminal", "ssh": "OpenBSD Secure Shell server"})

    def test_apps_that_are_gone(self):
        gone = {"pid": 77, "name": b"curl"}
        found = self.told(flows(gone | {"cookie": 1, "group": self.group(self.FIREFOX)},
                                gone | {"cookie": 2, "group": self.group(self.USER + "app-org.kde.konsole-5.scope")}, gone | {"cookie": 3}))
        self.assertEqual({k[0] for k in found}, {"Firefox ESR", "curl"})
        self.assertEqual({a.note for a in self.t.apps.values() if a.title == "curl"}, {"Started in a terminal", "Part of the system"})

    def test_a_program_cannot_borrow_the_name_of_an_app(self):
        (self.top / "firefox-esr").touch()
        found = self.told(flows(self.process(20, "firefox-esr", self.FIREFOX, exe=str(self.top / "firefox-esr"))))
        (title, *_), = found
        self.assertEqual((title, next(iter(self.t.apps.values())).note), ("firefox-esr", f"Runs from {self.top}"))
        for pid, script, title, note in ((21, "/home/me/x.py", "x.py", "Runs from /home/me"), (22, "/usr/../home/me/y.py", "y.py", "Runs from /home/me"),
                                         (23, "z.py", "z.py", "A script that was started without its full path"), (24, "/usr/bin/firefox-esr", "Firefox ESR", "")):
            found = self.told(flows(self.process(pid, "python3", self.FIREFOX, exe="/usr/bin/python3", command=("python3", "-I", script)) | {"cookie": pid}))
            self.assertIn((title, note), [(a.title, a.note) for a in self.t.apps.values()], script)
            self.assertIn(title, {k[0] for k in found})

    def test_names(self):
        p = self.process(20, "x")
        found = self.told(flows(p))
        self.assertEqual(list(found), [("x", "93.184.216.34", False)])
        found = self.told(said(traffic.DNS, dns("example.org", "93.184.216.34"), cookie=9), flows(p))
        self.assertEqual({k: t.total for k, t in found.items()}, {("x", "example.org", False): [2000, 200]})
        self.assertFalse(next(iter(found.values())).tls)
        found = self.told(said(traffic.TLS, hello("other.org"), cookie=2, remote="1.1.1.1"), flows(p | {"cookie": 2, "remote": "1.1.1.1"}))
        self.assertTrue(found[("x", "other.org", False)].tls)
        # The same address over UDP, which hides the name
        found = self.told(flows(p | {"cookie": 3, "remote": "1.1.1.1", "protocol": UDP}))
        self.assertEqual((len(found), found[("x", "other.org", False)].total[0]), (2, 2000))

    def test_not_encrypted(self):
        p = self.process(20, "x")
        found = self.told(said(traffic.TLS, hello("a.org"), cookie=3), flows(
            p | {"cookie": 1, "remote": "1.0.0.1", "remote_port": 80}, p | {"cookie": 2, "remote": "1.0.0.2"}, p | {"cookie": 3, "remote_port": 80}))
        self.assertEqual({k[1]: t.clear() for k, t in found.items()}, {"1.0.0.1": True, "1.0.0.2": False, "a.org": False})
        self.assertEqual(found[("x", "1.0.0.1", False)].service(), "Web")

    def test_who_called(self):
        server = self.process(40, "sshd", "system.slice/ssh.service")
        nobody = {"group": server["group"], "remote_port": 50123, "remote": "192.168.1.9"}
        self.listen((22, "0.0.0.0", 0), (40000, "93.184.216.34", 443))
        found = self.told(flows(nobody | {"cookie": 1, "port": 22},                       # made when the other computer called
                                server | nobody | {"cookie": 2, "port": 22, "remote": "192.168.1.8"},   # the socket that waits
                                server | {"cookie": 3},                                   # its own call
                                {"cookie": 4, "group": server["group"], "remote": "1.1.1.1"}))          # its own call, older than the counter
        self.assertEqual(set(found), {("ssh", "192.168.1.9", True), ("ssh", "192.168.1.8", True), ("ssh", "93.184.216.34", False), ("ssh", "1.1.1.1", False)})
        self.assertEqual({t.service() for t in found.values() if t.incoming}, {"SSH"})

    def test_a_short_program(self):
        """The kernel of today gives no names, so a new socket is told at once, and its program can be gone when the bytes are counted."""
        p = self.process(20, "curl", exe="/usr/bin/curl", terminal=5) | {"cookie": 5, "name": b""}
        self.told(struct.pack("=Q", traffic.MADE) + traffic.BIRTH.pack(5, 20, 0) + traffic.BIRTH.pack(6, 21, 0))
        for file in (self.top / "proc/20").iterdir():
            file.unlink()
        self.t.programs.all.clear()
        found = self.told(flows(p))
        self.assertEqual(set(found), {("curl", "93.184.216.34", False)})
        self.assertEqual(list(self.t.talks[0].app.files), ["/usr/bin/curl"])

    def test_the_kernel(self):
        p = self.process(20, "x")
        end = {"cookie": 99, "sent": 40, "received": 0}
        found = self.told(flows(p), flows(end, end | {"remote": "1.1.1.1"}, {"cookie": 98, "protocol": PING, "port": 0, "remote_port": 0, "remote": "1.2.3.4"}))
        self.assertEqual({k: t.total[1] for k, t in found.items()}, {("x", "93.184.216.34", False): 140, ("Linux", "1.1.1.1", False): 40, ("Linux", "1.2.3.4", False): 100})
        self.assertEqual(found[("Linux", "1.2.3.4", False)].service(), "Ping")

    def test_speed_and_history(self):
        p = self.process(20, "x")
        for n in range(5):
            self.told(flows(p | {"received": n * 1000}) if n % 2 else second(2 * 10 ** 9))
        talk, = self.t.talks
        self.assertEqual((talk.now, talk.total[0]), ((0.0, 0.0), 4000))
        self.assertEqual([r for r, _ in self.t.history([talk])], [0, 0, 1000, 0, 0, 3000, 0, 0])
        self.told(flows(p | {"received": 500}), struct.pack("=QQQ", traffic.SECOND, 5 * 10 ** 8, 3))
        self.assertEqual((talk.past[-1][1], self.t.missed), (1000.0, 0))
        for _ in range(200):
            self.told()
        self.assertEqual((len(self.t.history()), len(self.t.history([talk])), sum(r for r, _ in self.t.history([talk]))), (121, 121, 0))

    def test_whole_computer(self):
        """The cards' own numbers count, so that a VPN does not count twice, and what no program sent is shown."""
        p = self.process(20, "x")
        self.told()
        for _ in range(8):
            self.passed[0] += 1_000_140
            self.told(flows(p | {"received": 1_000_000, "packets": (10, 0)}, p | {"received": 900_000, "card": 999}))
        self.assertEqual((self.t.total, self.t.now), ([8_001_120, 0], (1_000_140, 0)))
        self.assertEqual({t.app.title for t in self.t.talks}, {"x"})
        for _ in range(8):
            self.passed[0] += 3_000_140
            self.told(flows(p | {"received": 1_000_000, "packets": (10, 0)}))
        found = {t.app.title: t.total[0] for t in self.t.talks}
        self.assertEqual(found["Not from a program"], 8_000_000)   # it takes four seconds to be sure
        self.assertEqual(self.t.now[0], 3_000_140)
        self.passed[0] = 5   # the card was unplugged
        self.told()
        self.assertEqual(self.t.now, (0, 0))

    def test_a_scan_stays_readable(self):
        p = self.process(20, "scanner")
        self.told(flows(p | {"cookie": 5, "remote": "9.9.9.9"}))
        many = [p | {"cookie": n + 10, "remote": f"10.0.{n >> 8}.{n & 255}", "remote_port": 1 + n % 1500, "received": 10, "sent": 1} for n in range(5000)]
        start = time.process_time()
        found = self.told(*(flows(*many[i:i + 500]) for i in range(0, 5000, 500)))
        print(f"\n5,000 new connections in one second take {(time.process_time() - start) * 1000:.0f} ms to sort")
        rest = found[("scanner", "", False)]
        self.assertLessEqual(len(found), traffic.FEW + 1)
        self.assertEqual(rest.others + len(found) - 1, 5001)
        self.assertEqual([sum(t.total[way] for t in found.values()) for way in (0, 1)], [51_000, 5100])
        self.assertEqual(sum(t.now[0] for t in found.values()), 50_000)
        self.assertEqual(self.t.history(self.t.talks), [(1000, 100), (50_000, 5000)])
        self.assertEqual((rest.service(), self.t.place(rest)), ("1000+ ports", f"{rest.others:,} other computers"))

    def test_owners(self):
        (self.top / "route").write_text("Iface Destination Gateway Flags\nwlan0 00000000 0101A8C0 3\nwlan0 0001A8C0 00000000 1\n")
        with mock.patch.dict(sys.modules, location=None):
            o = traffic.Owners(routes=self.top / "route")
        self.assertEqual([o.find(a)[0] for a in ("192.168.1.1", "192.168.1.2", "fe80::1", "224.0.0.251", "255.255.255.255", "8.8.8.8")],
                         ["Your router", "Private network", "Private network", "Every device on this network", "Every device on this network", ""])
        (self.top / "route").unlink()
        o.refresh()
        self.assertEqual(o.find("192.168.1.1")[0], "Private network")

    def test_table_and_record(self):
        p = self.process(20, "=x")
        folder = self.top / "kept"
        self.told(flows(p))
        with mock.patch.object(traffic.Record, "FOLDER", folder), mock.patch.object(traffic.Record, "now") as now:
            now.return_value = datetime.datetime(2026, 12, 22, 23, 58)
            record = traffic.Record(self.t)
            self.told(flows(p | {"received": 7}), flows(p | {"received": 5}))
            record.tick()
            now.return_value = datetime.datetime(2026, 12, 22, 23, 59)
            record.tick()
            self.told(flows(p | {"received": 3}))
            now.return_value = datetime.datetime(2026, 12, 23, 0, 0)
            record.tick()
            record.flush()
        kept = {f.name: list(csv.reader(f.read_text().splitlines())) for f in folder.iterdir()}
        self.assertEqual({k: [(r[0], r[1], r[-2]) for r in rows[1:]] for k, rows in kept.items()},
                         {"2026-12-22.csv": [("2026-12-22 23:58", "'=x", "12"), ("2026-12-22 23:59", "'=x", "3")], "2026-12-23.csv": []})
        self.assertEqual([oct(f.stat().st_mode & 0o777) for f in (folder, folder / "2026-12-22.csv")], ["0o700", "0o600"])
        rows = self.t.rows()
        self.assertEqual((rows[0][2], rows[1][2], rows[1][-2:]), ("Program", "=x", (1015, 400)))
        with open(self.top / "t.csv", "w", newline="") as f:
            tables.write(f, rows)
        self.assertEqual(list(csv.reader((self.top / "t.csv").read_text().splitlines()))[1][2], "'=x")

    def test_record_does_not_follow_links(self):
        (self.top / "kept").mkdir()
        (self.top / "kept" / f"{datetime.date.today()}.csv").symlink_to(self.top / "elsewhere")
        with mock.patch.object(traffic.Record, "FOLDER", self.top / "kept"), self.assertRaises(OSError):
            traffic.Record(self.t)
        self.assertFalse((self.top / "elsewhere").exists())


class TestCounter(unittest.TestCase):
    """The connection to the counter, with another program in its place."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = f"{self.tmp.name}/socket"

    def test_messages(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as s:
            s.bind(self.path)
            s.listen()
            c = traffic.Counter(self.path)
            self.addCleanup(c.close)
            there, _ = s.accept()
            self.assertEqual(list(c.read()), [])
            big = flows(*[{"cookie": n} for n in range(512)])
            there.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1 << 20)
            for m in (big, second()):
                there.send(m)
            self.assertEqual(list(c.read()), [big, second()])
            there.close()
            with self.assertRaisesRegex(traffic.NoCounter, "sudo journalctl"):
                list(c.read())

    def test_no_counter(self):
        with self.assertRaisesRegex(traffic.NoCounter, "not installed"):
            traffic.Counter(self.path)
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as s:
            s.bind(self.path)
        with self.assertRaisesRegex(traffic.NoCounter, "does not answer"):
            traffic.Counter(self.path)
        if os.getuid():
            os.chmod(self.path, 0)
            with self.assertRaisesRegex(traffic.NoCounter, "netdev"):
                traffic.Counter(self.path)


NMCLI = r"""GENERAL.DEVICE:wlp3s0
GENERAL.TYPE:wifi
GENERAL.STATE:100 (connected)
GENERAL.CONNECTION:Home
AP[1].IN-USE:
AP[1].SSID:Neighbor
AP[1].SIGNAL:90
AP[1].SECURITY:WPA2
AP[2].IN-USE:*
AP[2].SSID:Caf\: Nord
AP[2].SIGNAL:72
AP[2].SECURITY:%s
IP4.ADDRESS[1]:192.168.1.20/24
IP4.GATEWAY:192.168.1.1

GENERAL.DEVICE:lo
GENERAL.TYPE:loopback
GENERAL.STATE:100 (connected (externally))

GENERAL.DEVICE:wg0
GENERAL.TYPE:wireguard
GENERAL.STATE:%s
GENERAL.CONNECTION:office
"""


class TestPage(unittest.TestCase):
    """The page, with a made-up counter."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = f"{self.tmp.name}/socket"
        self.door = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.addCleanup(self.door.close)
        self.door.bind(path)
        self.door.listen()
        self.answers = NMCLI % ("WPA2", "30 (disconnected)")
        for patch in (mock.patch.object(live, "Counter", lambda: traffic.Counter(path)), mock.patch.object(sys, "argv", ["x", "--traffic"]),
                      mock.patch.object(live.Page, "ask_network", lambda page: page.show_network(live.networks(self.answers))),
                      mock.patch.object(traffic.Record, "FOLDER", pathlib.Path(self.tmp.name, "kept"))):
            patch.start()
            self.addCleanup(patch.stop)
        self.w = window.Window()
        self.w.show()
        self.addCleanup(self.w.close)
        self.page = self.w.traffic
        self.wait(30, self.w.windowHandle().isExposed)
        self.there, _ = self.door.accept()
        self.addCleanup(self.there.close)
        self.t = self.page.traffic
        self.passed = [0, 0]
        self.t.owners.list, self.t.load = None, mock.Mock(total=lambda *a: tuple(self.passed), counted=lambda kind, names: {"lo"})
        self.t.programs.find = lambda pid: self.programs.get(pid)
        self.programs = {}
        for pid, name, unit, exe in ((20, "firefox-esr", "firefox-esr", "/usr/lib/firefox-esr/firefox-esr"), (21, "curl", "", "/usr/bin/curl"),
                                     (22, "systemd-timesyncd", "systemd-timesyncd.service", "/usr/lib/systemd/systemd-timesyncd"),
                                     (23, "thunderbird", "thunderbird", "/usr/bin/thunderbird"), (24, "helper", "", "/tmp/.x/helper")):
            p = self.programs[pid] = model.Process()
            p.pid, p.started, p.name, p.unit, p.exe, p.uid, p.terminal = pid, 1, name, unit, exe, 1000, pid == 21
        self.w.apps.find = lambda unit: {"firefox-esr": ("Firefox ESR", "firefox-esr"), "thunderbird": ("Thunderbird", "thunderbird")}.get(unit, ("", ""))

    def wait(self, seconds, until=lambda: False):
        end = time.time() + seconds
        while time.time() < end and not until():
            app.processEvents()
            time.sleep(.005)

    def second(self, *messages):
        beat = self.t.beat
        for m in (*messages, second()):
            self.there.send(m)
        self.wait(30, lambda: self.t.beat > beat)

    def shot(self, name):
        self.wait(.45)
        if SHOTS:
            SHOTS.mkdir(exist_ok=True)
            self.w.grab().save(str(SHOTS / f"{name}.png"))

    def busy(self, n=0):
        """A second on a computer where a lot happens."""
        def at(name, address, cookie):
            return [said(traffic.DNS, dns(name, address), cookie=99), said(traffic.TLS, hello(name), cookie=cookie, remote=address)] if n == 0 else []
        wave = 1 + .5 * ((n * 7) % 5)
        self.passed = [self.passed[0] + int(2_442_000 * wave) + 231_476, self.passed[1] + int(310_000 * wave) + 50_676]
        return (*at("addons.mozilla.org", "151.101.1.91", 1), *at("video.example.net", "185.60.216.35", 2), *at("imap.example.com", "142.250.1.108", 3),
                *at("api.github.com", "140.82.121.5", 4), *at("fonts.gstatic.com", "142.250.74.3", 6),
                flows({"pid": 20, "cookie": 1, "remote": "151.101.1.91", "received": int(42_000 * wave), "sent": 3000},
                      {"pid": 20, "cookie": 2, "remote": "185.60.216.35", "received": int(2_400_000 * wave), "sent": 41_000},
                      {"pid": 20, "cookie": 6, "remote": "142.250.74.3", "received": 9_000, "sent": 900},
                      {"pid": 23, "cookie": 3, "remote": "142.250.1.108", "remote_port": 993, "received": 1800, "sent": 700},
                      {"pid": 21, "cookie": 4, "remote": "140.82.121.5", "received": 220_000, "sent": 5_000},
                      {"pid": 24, "cookie": 5, "remote": "45.33.32.156", "remote_port": 80, "received": 600, "sent": int(310_000 * wave)},
                      {"pid": 22, "cookie": 7, "remote": "192.168.1.1", "remote_port": 123, "protocol": UDP, "received": 76, "sent": 76}))

    def cell(self, talk, column):
        return self.page.rows[talk].text(column)

    def test_a_busy_computer(self):
        for n in range(45):
            for m in (*self.busy(n), second()):
                self.t.take(m)
        self.second(*self.busy(1))
        self.assertEqual({a.title for a in self.t.apps.values()}, {"Firefox ESR", "Thunderbird", "curl", "systemd-timesyncd", "helper"})
        video = next(t for t in self.t.talks if t.name == "video.example.net")
        self.assertEqual([self.cell(video, c) for c in (0, 1, 3, 4, 5)], ["Firefox ESR", "video.example.net", "Web (HTTPS)", "4.8 MB/s", "41.0 kB/s"])
        self.assertEqual(self.page.net_name.text(), "Wi-Fi “Caf: Nord”")
        self.assertEqual(self.page.net_note.text(), "Signal 72 %  ·  192.168.1.20")
        self.shot("traffic-all")
        self.page.stream.chosen.emit(video.app, None)
        self.assertEqual((self.page.title.text(), self.page.facts["Program file"][1].text()), ("Firefox ESR", "/usr/lib/firefox-esr/firefox-esr"))
        self.shot("traffic-program")
        helper = next(t for t in self.t.talks if t.app.title == "helper")
        self.page.table.setCurrentItem(self.page.rows[helper])
        self.assertEqual(self.page.title.text(), "45.33.32.156")
        self.assertIn("others on the way", self.page.facts["Encryption"][1].text())
        self.assertEqual(self.page.facts["Program"][1].text(), "helper")
        self.shot("traffic-computer")
        self.w.escape()
        self.assertEqual((self.page.title.text(), self.page.pick), ("This computer", (None, None, None)))
        self.w.search.setText("github")
        self.assertEqual([r.text(1) for r in self.page.rows.values() if not r.isHidden()], ["api.github.com"])
        self.w.search.clear()
        self.assertFalse(any(r.isHidden() for r in self.page.rows.values()))

    def test_the_picture(self):
        s = self.page.stream
        self.second(*self.busy())
        self.second(*self.busy(1))
        self.wait(.5)
        names = [{n.title for n in side.values()} for side in s.nodes]
        self.assertIn("Firefox ESR", names[0])
        self.assertIn("video.example.net", names[1])
        self.assertTrue(s.clock.isActive())
        a, b = s.sides()
        for side, x in ((0, a / 2), (1, b + 40)):
            for key, node in s.nodes[side].items():
                self.assertEqual(s.under(QPointF(x, node.y))[side], key)
        strand = next(v for k, v in s.strands.items() if v.right == "video.example.net" and v.way == 0)
        self.assertEqual(s.under(QPointF(a + 1, strand.ends[0])), (strand.left, strand.right))
        at, left = QPointF(b + 40, s.nodes[1]["video.example.net"].y), Qt.MouseButton.LeftButton
        for kind, held in ((QEvent.Type.MouseButtonPress, left), (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
            app.sendEvent(s, QMouseEvent(kind, at, s.mapToGlobal(at), left, held, Qt.KeyboardModifier.NoModifier))
        self.assertEqual(self.page.title.text(), "video.example.net")
        with mock.patch.object(self.w.load, "read", return_value=(95, *self.w.load.read()[1:])):   # a busy processor has no time for moving pictures
            self.w.take_load()
        self.second(*self.busy(2))
        self.assertFalse(s.clock.isActive())
        self.w.busy = False
        for _ in range(25):
            self.second()
        self.assertEqual((s.strands, s.clock.isActive()), ({}, False))
        self.shot("traffic-quiet")

    def test_many_programs_and_computers(self):
        for i in range(40):
            p = self.programs[100 + i] = model.Process()
            p.pid, p.started, p.name, p.unit, p.exe, p.uid, p.terminal = 100 + i, 1, f"program-{i}", "", "/usr/bin/x", 1000, True
        self.second(flows(*({"pid": 100 + i % 40, "cookie": i + 1, "remote": f"10.1.{i >> 8}.{i & 255}", "received": i * 100, "sent": 50} for i in range(400))))
        s = self.page.stream
        room = s.height() // 40
        self.assertEqual((len(s.nodes[0]), len(s.nodes[1])), (room, room))
        self.assertEqual({side["more"].title for side in s.nodes}, {f"{40 - room + 1} more", f"{400 - room + 1} more"})
        self.assertEqual(self.page.table.topLevelItemCount(), 400)
        start = time.process_time()
        for _ in range(10):
            self.page.refresh()
        cost = (time.process_time() - start) / 10
        s.scene = None
        start = time.process_time()
        for _ in range(20):
            s.grab()
        print(f"\nWith 400 connections, an update of the page takes {cost * 1000:.0f} ms, and one picture {(time.process_time() - start) / 20 * 1000:.1f} ms")
        self.shot("traffic-many")

    def test_a_scan_is_added_up(self):
        for part in range(3):
            self.second(flows(*({"pid": 21, "cookie": i + 1, "remote": f"10.{part}.{i >> 8}.{i & 255}", "received": 60, "sent": 60} for i in range(300))))
        self.assertEqual(self.page.table.topLevelItemCount(), len(self.t.talks))
        self.assertLessEqual(len(self.t.talks), 201)

    def test_network(self):
        self.answers = NMCLI % ("", "30 (disconnected)")
        self.page.ask_network()
        self.assertIn("Open Wi-Fi", self.page.net_note.text())
        self.answers = NMCLI % ("", "100 (connected)")
        self.page.ask_network()
        self.assertIn("VPN “office”", self.page.net_note.text())
        self.assertNotIn("Open Wi-Fi", self.page.net_note.text())
        self.answers = ""
        self.page.ask_network()
        self.assertEqual(self.page.net_name.text(), "No network")

    def test_summary_and_table(self):
        self.second(*self.busy())
        self.page.copy_summary()
        text = QApplication.clipboard().text()
        self.assertIn("Firefox ESR: 2.5 MB received, 44.9 kB sent\n  video.example.net (185.60.216.35, Web (HTTPS)): 2.4 MB received, 41.0 kB sent", text)
        self.assertIn("45.33.32.156 (45.33.32.156, Web, usually not encrypted)", text)
        path = f"{self.tmp.name}/t.csv"
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(path, "")):
            self.page.save_table()
        rows = list(csv.DictReader(pathlib.Path(path).read_text().splitlines()))
        self.assertEqual((rows[0]["Other computer"], rows[0]["Received bytes"], os.stat(path).st_mode & 0o777), ("video.example.net", "2400000", 0o600))

    def test_record(self):
        self.assertFalse(traffic.Record.FOLDER.exists())
        with mock.patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True):
            self.page.record_button.click()
        self.assertEqual(self.page.record_button.text(), "Recording")
        self.second(*self.busy())
        self.w.close()
        self.assertFalse(self.w.isVisible())
        self.second(*self.busy(1))   # it goes on without the window
        self.w.come("traffic")
        self.assertTrue(self.w.isVisible())
        self.page.record_button.click()
        self.assertIsNone(self.w.tray)
        rows = list(csv.DictReader(next(traffic.Record.FOLDER.iterdir()).read_text().splitlines()))
        self.assertEqual(sum(int(r["Received bytes"]) for r in rows if r["Other computer"] == "api.github.com"), 440_000)

    def test_a_recording_that_fails(self):
        traffic.Record.FOLDER.write_text("in the way")
        with mock.patch.object(ui, "tell") as told:
            self.page.record_button.click()
        self.assertIn("stopped", told.call_args[0][1])
        self.assertEqual((self.page.record, self.page.record_button.isChecked()), (None, False))

    def test_the_counter_ends(self):
        self.there.close()
        self.wait(30, lambda: self.page.stack.currentIndex() == 1)
        self.assertIn("sudo journalctl", self.page.trouble.text())
        self.shot("traffic-trouble")
        self.page.start()
        self.there, _ = self.door.accept()
        self.assertEqual(self.page.stack.currentIndex(), 0)
        self.page.traffic.programs.find = self.programs.get
        self.t = self.page.traffic
        self.second(*self.busy())
        self.assertGreater(len(self.page.rows), 5)

    def test_other_pages_do_not_count(self):
        """The counter starts with the page and not with the window."""
        with mock.patch.object(sys, "argv", ["x"]):
            w = window.Window()
        w.show()
        self.addCleanup(w.close)
        self.wait(.1)
        self.assertIsNone(w.traffic.counter)


if __name__ == "__main__":
    unittest.main()
