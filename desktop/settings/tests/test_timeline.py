#!/usr/bin/env python3
"""What the Timeline page makes of the journal and of apt's record. Needs PySide6, and no screen."""
import datetime
import importlib.machinery
import importlib.util
import os
import pathlib
import sys
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path.insert(0, str(PROGRAM))
sys.path.insert(1, "/usr/lib/valcon")   # the shared look
sys.dont_write_bytecode = True
from pages import timeline as t  # noqa: E402

loader = importlib.machinery.SourceFileLoader("history", str(PROGRAM / "history"))
h = importlib.util.module_from_spec(importlib.util.spec_from_loader("history", loader))
loader.exec_module(h)

APT = """
Start-Date: 2026-12-20  09:00:00
Commandline: /usr/bin/unattended-upgrade
Upgrade: libssl3t64:amd64 (3.5.1-1, 3.5.1-1+deb13u1), openssl:amd64 (3.5.1-1, 3.5.1-1+deb13u1)
End-Date: 2026-12-20  09:00:09

Start-Date: 2026-12-21  10:00:00
Commandline: apt install gimp
Requested-By: ana (1000)
Install: gimp:amd64 (3.0.4-3), libgegl:amd64 (0.4, automatic), gimp-data:amd64 (3.0.4-3, automatic)
End-Date: 2026-12-21  10:00:30

Start-Date: 2026-12-21  11:00:00
Purge: nmap:amd64 (7.95)
Error: Sub-process /usr/bin/dpkg returned an error code (1)
End-Date: 2026-12-21  11:00:01
"""


def usb(path, when, number, product, maker="", serial="", keyboard=False):
    vendor, model = number.split(":")
    lines = [f"usb {path}: New USB device found, idVendor={vendor}, idProduct={model}, bcdDevice= 1.00", f"usb {path}: Product: {product}"]
    lines += [f"usb {path}: Manufacturer: {maker}"] * bool(maker) + [f"usb {path}: SerialNumber: {serial}"] * bool(serial)
    if keyboard:
        lines.append(f"hid-generic 0003:0781:5581.0002: input,hidraw1: USB HID v1.11 Keyboard [{maker} {product}] on usb-0000:00:14.0-2/input0")
    return [(when, line, {}) for line in lines]


class Timeline(unittest.TestCase):
    def test_programs(self):
        said = [t.say(e) for e in t.packages(APT)]
        self.assertEqual(said, [("Updated libssl3t64 and openssl", "by itself"), ("Installed gimp", "with 2 parts that it needs"),
                                ("Removed nmap", "it did not finish")])

    def test_going_back(self):
        update = t.packages(APT)[1]
        self.assertEqual(t.before([{"id": 4, "kind": "update", "time": update["time"] - 2}], update), 4)
        self.assertIsNone(t.before([{"id": 4, "kind": "update", "time": update["time"] - 900}], update))
        self.assertIsNone(t.before([{"id": 4, "kind": "update", "time": 5}], {"kind": "start", "time": 6}))

    def test_devices(self):
        first, second = 1000, 100000
        seen = [*usb("1-1", first + 2, "05e3:0610", "Hub", "Genesys"), *usb("1-2", first + 500, "0781:5581", "Ultra", "SanDisk", "A1"),
                *usb("1-1", second + 2, "05e3:0610", "Hub", "Genesys"), *usb("1-3", second + 3, "1111:2222", "ACME Left in", "Acme"),
                *usb("1-2", second + 900, "0781:5581", "Ultra", "SanDisk", "A1"),
                *usb("1-2", second + 990, "0781:5581", "Ultra", "SanDisk", "B2", keyboard=True)]
        found = h.devices(seen, [first, second])
        self.assertEqual([t.say(d) for d in found], [
            ("Plugged in SanDisk Ultra", "not seen before in these 30 days"),
            ("Plugged in ACME Left in", "not seen before in these 30 days"),     # while the computer was off
            ("Plugged in SanDisk Ultra", ""),
            ("Plugged in SanDisk Ultra", "not seen before in these 30 days, it works as a keyboard, so it can type")])

    def test_commands_keep_their_secrets(self):
        lines = ["ana : TTY=pts/0 ; PWD=/home/ana ; USER=root ; COMMAND=/usr/bin/mysql -psecret", "ana : TTY=pts/0 ; PWD=/ ; USER=root ; COMMAND=/usr/bin/apt install gimp",
                 "ana: Executing command [USER=root] [TTY=unknown] [CWD=/home/ana] [COMMAND=/usr/lib/valcon-settings/history]",
                 "ana: Executing command [USER=root] [TTY=unknown] [CWD=/home/ana] [COMMAND=/usr/lib/valcon-settings/admin port allow 80/tcp]",
                 "pam_unix(sudo:session): session opened for user root(uid=0) by ana(uid=1000)"]
        self.assertEqual([c["name"] for c in h.commands((1, line, {}) for line in lines)], ["mysql", "apt install", "admin port"])

    def test_wrong_passwords(self):
        line = "pam_unix({}:auth): authentication failure; logname=ana uid=1000 euid=0 tty=/dev/pts/0 ruser=ana rhost=  user=ana"
        found = h.refusals([(10, line.format("sudo"), {}), (20, "PAM 2 more authentication failures; logname=ana", {}), (30, line.format("kde"), {}),
                            (5000, line.format("kde"), {})])
        self.assertEqual([t.say(f) for f in found], [("Wrong password for ana", "3 times, in a terminal"), ("Wrong password for ana", "at the lock screen"),
                                                     ("Wrong password for ana", "at the lock screen")])

    def test_moments(self):
        now = datetime.datetime.now().replace(hour=9, minute=5)
        self.assertEqual(t.moment(now.timestamp()), "Today, 09:05")
        self.assertEqual(t.moment((now - datetime.timedelta(days=1)).timestamp()), "Yesterday, 09:05")


if __name__ == "__main__":
    unittest.main()
