#!/usr/bin/env python3
"""What the "Fix it" buttons decide. Needs PySide6, but no sound, network or screen."""
import json
import os
import pathlib
import sys
import unittest
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path.insert(0, str(PROGRAM))
sys.path.insert(1, "/usr/lib/valcon")   # the shared look
sys.dont_write_bytecode = True
import fixes  # noqa: E402
from pages import network  # noqa: E402
from system import Failed, NoAnswer  # noqa: E402


def sink(name, percent=60, mute=False, plugged=None):
    ports = [{"name": "p", "availability": "available" if plugged else "not available"}] if plugged is not None else []
    return {"name": name, "description": name.title(), "mute": mute, "volume": {"left": {"value_percent": f"{percent}%"}},
            "ports": ports, "active_port": "p" if ports else None}


class Sound(unittest.TestCase):
    def small(self, sinks, default, programs=()):
        self.asked = []

        def pactl(*words):
            if words[0] == "get-default-sink":
                return default
            if words[-1] in ("sinks", "sink-inputs"):
                return json.dumps(sinks if words[-1] == "sinks" else programs)
            self.asked.append(words)
        with mock.patch.object(fixes, "pactl", pactl):
            return fixes.small_things()

    def test_all_well(self):
        self.assertEqual(self.small([sink("box")], "box"), [])
        self.assertEqual(self.asked[-1], ("set-sink-volume", "box", "60%"))   # as it was

    def test_muted_and_quiet(self):
        said = " ".join(self.small([sink("box", 3, True)], "box"))
        self.assertIn("muted", said)
        self.assertIn("40 %", said)
        self.assertEqual(self.asked[-1], ("set-sink-volume", "box", "40%"))

    def test_nothing_plugged_in(self):
        said = self.small([sink("hdmi", plugged=False), sink("speakers", plugged=True)], "hdmi")
        self.assertIn(("set-default-sink", "speakers"), self.asked)
        self.assertIn("Speakers now", said[0])

    def test_a_muted_program(self):
        said = self.small([sink("box")], "box", [{"index": 7, "mute": True, "properties": {"application.name": "Firefox"}}])
        self.assertIn(("set-sink-input-mute", 7, "0"), self.asked)
        self.assertEqual(said, ["Firefox was muted. It is not any more."])

    def test_no_speakers(self):
        self.assertIsNone(self.small([sink("auto_null")], "auto_null"))

    def test_stuck(self):
        with mock.patch.object(fixes, "small_things", side_effect=[NoAnswer("x"), []]), mock.patch.object(fixes, "run") as run, \
                mock.patch.object(fixes, "wait_for", return_value=True):
            self.assertIn("started again", fixes.sound())
        self.assertIn("--signal=KILL", run.call_args_list[0].args)


class Internet(unittest.TestCase):
    def look(self, said, dns="--", neighbour="lladdr 00:11 REACHABLE", state="connected"):
        """(the answer, whether the adapter was started again)"""
        def run(*command, **_options):
            return {"nmcli": "10.0.0.1", "ip": neighbour}.get(command[0], "")
        with mock.patch.object(fixes, "run", run), mock.patch.object(fixes, "answer", return_value=said), \
                mock.patch.object(fixes, "has", return_value=False), mock.patch.object(fixes, "as_root") as root, \
                mock.patch.object(fixes, "wait_for"), mock.patch.object(network, "details", return_value={"ipv4.dns": dns}), \
                mock.patch.object(network, "devices", return_value=[{"name": "wlan0", "kind": "wifi", "state": state}]):
            return fixes.network(), root.called

    def test_leaves_a_good_adapter_alone(self):
        for said, options, words in (("yes", {}, "works"), ("portal", {}, "sign in"), ("no names", {"dns": "1.2.3.4"}, "1.2.3.4"),
                                     ("", {}, "router answers")):
            text, restarted = self.look(said, **options)
            self.assertIn(words, text)
            self.assertIn("Nothing was changed", text)
            self.assertFalse(restarted)

    def test_starts_it_again(self):
        for options in {"neighbour": "FAILED"}, {"state": "disconnected"}:
            text, restarted = self.look("", **options)
            self.assertTrue(restarted)
            self.assertIn("did not help", text)

    def test_network_service_gone(self):
        with mock.patch.object(fixes, "run", side_effect=Failed("not running")), mock.patch.object(fixes, "as_root") as root, \
                mock.patch.object(fixes, "wait_for"), mock.patch.object(fixes, "internet", return_value=("The internet works.", False)):
            self.assertEqual(fixes.network(), "The network adapter was started again. The internet works.")
        self.assertTrue(root.called)


if __name__ == "__main__":
    unittest.main()
