#!/usr/bin/env python3
"""The phone link on a cable: only behind a router that was chosen, though every cable network has the same connection.

Needs iproute2 and python3-gi, and no screen. It starts itself again in a network of its own, with two routers
that have the same address, as at home and in an office.
"""
import importlib.machinery
import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve()
FOLDER = HERE.parents[1] / "includes/usr/lib/valcon-settings"
FOLDER = FOLDER if FOLDER.exists() else pathlib.Path("/usr/lib/valcon-settings")
CABLE, WIFI = "11111111-aaaa", "22222222-bbbb"
HOME, OFFICE = "02:00:00:00:00:01", "02:00:00:00:00:02"


def sh(command):
    subprocess.run(command, shell=True, check=True)


def load(name, file):
    loader = importlib.machinery.SourceFileLoader(name, str(FOLDER / file))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


class Cables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.dont_write_bytecode = True
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        os.environ["XDG_CONFIG_HOME"] = cls.folder.name
        cls.link = load("phone_link", "phone-link")
        cls.cables = cls.link.cables

    def setUp(self):
        self.cables.FILE.unlink(missing_ok=True)
        self.active = [("cable", "802-3-ethernet", CABLE, "valcon-phone")]
        self.link.get = self.get
        self.link.call = lambda _bus, _name, path, *_: ({"connection": dict(zip(("type", "uuid", "zone"), self.active[int(path)][1:]))},)
        self.far = None
        self.plug(HOME)
        self.addCleanup(self.unplug)

    def get(self, _bus, _name, path, _interface, key):
        return {"ActiveConnections": [str(n) for n in range(len(self.active))], "Connection": path, "Devices": [path], "Interface": "cable"}[key]

    def unplug(self):
        if self.far:
            subprocess.run(["ip", "link", "del", "cable"], check=False)
            self.far.kill()
            self.far.wait()
            self.far = None

    def plug(self, address, route=True):
        self.unplug()
        self.far = subprocess.Popen(["unshare", "-n", "sleep", "1000"])
        while os.readlink(f"/proc/{self.far.pid}/ns/net") == os.readlink("/proc/self/ns/net"):
            time.sleep(.05)
        sh(f"""ip link add cable type veth peer name port address {address} netns {self.far.pid}
            nsenter -n -t {self.far.pid} sh -c 'ip addr add 192.168.1.1/24 dev port; ip link set port up'
            ip addr add 192.168.1.20/24 dev cable; ip link set cable up""")
        if route:
            sh("ip route add default via 192.168.1.1 dev cable")

    def router(self):
        end = time.monotonic() + 5
        while (found := self.cables.router("cable")) == "" and time.monotonic() < end:
            time.sleep(.1)
        return found

    def allowed(self):
        self.router()
        return self.link.in_chosen_network(None)

    def test_the_router_is_found(self):
        self.assertEqual(self.router(), HOME)
        self.plug(HOME, route=False)
        self.assertIsNone(self.router())

    def test_a_router_without_an_answer(self):
        self.cables.choose(CABLE, HOME, True)
        sh("ip route replace default via 192.168.1.77 dev cable")
        self.assertIsNone(self.allowed())

    def test_only_behind_the_chosen_router(self):
        self.assertFalse(self.allowed())        # the open firewall zone alone, as an older Valcon left it
        self.assertTrue(self.cables.choose(CABLE, HOME, True))
        self.assertIs(self.allowed(), True)
        self.plug(OFFICE)
        self.assertIs(self.allowed(), False)
        self.assertTrue(self.cables.choose(CABLE, OFFICE, True))
        self.assertIs(self.allowed(), True)
        self.assertTrue(self.cables.choose(CABLE, OFFICE, False))   # home is left
        self.assertIs(self.allowed(), False)
        self.plug(HOME)
        self.assertIs(self.allowed(), True)
        self.assertFalse(self.cables.choose(CABLE, HOME, False))
        self.assertIs(self.allowed(), False)

    def test_wifi_needs_no_router_but_an_unknown_cable_closes_it(self):
        cable = self.active[0]
        self.active = [("wifi", "802-11-wireless", WIFI, "valcon-phone")]
        self.assertIs(self.allowed(), True)
        self.active.append(cable)
        self.assertIs(self.allowed(), False)
        self.active[1] = (*cable[:3], "")       # the firewall is closed on this cable
        self.assertIs(self.allowed(), True)
        self.active[0] = (*self.active[0][:3], "")
        self.assertIs(self.allowed(), False)

    def test_a_broken_file_opens_nothing(self):
        for text in ("", "[]", '{"%s": "x"}' % CABLE, '{"%s": [1, null]}' % CABLE, "\0"):
            self.cables.FILE.write_text(text)
            self.assertIs(self.allowed(), False, text)


if __name__ == "__main__":
    if os.environ.get("CABLE_TEST") != "inside":
        os.environ["CABLE_TEST"] = "inside"
        os.execvp("unshare", ["unshare", "--user", "--map-root-user", "--net", sys.executable, *sys.argv])
    unittest.main()
