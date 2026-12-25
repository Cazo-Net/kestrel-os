#!/usr/bin/env python3
"""This computer's own address in a VPN, on real tunnels in a network of their own. Needs root, and no Internet.

    sudo unshare -n python3 tests/test_address.py
"""
import pathlib
import subprocess
import sys
import types
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-privacy"))
sys.modules["vpn"] = types.SimpleNamespace(TUNNEL="valcon-vpn", NM=None, is_ours=None)  # the real one needs NetworkManager
import state  # noqa: E402


def ip(*words):
    subprocess.run(["ip", *words], check=True)


def tunnel(name, address):
    ip("tuntap", "add", "dev", name, "mode", "tun")
    ip("address", "add", address, "dev", name)


class Address(unittest.TestCase):
    def test_the_own_address_is_found(self):
        self.assertIsNone(state.address())
        ip("link", "add", "eth7", "type", "bridge")
        ip("address", "add", "192.168.7.2/24", "dev", "eth7")
        ip("link", "set", "eth7", "up")
        tunnel("tun0", "10.10.16.3/23")
        self.assertIsNone(state.address())  # it is not up
        ip("link", "set", "tun0", "up")
        self.assertEqual(state.address(), "10.10.16.3")  # a VPN that was started in a terminal
        tunnel("valcon-vpn", "10.8.0.2/24")
        ip("link", "set", "valcon-vpn", "up")
        self.assertEqual(state.address(), "10.8.0.2")  # Valcon's own switch goes first


if __name__ == "__main__":
    unittest.main()
