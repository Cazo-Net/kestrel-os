#!/usr/bin/env python3
"""The battery's charge limit over a restart, and what the hooks do at each kind of sleep. The batteries are files."""
import os
import pathlib
import subprocess
import tempfile
import unittest

DESKTOP = pathlib.Path(__file__).resolve().parents[2]
TOOL = DESKTOP / "settings/includes/usr/lib/valcon-settings/charge-limit"
HOOKS = (DESKTOP / "settings/includes/usr/lib/systemd/system-sleep/valcon-disks",
         DESKTOP / "undo/includes/usr/lib/systemd/system-sleep/valcon-undo")


class Test(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)

    def battery(self, name, end, start=None):
        place = self.root / "power" / name
        place.mkdir(parents=True, exist_ok=True)
        (place / "charge_control_end_threshold").write_text(f"{end}\n")
        if start is not None:
            (place / "charge_control_start_threshold").write_text(f"{start}\n")

    def now(self, name, which="end"):
        return (self.root / "power" / name / f"charge_control_{which}_threshold").read_text().strip()

    def tool(self, word):
        text = TOOL.read_text().replace("/sys/class/power_supply", f"{self.root}/power").replace("/var/lib/valcon-settings", f"{self.root}/keep")
        done = subprocess.run(["sh", "-c", text, "charge-limit", word], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stderr), (0, ""))

    def test_a_laptop_that_forgets(self):
        self.battery("BAT0", 80)
        self.battery("BAT1", 85, 75)
        (self.root / "power/AC").mkdir()
        self.tool("restore")    # nothing is saved yet
        self.tool("save")
        self.battery("BAT0", 100)
        self.battery("BAT1", 100, 0)
        self.tool("restore")
        self.assertEqual((self.now("BAT0"), self.now("BAT1"), self.now("BAT1", "start")), ("80", "85", "75"))

    def test_a_laptop_that_remembers_keeps_its_own(self):
        self.battery("BAT0", 80)
        self.tool("save")
        self.battery("BAT0", 60)    # chosen in Windows
        self.tool("restore")
        self.assertEqual(self.now("BAT0"), "60")

    def test_no_limit_any_more(self):
        self.battery("BAT0", 80)
        self.tool("save")
        self.battery("BAT0", 100)
        self.tool("save")
        self.tool("restore")
        self.assertEqual(self.now("BAT0"), "100")

    def test_which_sleep_the_hooks_act_on(self):
        tools = self.root / "bin"
        tools.mkdir()
        for name in "sync", "findmnt", "umount", "systemctl", "grub-editenv":
            (tools / name).write_text(f'#!/bin/sh\necho {name} >> "{self.root}/told"\n')
            (tools / name).chmod(0o755)
        for kind, step, expected in (("suspend", "suspend", False), ("hibernate", "hibernate", True), ("hybrid-sleep", "hybrid-sleep", True),
                                     ("suspend-then-hibernate", "suspend", False), ("suspend-then-hibernate", "hibernate", True)):
            for hook, when, name in (HOOKS[0], "pre", "findmnt"), (HOOKS[1], "post", "grub-editenv"):
                told = self.root / "told"
                told.write_text("")
                subprocess.run(["sh", hook, when, kind], check=True,
                               env={"PATH": f"{tools}:{os.environ['PATH']}", "SYSTEMD_SLEEP_ACTION": step})
                self.assertEqual(name in told.read_text().split(), expected, (hook.name, kind, step))


if __name__ == "__main__":
    unittest.main()
