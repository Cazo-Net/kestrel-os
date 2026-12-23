#!/usr/bin/env python3
"""The test for a slow connection. What it says needs PySide6 only.

    python3 tests/test_speed.py                       # what it says about given numbers
    sudo VALCON_NET_LAB=1 python3 tests/test_speed.py # measures lines that are slow on purpose; in a throwaway container only
"""
import os
import pathlib
import subprocess
import sys
import time
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path.insert(0, str(PROGRAM))
sys.path.insert(1, "/usr/lib/valcon")
sys.dont_write_bytecode = True
import speed  # noqa: E402

GOOD = {"kind": "wifi", "signal": 80, "slow_band": False, "vpn": None, "names": 15, "server": 14, "server_busy": 40,
        "router": 3, "router_busy": 8, "lost": 0, "down": 94}
CABLE = {**GOOD, "kind": "cable", "speed": 1000, "router": 0.4, "router_busy": 0.6}


class Words(unittest.TestCase):
    def test_names_the_slow_part(self):
        for start, change, words in (
                (GOOD, {}, "Nothing is slow"),
                (GOOD, {"signal": 25}, "The Wi-Fi between"),
                (GOOD, {"router": 60, "slow_band": True}, "5 GHz"),
                (GOOD, {"lost": 0.3}, "The Wi-Fi between"),
                (GOOD, {"names": 900}, "Looking up names"),
                (GOOD, {"names": None}, "Looking up names"),
                (GOOD, {"server_busy": 700, "router_busy": 600}, "The Wi-Fi gets slow"),
                (GOOD, {"server_busy": 700}, "Smart Queue"),
                (GOOD, {"server_busy": None}, "Smart Queue"),
                (GOOD, {"down": 3}, "internet provider"),
                (GOOD, {"down": 3, "vpn": "Home"}, "through the VPN"),
                (GOOD, {"router": None, "router_busy": None, "lost": 1}, "Nothing is slow"),   # a router that ignores pings
                (CABLE, {}, "Nothing is slow"),
                (CABLE, {"router": 40}, "although it is a cable"),
                (CABLE, {"speed": 100}, "runs at 100 Mbit/s"),
                (CABLE, {"speed": -1, "down": 5}, "internet provider"),
                (CABLE, {"server": 300, "server_busy": 310}, "internet provider")):
            with self.subTest(change):
                self.assertIn(words, speed.verdict({**start, **change}))
                self.assertIn("Mbit/s", speed.numbers({**start, **change}))


@unittest.skipUnless(os.environ.get("VALCON_NET_LAB") and os.path.exists("/.dockerenv"), "changes this computer's network")
class Lines(unittest.TestCase):
    """The container has a cable, wan0, to the namespace "router" (tests/net_lab.sh)."""

    def router(self, command):
        subprocess.run(f"ip netns exec router {command}", shell=True, check=True)

    def shape(self, line):
        """Between the router and the provider, or with "lan0" between this computer and the router."""
        self.router(f"tc qdisc add dev {line}")
        self.addCleanup(self.router, f"tc qdisc del dev {line.split()[0]} root")

    def measured(self):
        start = time.monotonic()
        found = speed.measure()
        self.assertLess(time.monotonic() - start, 20)
        print("\n" + speed.verdict(found) + "\n" + speed.numbers(found))
        return found

    def test_a_good_line(self):
        found = self.measured()
        self.assertGreater(found["down"], 200)
        self.assertLess(found["router"], 5)
        self.assertIn("Nothing is slow", speed.verdict(found))

    def test_a_narrow_line_with_a_long_queue(self):
        self.shape("lan0 root tbf rate 20mbit burst 32k limit 2000000")   # 0.8 seconds of waiting
        found = self.measured()
        self.assertTrue(15 < found["down"] < 22, found["down"])
        self.assertGreater(found["server_busy"], 300)
        self.assertIn("gets slow as soon as something downloads", speed.verdict(found))

    def test_a_slow_provider(self):
        self.shape("lan0 root tbf rate 5mbit burst 16k limit 30000")
        found = self.measured()
        self.assertTrue(3 < found["down"] < 6, found["down"])
        self.assertIn("internet provider", speed.verdict(found))

    def test_a_bad_cable(self):
        self.router("nft 'add table ip bad; add chain ip bad in { type filter hook prerouting priority 0; }; "
                    "add rule ip bad in icmp type echo-request numgen random mod 100 < 30 drop'")
        self.addCleanup(self.router, "nft delete table ip bad")
        self.assertIn("The way to your router", speed.verdict(self.measured()))

    def test_no_internet(self):
        self.router("ip link set up0 down")
        self.addCleanup(self.router, "ip link set up0 up")
        with self.assertRaises(speed.Failed):
            speed.measure()


if __name__ == "__main__":
    unittest.main()
