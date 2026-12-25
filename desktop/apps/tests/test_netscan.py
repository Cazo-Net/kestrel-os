#!/usr/bin/env python3
"""Tests of the network scanner on a made-up network: python3 test_netscan.py [folder for screenshots].

Needs a display, bubblewrap, iproute2 and a system where users can make namespaces.
"""
import asyncio
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import network_lab
network_lab.enter()

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
HERE = pathlib.Path(__file__).resolve()
LIB = HERE.parents[1] / "includes/usr/lib/valcon-apps"
AI = HERE.parents[2] / "ai/includes/usr/lib/valcon-ai" if len(HERE.parents) > 2 else LIB
sys.path[:0] = [str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"), str(AI if AI.is_dir() else "/usr/lib/valcon-ai")]
sys.path.append(str(LIB.parents[4] / "desktops/kde/includes/usr/lib/valcon"))     # what all of Valcon's windows are made of
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from PySide6.QtWidgets import QApplication, QLabel

from valcon_ai.scope import Scope, ScopeError
from valcon_apps import tables, ui
from valcon_netscan import engine, ports, space, window

app = QApplication([])
WEB = r"HTTP/1.0 200 OK\r\nServer: NAS\r\n\r\n<html><title>Attic storage</title>"


def scope(*targets, exclude=()):
    return Scope("Home", "My own network", targets, exclude)


class TestScope(unittest.TestCase):
    def test_addresses(self):
        self.assertEqual(space.addresses(scope("10.0.0.0/30")), ["10.0.0.1", "10.0.0.2"])
        self.assertEqual(space.addresses(scope("10.0.0.7", "10.0.0.8/31")), ["10.0.0.7", "10.0.0.8", "10.0.0.9"])
        self.assertEqual(space.addresses(scope("10.0.0.0/29", exclude=["10.0.0.4/30"])), ["10.0.0.1", "10.0.0.2", "10.0.0.3"])
        self.assertEqual(space.addresses(scope("fd00::5", "example.com", "*.example.com")), ["fd00::5"])
        for bad in (scope("example.com"), scope("10.0.0.0/8"), scope("fd00::/64"), scope("10.0.0.1", exclude=["10.0.0.0/24"])):
            with self.assertRaises(ScopeError):
                space.addresses(bad)

    def test_here(self):
        with tempfile.TemporaryDirectory() as d:
            route, arp = pathlib.Path(d) / "route", pathlib.Path(d) / "arp"
            route.write_text("Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
                             "wlan0 00000000 0101A8C0 0003 0 0 600 00000000 0 0 0\nwlan0 0001A8C0 00000000 0001 0 0 600 00FFFFFF 0 0 0\n"
                             "wg0 0000000A 00000000 0001 0 0 0 000000FF 0 0 0\n")
            arp.write_text("IP address HW type Flags HW address Mask Device\n192.168.1.1 0x1 0x2 aa:bb:cc:00:11:22 * wlan0\n")
            self.assertEqual(space.here(route, arp), {"network": "192.168.1.0/24", "card": "wlan0", "gateway": "192.168.1.1", "mac": "aa:bb:cc:00:11:22"})
            route.write_text("Iface\n")
            self.assertIsNone(space.here(route, arp))


class TestAnswers(unittest.TestCase):
    """What a hostile device could send."""

    def setUp(self):
        folder = pathlib.Path(home.name) / "engagements" / f"n{time.time_ns()}"
        space.Engagement.create(folder, "Home", "Mine", ["10.0.0.0/24"], ["10.0.0.9"])
        self.net = space.Network(folder)
        self.addCleanup(lambda: self.net.close())
        self.net.begin("Quick")

    def feed(self, **m):
        return self.net.feed(json.dumps(m))

    def test_only_what_fits(self):
        good = {"kind": "device", "address": "10.0.0.5", "mac": "00:11:32:00:00:01", "maker": "Synology"}
        for bad in ({"address": "10.0.0.9"}, {"address": "8.8.8.8"}, {"address": "x"}, {"address": 5.5}, {"maker": None, "mac": 3}):
            self.assertIsNone(self.feed(**good | bad))
        for text in ("", "[]", "null", "{}", '{"kind": 1}', "\x00", '{"kind":"port","address":"10.0.0.5","port":80,"text":""}'):
            self.assertIsNone(self.net.feed(text))
        self.assertEqual(self.net.devices, {})
        self.assertTrue(self.feed(**good))
        self.feed(kind="name", address="10.0.0.5", name="a\x1b[31m\u202eb\n" + "x" * 500)
        self.feed(kind="port", address="10.0.0.5", port=80, text="<b>\x07hi</b>")
        for port in (0, 70000, "x", None):
            self.assertIsNone(self.feed(kind="port", address="10.0.0.5", port=port, text=""))
        d = self.net.devices["00:11:32:00:00:01"]
        self.assertEqual((d["name"][:4], len(d["name"]), d["ports"]["80"]["text"]), ("ab x", 80, "<b>hi</b>"))

    def test_table_has_no_formulas(self):
        self.feed(kind="device", address="10.0.0.5", mac="", maker="=cmd|' /C calc'!A0")
        file = pathlib.Path(home.name, "table.csv")
        with open(file, "w", newline="") as f:
            tables.write(f, self.net.table())
        self.assertIn(",'=cmd|", file.read_text())

    def test_same_card_at_two_addresses(self):
        for a in ("10.0.0.5", "10.0.0.6"):
            self.feed(kind="device", address=a, mac="00:11:32:00:00:01", maker="")
        self.assertEqual({d["address"] for d in self.net.devices.values()}, {"10.0.0.5", "10.0.0.6"})

    def test_describe(self):
        self.assertEqual(engine.describe("SSH-2.0-OpenSSH_9.2\r\nx"), "SSH-2.0-OpenSSH_9.2")
        self.assertEqual(engine.describe("HTTP/1.1 200 OK\r\nServer: nginx\r\n\r\n<TITLE lang=x>\n Hi </TITLE>", "TLSv1.3"), "Hi  ·  nginx  ·  TLSv1.3")
        self.assertEqual(engine.describe("HTTP/1.1 401 No\r\n\r\n"), "HTTP/1.1 401 No")
        self.assertEqual(engine.describe("\r\n\r\n"), "")
        self.assertEqual(engine.describe(""), "")

    def test_names_that_loop(self):
        for data in (b"\xc0\x00", b"\x05ab", b"\xc0"):
            with self.assertRaises((ValueError, IndexError)):
                for _ in range(3):
                    engine.read_name(data, 0)
                raise ValueError

    def test_damaged_results(self):
        self.net.save()
        self.net.close()
        self.net.file.write_text("{")
        self.net = space.Network(self.net.folder)
        self.assertEqual(self.net.devices, {})
        self.assertTrue((self.net.folder / "network-damaged.json").exists())

    def test_ended_permission(self):
        import datetime
        text = (self.net.folder / "scope.toml").read_text()
        (self.net.folder / "scope.toml").write_text(text + f"end = {datetime.date.today() - datetime.timedelta(1)}\n")
        with self.assertRaises(ScopeError):
            self.net.job([80])

    def test_notes_never_go_to_printers(self):
        self.assertFalse({515, 9100, *range(9100, 9108)} & (ports.WEB | ports.TLS))


    def test_records_of_another_shape(self):
        self.net.close()
        self.net.file.write_text('{"devices": {}, "places": [], "scans": [{}]}')
        self.net = space.Network(self.net.folder)
        self.assertEqual((self.net.scans, self.net.number), ([], 0))

    def test_lines_that_break_the_reader(self):
        self.feed(kind="device", address="10.0.0.5", mac="", maker="")
        for text in ('{"kind": "port", "address": "10.0.0.5", "port": Infinity, "text": ""}', "[" * 100_000):
            self.assertIsNone(self.net.feed(text))


class TestCards(unittest.TestCase):
    """This computer's own network cards, in a namespace without a way out."""

    def setUp(self):
        network_lab.ip("link", "set", "lo", "up")
        network_lab.ip("link", "add", "lan0", "address", "02:00:00:00:00:07", "type", "bridge")
        network_lab.ip("addr", "add", "10.7.0.1/24", "dev", "lan0")
        network_lab.ip("link", "set", "lan0", "up")
        network_lab.ip("link", "add", "vpn0", "type", "bridge")
        network_lab.ip("link", "set", "vpn0", "arp", "off", "up")       # as WireGuard and OpenVPN are
        network_lab.ip("addr", "add", "10.8.0.1/24", "dev", "vpn0")
        network_lab.ip("route", "add", "default", "dev", "vpn0")

    def tearDown(self):
        for name in ("lan0", "vpn0"):
            network_lab.ip("link", "del", name)

    def test_this_computer_is_known_on_each_network(self):
        """With a VPN, the way out has another address than the local network, and this computer would look like a stranger there."""
        nets = space.networks(scope("10.7.0.0/24", "10.8.0.0/24"))
        self.assertEqual(space.own_addresses(nets), {"10.7.0.1", "10.8.0.1"})

    def test_a_vpn_has_no_hardware_addresses(self):
        self.assertEqual([str(n) for n in engine.local_networks()], ["10.7.0.0/24"])
        tried = []

        async def connect(address, port, wait=0):
            tried.append(port)
            return "closed" if port == engine.FIND[-1] else "silent", None
        with mock.patch.object(engine, "connect", connect), mock.patch.object(engine, "say"):
            self.assertEqual(asyncio.run(engine.find(["10.8.0.5"])), ["10.8.0.5"])


class TestWindow(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(space.HOME, ignore_errors=True)
        folder = space.HOME / "home"
        space.Engagement.create(folder, "Home", "Mine", ["10.0.0.0/24"], [])
        self.w = window.Window()
        self.addCleanup(self.w.close)
        self.w.show()
        self.w.open(folder)

    def texts(self):
        app.processEvents()
        return [x.text() for x in self.w.findChildren(QLabel) if x.isVisible()]

    def seen(self, result):
        """Two scans. The second found nobody."""
        net = self.w.net
        net.begin("Quick")
        net.feed('{"kind": "device", "address": "10.0.0.5", "mac": "", "maker": ""}')
        net.finish("done")
        net.begin("Quick")
        net.finish(result)
        self.w.fill()
        self.w.list.setCurrentRow(0)
        return self.w.list.item(0).data(ui.Rows.NOTE)

    def test_one_unreadable_scope_does_not_hide_the_others(self):
        (space.HOME / "other").mkdir()
        (space.HOME / "other/scope.toml").write_bytes('client = "Bäcker"'.encode("latin-1"))
        self.assertEqual([s.client for _, s in space.saved()], ["Home"])

    def test_a_scan_that_finds_nothing_says_so(self):
        self.w.net.begin("Quick")
        self.w.net.finish("done")
        self.w.fill()
        self.assertTrue(any("No device answered" in t for t in self.texts()), self.texts())

    def test_a_stopped_scan_does_not_say_that_devices_were_silent(self):
        self.assertIn("Not reached yet", self.seen("stopped"))     # and not that it was never seen
        self.assertFalse(any("did not answer" in t for t in self.texts()))

    def test_a_finished_scan_does(self):
        self.assertIn("Did not answer", self.seen("done"))
        self.assertTrue(any("did not answer" in t for t in self.texts()))

    def test_a_name_that_is_typed_when_the_window_closes(self):
        self.seen("done")
        file = self.w.net.file
        self.w.label_field.setFocus()
        self.w.label_field.setText("Kitchen printer")
        self.w.close()
        self.assertEqual(json.loads(file.read_text())["devices"]["10.0.0.5"]["label"], "Kitchen printer")


class TestScan(unittest.TestCase):
    """The window and the engine, in its sandbox, on the made-up network."""

    def wait(self, seconds=.3):
        end = time.time() + seconds
        while time.time() < end or self.w.engine:
            app.processEvents()
            time.sleep(.01)
            self.assertLess(time.time(), end + 240)

    def shot(self, name):
        self.wait()
        if SHOTS:
            SHOTS.mkdir(exist_ok=True)
            self.w.grab().save(str(SHOTS / f"{name}.png"))

    def device(self, last):
        return next(d for d in self.w.net.devices.values() if d["address"] == f"10.9.0.{last}")

    def test_scan(self):
        shutil.rmtree(pathlib.Path(home.name) / "engagements", ignore_errors=True)
        said, answers = [], [False]
        with network_lab.Lab() as lab, mock.patch.object(ui, "tell", lambda *a, **k: said.append(a[1:])), \
                mock.patch.object(ui, "ask", lambda *a, **k: said.append(a[1]) or answers.pop()):
            lab.add(2, "50:c7:bf:00:00:02", "53=", "80=" + r"HTTP/1.0 401 Unauthorized\r\nServer: Router\r\n\r\n")
            lab.add(10, "00:11:32:00:00:10", "22=" + r"SSH-2.0-OpenSSH_9.2p1\r\n", "445=", "5000=" + WEB, "mdns=attic.local")
            lab.add(20, "00:80:77:00:00:20", "631=", "9100=", "mdns=printer.local")
            lab.add(30, "da:a1:19:00:00:30", silent=True)
            lab.add(66, "00:11:32:00:00:66", "80=")
            network_lab.ip("route", "add", "default", "via", "10.9.0.2")
            subprocess.run(["ping", "-c1", "-W1", "10.9.0.2"], stdout=subprocess.DEVNULL)

            self.w = w = window.Window()
            w.show()
            self.assertEqual(w.addresses.text(), lab.network)
            self.shot("netscan-approve")
            for change, words in ((lambda: None, "Confirm"), (lambda: w.sure.setChecked(True), "name"),
                                  (lambda: w.name.setText("Home"), "allowed"),
                                  (lambda: (w.owner.setText("My own network"), w.addresses.setText("example.com")), "not a network"),
                                  (lambda: w.addresses.setText("10.0.0.0/8"), "more than")):
                change()
                w.approve()
                self.assertIn(words, w.problem.text())
                self.assertEqual(w.pages.currentIndex(), 0)
                self.assertFalse(any(space.HOME.glob("*")))     # nothing is left that would block the name
            w.addresses.setText(lab.network)
            w.approve()
            self.assertEqual(w.pages.currentIndex(), 1)
            scope_file = w.net.folder / "scope.toml"
            scope_file.write_text(scope_file.read_text().replace("exclude = []", 'exclude = ["10.9.0.66"]'))

            w.start_or_stop()
            started = time.time()
            self.wait()
            print(f"\nA quick scan of {lab.network} took {time.time() - started:.1f} s")
            self.assertEqual(said, [])
            self.assertEqual([d["address"] for _, d in w.net.listed()], ["10.9.0.1", "10.9.0.2", "10.9.0.10", "10.9.0.20", "10.9.0.30"])
            self.assertNotIn("10.9.0.66 ", subprocess.run(["ip", "neigh"], capture_output=True, text=True).stdout, "excluded, so not even asked for")
            nas = self.device(10)
            self.assertEqual((nas["name"], list(w.net.ports(nas))), ("attic", [22, 445, 5000]))
            self.assertIn("Synology", nas["maker"])
            self.assertEqual(nas["ports"]["22"]["text"], "SSH-2.0-OpenSSH_9.2p1")
            self.assertIn("Attic storage", nas["ports"]["5000"]["text"])
            self.assertIn("Private address", self.device(30)["maker"])
            self.assertEqual(w.net.ports(self.device(30)), {})
            self.assertFalse(any(w.net.is_new(d) for d in w.net.devices.values()))

            # A second scan: one device left, one came, one opened a port
            lab.remove(20)
            lab.remove(10, forget=True)
            lab.add(10, "00:11:32:00:00:10", "22=" + r"SSH-2.0-OpenSSH_9.2p1\r\n", "23=login:", "445=", "5000=" + WEB, "mdns=attic.local")
            lab.add(40, "dc:a6:32:00:00:40", "554=", "mdns=<b>cam</b>.local")
            subprocess.run(["ping", "-c1", "-W1", "10.9.0.2"], stdout=subprocess.DEVNULL)
            lab.pause()
            w.start_or_stop()
            self.wait()
            self.assertEqual([d["address"] for d in w.net.devices.values() if w.net.is_new(d)], ["10.9.0.40"])
            here = [d["address"] for d in w.net.devices.values() if d["last"] == w.net.number]
            self.assertNotIn("10.9.0.20", here, "it left, although the kernel still knows it")
            self.assertIn("10.9.0.30", here, "it is quiet, and the kernel is asking for it again")
            self.assertEqual(w.net.listed()[-1][1]["address"], "10.9.0.20", "the one that left comes last")
            w.list.setCurrentRow(2)
            w.label_field.setText("Attic storage")
            w.label_field.editingFinished.emit()
            self.shot("netscan-devices")
            texts = [x.text() for x in w.findChildren(QLabel)]
            self.assertIn("New", texts)
            self.assertTrue(any("SSH replaces it" in t for t in texts))
            again = json.loads(w.net.file.read_text())
            self.assertEqual(again["devices"]["00:11:32:00:00:10"]["label"], "Attic storage")

            # Another network with the same addresses, such as in a hotel
            lab.remove(2, forget=True)
            lab.add(2, "50:c7:bf:99:99:02", "80=")
            network_lab.ip("route", "replace", "default", "via", "10.9.0.2")
            subprocess.run(["ping", "-c1", "-W1", "10.9.0.2"], stdout=subprocess.DEVNULL)
            w.start_or_stop()
            self.assertIsNone(w.engine, "the answer was no")
            self.assertEqual(said, ["Is this still the approved network?"])

            # Stopping
            answers.append(True)
            w.depth.setCurrentText("All ports")
            w.start_or_stop()
            self.wait_a_moment()
            w.start_or_stop()
            self.wait()
            self.assertEqual(w.net.scans[-1]["result"], "stopped")
            log = [json.loads(t) for t in (w.net.folder / "log.jsonl").read_text().splitlines()]
            self.assertEqual([r["event"] for r in log], ["started", "finished"] * 3)
            w.show_start()
            self.shot("netscan-start")
            w.close()

    def wait_a_moment(self):
        end = time.time() + 2
        while time.time() < end:
            app.processEvents()
            time.sleep(.01)


if __name__ == "__main__":
    unittest.main()
