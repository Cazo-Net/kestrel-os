#!/usr/bin/env python3
"""Tests of the quick panel's helper, with programs that only pretend: python3 test_quick.py.

Nothing on this computer changes: nmcli and valcon-privacy are small scripts in a folder of the test.
"""
import importlib.machinery
import importlib.util
import io
import json
import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

PROGRAM = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-settings/quick"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings/quick")
loader = importlib.machinery.SourceFileLoader("quick", str(PROGRAM))
quick = importlib.util.module_from_spec(importlib.util.spec_from_loader("quick", loader))
loader.exec_module(quick)
real_run = subprocess.run

HOME, WORK = "11111111-2222-3333-4444-555555555555", "66666666-7777-8888-9999-000000000000"
NMCLI = f"""#!/bin/sh
echo "$@" >> "$(dirname "$0")/asked"
case "$*" in *"connection show"*) printf '%s\\n' 'aaaa:802-3-ethernet:yes:Cable' '{HOME}:wireguard:no:Home' '{WORK}:vpn:yes:Client\\: lab';; esac
"""
PRIVACY = f"""#!/bin/sh
echo "$@" >> "$(dirname "$0")/asked"
case "$1" in
status) echo '{{"state": "partial", "title": "On for some addresses only", "detail": "d", "vpn": "Client: lab", "block": "on", "routes": {{"IPv4": "outside", "IPv6": "none", "DNS": "vpn"}}}}';;
list) echo '[{{"name": "Home", "uuid": "{HOME}", "active": false, "last": false}}, {{"name": "Client: lab", "uuid": "{WORK}", "active": true, "last": true}}]';;
esac
"""


class Quick(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        for name, text in (("nmcli", NMCLI), ("valcon-privacy", PRIVACY)):
            (self.folder / name).write_text(text)
            (self.folder / name).chmod(stat.S_IRWXU)
        self.enterContext(mock.patch.object(quick.subprocess, "run", lambda command, **more: real_run([str(self.folder / command[0]), *command[1:]], **more)))

    def asked(self):
        return (self.folder / "asked").read_text().splitlines() if (self.folder / "asked").exists() else []

    def privacy(self, there):
        self.enterContext(mock.patch.object(quick, "PRIVACY", "valcon-privacy"))
        self.enterContext(mock.patch.object(quick.shutil, "which", lambda program: program if there else None))

    def test_the_state_with_the_privacy_switch(self):
        self.privacy(True)
        state = quick.vpn_state()
        self.assertEqual((state["on"], state["warn"], state["name"]), (True, True, "Client: lab"))
        self.assertEqual(state["routes"], {"IPv4": "blocked", "IPv6": "none", "DNS": "vpn"})   # outside, and the block is on
        self.assertEqual(state["known"], [{"name": "Home", "id": HOME, "on": False}, {"name": "Client: lab", "id": WORK, "on": True}])

    def test_the_state_without_it(self):
        self.privacy(False)
        state = quick.vpn_state()
        self.assertEqual((state["there"], state["on"], state["title"], state["state"]), (True, True, "Client: lab", "on"))
        self.assertEqual([each["name"] for each in state["known"]], ["Home", "Client: lab"])   # the name keeps its colon

    def test_one_vpn_is_turned_on_by_its_id(self):
        self.privacy(True)
        quick.vpn("on", HOME)
        self.assertEqual(self.asked()[-1], f"on {HOME}")   # by its id: two VPNs may have one name
        self.privacy(False)
        quick.vpn("on", HOME)
        self.assertEqual(self.asked()[-1], f"--wait 45 connection up {HOME}")

    def test_a_name_with_a_line_break_or_hidden_characters(self):
        (self.folder / "nmcli").write_text(NMCLI.replace("'aaaa:802-3-ethernet:yes:Cable'", "'aaaa:802-11-wireless:no:Two' 'lines' 'x:vpn:yes:not an entry'").replace(":Home'", ":Ho\u202eme\u200b'"))
        self.privacy(False)
        self.assertEqual([each["name"] for each in quick.vpn_state()["known"]], ["Home", "Client: lab"])
        quick.vpn("on", HOME)
        self.assertEqual(self.asked()[-1], f"--wait 45 connection up {HOME}")

    def test_an_id_that_is_not_a_vpn_is_refused(self):
        for there in (True, False):
            self.privacy(there)
            for wrong in ("aaaa", "99999999-7777-8888-9999-000000000000"):
                before = len(self.asked())
                with self.assertRaises(SystemExit):
                    quick.vpn("on", wrong)
                self.assertFalse([line for line in self.asked()[before:] if " up " in line or line.startswith("on")])

    def test_what_the_panel_may_send(self):
        for words in (["vpn", "on", "Home; reboot"], ["vpn", "on", HOME, "more"], ["vpn", "off", HOME], ["vpn", "up"]):
            done = real_run([sys.executable, "-I", str(PROGRAM), *words], capture_output=True, text=True, env={"PATH": str(self.folder)})
            self.assertNotEqual(done.returncode, 0, words)
            self.assertEqual(self.asked(), [], words)


if __name__ == "__main__":
    unittest.main(verbosity=2)
