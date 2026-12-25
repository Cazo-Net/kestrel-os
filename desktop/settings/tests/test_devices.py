#!/usr/bin/env python3
"""Bluetooth that a laptop takes away while it is off, and the search for printers. Needs PySide6, but no hardware."""
import os
import pathlib
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path.insert(0, str(PROGRAM))
sys.path.insert(1, "/usr/lib/valcon")   # the shared look
sys.dont_write_bytecode = True
from pages import bluetooth, printers  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from system import Failed  # noqa: E402

app = QApplication.instance() or QApplication([])


def helper(name):
    environment = dict(os.environ)   # admin clears it for itself
    spec = spec_from_loader(name, SourceFileLoader(name, str(PROGRAM / name)))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    os.environ.update(environment)
    return module


class Bluetooth(unittest.TestCase):
    def radios(self, **soft):
        place = tempfile.TemporaryDirectory()
        self.addCleanup(place.cleanup)
        for n, (kind, value) in enumerate(soft.items()):
            radio = pathlib.Path(place.name, f"rfkill{n}")
            radio.mkdir()
            (radio / "type").write_text(kind + "\n")
            (radio / "soft").write_text(value + "\n")
        return mock.patch.object(bluetooth, "RADIOS", pathlib.Path(place.name))

    def test_only_its_own_switch_counts(self):
        for soft, off in (({"bluetooth": "1", "wlan": "0"}, True), ({"bluetooth": "0", "wlan": "1"}, False), ({}, False)):
            with self.radios(**soft):
                self.assertEqual(bluetooth.blocked(), off, soft)

    def test_the_switch_works_while_the_adapter_is_away(self):
        page = bluetooth.Bluetooth(mock.Mock(modules=()))
        for state, usable, note in (((None, [], False, True), True, "Off"), ((None, [], True, True), False, "Turned off by security mode"),
                                    ((None, [], False, False), False, "This computer has no Bluetooth, or its driver is missing.")):
            with mock.patch.object(page.power, "set_note") as said:
                page.show_state(state)
            self.assertEqual(page.power.control.isEnabledTo(page.power.control.parentWidget()), usable, state)
            said.assert_called_with(note)

    def test_turning_on_waits_for_the_adapter(self):
        looks = iter([(None, []), (None, []), ({"path": "/hci0"}, [])])
        with mock.patch.multiple(bluetooth, run=mock.DEFAULT, put=mock.DEFAULT, look=lambda: next(looks)) as did:
            bluetooth.turn(True)
        self.assertEqual(did["run"].call_args.args[1:], ("unblock", "bluetooth"))
        self.assertEqual(did["put"].call_args.args[1], "/hci0")

    def test_no_adapter_to_turn_off(self):
        with mock.patch.object(bluetooth, "look", lambda: (None, [])), self.assertRaises(Failed):
            bluetooth.turn(False)


class Printers(unittest.TestCase):
    def switched(self, state, cable=False, masked=False):
        """What the switch does, in order. cable: a new USB printer is plugged in, which needs Avahi too. masked: in security mode."""
        admin, did = helper("admin"), []

        def run(*command, check=True):
            did.append(command[1])
            self.assertFalse(masked and command[1] == "restart", "systemd refuses this")
            return mock.Mock(returncode=0 if cable or "ipp-usb.service" not in command else 3, stdout="masked-runtime\n" if masked else "disabled\n")
        with tempfile.TemporaryDirectory() as folder:
            link = pathlib.Path(folder, "avahi-daemon.service")
            link.symlink_to("/dev/null")
            with mock.patch.multiple(admin, run=run, both=did.append, LINKS=[link, pathlib.Path(folder, "missing")]):
                admin.discovery(state)
            self.assertEqual(link.is_symlink(), not masked)
        return did

    def test_search_on_the_network(self):
        self.assertEqual(self.switched("on"), ["enable", "restart", "--add-service=mdns"])
        self.assertEqual(self.switched("off", cable=True), ["--remove-service=mdns", "disable", "is-enabled", "is-active", "restart"])
        self.assertEqual(self.switched("off")[-1], "stop")

    def test_search_goes_off_in_security_mode_too(self):
        self.assertEqual(self.switched("off", cable=True, masked=True), ["--remove-service=mdns", "disable", "is-enabled"])

    def test_the_switch_shows_what_comes_back_after_security_mode(self):
        with tempfile.TemporaryDirectory() as folder:
            link = pathlib.Path(folder, "avahi-daemon.service")
            with mock.patch.object(printers, "AVAHI", link):
                self.assertFalse(printers.looking())
                link.symlink_to("/nowhere")
                self.assertTrue(printers.looking())

    def test_the_way_to_a_network_printer_is_named(self):
        page = printers.Printers(mock.Mock(modules=()))
        for look, said in ((True, ""), (False, "For a printer on the network, turn on the switch below first.")):
            with mock.patch.object(page.add, "set_note") as note:
                page.show_state({"printers": [], "look": look, "scan": True})
            note.assert_called_with(said)


if __name__ == "__main__":
    unittest.main()
