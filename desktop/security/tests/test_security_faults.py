#!/usr/bin/env python3
"""Security mode when a step fails or the disk is full. It changes nothing on this computer.

    python3 security/tests/test_security_faults.py
"""
import importlib.machinery
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
TOOL = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/bin/valcon-security"


def load():
    loader = importlib.machinery.SourceFileLoader("valcon_security", str(TOOL))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_security", loader))
    loader.exec_module(module)
    return module


class Part:
    def __init__(self, name):
        self.id = self.title = name
        self.done = []

    def on(self, state):
        self.done.append("on")

    def off(self, state):
        self.done.append("off")


class Faults(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tool = load()
        self.tool.STATE = pathlib.Path(folder.name, "lib/state.json")
        self.tool.RUN = pathlib.Path(folder.name, "run")
        self.tool.RUN.mkdir()
        self.tool.PARTS = self.parts = [Part("firewall"), Part("kernel"), Part("lock")]
        self.tool.paused = lambda: False
        self.tool.from_another_computer = lambda: False

    def full_disk(self):
        return mock.patch.object(self.tool.os, "fsync", side_effect=OSError(28, "No space left on device"))

    def test_a_start_with_a_full_disk_turns_every_part_on(self):
        state = {**self.tool.load(), "mode": True}
        self.tool.save(state)
        with self.full_disk():
            self.tool.boot(self.tool.load())
        self.assertEqual([p.done for p in self.parts], [["on"]] * 3)

    def test_what_can_not_be_noted_does_not_stop_the_other_parts(self):
        state = {**self.tool.load(), "mode": True}
        self.tool.save(state)
        self.parts[0].on = lambda state: state["saved"].update(x="1")       # something new to write down
        with self.full_disk(), self.assertRaisesRegex(self.tool.Problem, "firewall: .*No space left"):
            self.tool.boot(self.tool.load())
        self.assertEqual([p.done for p in self.parts[1:]], [["on"]] * 2)

    def test_a_service_that_fails_does_not_keep_the_others(self):
        services, calls = self.tool.Services(), []
        self.tool.unit = lambda name: {"LoadState": "loaded", "ActiveState": "active"}
        self.tool.bluetooth_input = lambda: False

        def run(*command, **_):
            calls.append((command[1], command[-1]))
            if command[-1] == "cups.service" and command[1] in ("mask", "start"):
                raise self.tool.Problem("cups.service failed")
        self.tool.run = run
        state = self.tool.load()
        with self.assertRaisesRegex(self.tool.Problem, "cups"):
            services.on(state)
        self.assertIn(("mask", "ssh.service"), calls)
        with self.assertRaisesRegex(self.tool.Problem, "cups"):
            services.off(state)
        self.assertIn(("start", "bluetooth.service"), calls)
        self.assertEqual(state["services"], [])

    def test_a_full_disk_is_said_in_words(self):
        # As root in a namespace of its own, because the tool refuses everyone else.
        code = ("import sys, runpy, os\nsys.argv = ['valcon-security', 'check']\n"
                "def full(*a, **k): raise OSError(28, 'No space left on device')\n"
                "os.geteuid = lambda: 0\nos.open = full\n"
                f"runpy.run_path({str(TOOL)!r}, run_name='__main__')")
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn("No space left on device", done.stderr)


if __name__ == "__main__":
    unittest.main()
