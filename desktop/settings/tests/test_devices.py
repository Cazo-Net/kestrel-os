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
import printing  # noqa: E402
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

    def test_a_found_printer_stays(self):
        """CUPS forgets it without the search. So it gets a queue of its own, with its address in place of its name."""
        admin, did = helper("admin"), []
        places = "device for Acme_Office: ipps://acme-9f.local:8443/ipp/print\ndevice for Cable: ipp://localhost:60000/ipp/print\n"

        def run(*command, check=True):
            did.append(" ".join(command))
            return mock.Mock(returncode=0, stdout=places if command[:2] == ("lpstat", "-v") else "")
        with mock.patch.multiple(admin, run=run, both=mock.DEFAULT), mock.patch("builtins.print") as said, mock.patch.object(admin, "scanner") as scanner, \
                mock.patch.object(admin.socket, "getaddrinfo", return_value=[(0, 0, 0, "", ("192.0.2.9", 0))]) as looked, \
                mock.patch.object(admin.socket, "gethostbyaddr", side_effect=OSError):
            admin.discovery("off", "Acme_Office", "Cable", "Gone")
        self.assertEqual(looked.call_args.args[0], "acme-9f.local")
        made = [line for line in did if line.startswith("lpadmin -p")]
        self.assertEqual(len(made), 1)
        self.assertIn("-p Acme_Office -v ipps://192.0.2.9:8443/ipp/print -m everywhere", made[0])
        self.assertLess(did.index("lpadmin -x Acme_Office"), did.index(made[0]))
        self.assertIn("lpadmin -d Acme_Office", did)
        self.assertLess(did.index(made[0]), did.index("systemctl disable avahi-daemon.socket avahi-daemon.service"))
        scanner.assert_called_once_with("Acme_Office", "192.0.2.9", "valcon-found.conf")
        self.assertIn("Gone did not answer", said.call_args.args[0])

    def test_the_name_that_the_router_gives_it_is_better_than_its_address(self):
        admin = helper("admin")
        for name, there, wanted in (("acme.fritz.box", "192.0.2.9", ("acme.fritz.box", "192.0.2.9")), ("acme.lan", "192.0.2.7", ("192.0.2.9",)),
                                    ("acme-9f.local", "192.0.2.9", ("192.0.2.9",)), ("-x/y", "192.0.2.9", ("192.0.2.9",))):
            with mock.patch.object(admin.socket, "gethostbyaddr", return_value=(name, [], [])), \
                    mock.patch.object(admin.socket, "getaddrinfo", return_value=[(0, 0, 0, "", (there, 0))]):
                self.assertEqual(admin.lasting("192.0.2.9"), wanted)

        def run(*command, check=True):
            if command[0] == "lpadmin" and "-v" in command:
                made.append(command[command.index("-v") + 1])
                return mock.Mock(returncode="acme.lan" in made[-1] and not known, stdout="")
            return mock.Mock(returncode=0, stdout="device for Acme: ipp://acme-9f.local/ipp/print\n" if command[:2] == ("lpstat", "-v") else "")
        for known, wanted in ((True, ["acme.lan"]), (False, ["acme.lan", "192.0.2.9"])):
            made = []
            with mock.patch.object(admin, "run", run), mock.patch.object(admin, "scanner") as scanner, mock.patch.object(admin, "lasting", return_value=("acme.lan", "192.0.2.9")), \
                    mock.patch.object(admin.socket, "getaddrinfo", return_value=[(0, 0, 0, "", ("192.0.2.9", 0))]):
                admin.keep(["Acme"])
            self.assertEqual(made, [f"ipp://{place}:631/ipp/print" for place in wanted])
            scanner.assert_called_once_with("Acme", wanted[-1], "valcon-found.conf")

    def test_its_scanner_stays_too(self):
        admin = helper("admin")
        with tempfile.TemporaryDirectory() as place, mock.patch.object(admin, "SCANNERS", pathlib.Path(place, "airscan.d")), \
                mock.patch.object(admin, "run", return_value=mock.Mock(returncode=0, stdout="")), \
                mock.patch.object(admin.urllib.request, "urlopen") as asked:
            def answer(url, **_how):
                if not url.startswith("https://192.0.2.9/"):
                    raise OSError
                return mock.MagicMock(**{"__enter__.return_value.read.return_value": b"<scan:ScannerCapabilities>"})
            asked.side_effect = answer
            file = admin.SCANNERS / "valcon-added.conf"
            for name in "Acme_Office", "Other", "Acme_Office":
                admin.printer("add", name, "ipp://192.0.2.9/ipp/print")
            self.assertEqual(file.read_text(), '[devices]\n"Other" = https://192.0.2.9/eSCL, eSCL\n[devices]\n"Acme Office" = https://192.0.2.9/eSCL, eSCL\n')
            admin.printer("remove", "Other")
            self.assertEqual(file.read_text(), '[devices]\n"Acme Office" = https://192.0.2.9/eSCL, eSCL\n')
            admin.printer("add", "Paper_only", "ipp://192.0.2.8/ipp/print")
            self.assertNotIn("Paper", file.read_text())

    def test_nothing_is_left_of_a_printer_that_did_not_work(self):
        admin, did = helper("admin"), []

        def run(*command, check=True):
            did.append(command)
            return mock.Mock(returncode=int("-v" in command and command[0] == "lpadmin"), stdout="")
        with mock.patch.object(admin, "run", run), mock.patch.object(admin, "scanner") as scanner:
            with self.assertRaises(SystemExit):
                admin.printer("add", "Acme", "ipp://192.0.2.9/ipp/print")
        self.assertEqual(did[-1], ("lpadmin", "-x", "Acme"))
        scanner.assert_not_called()

    def test_nothing_strange_reaches_cups(self):
        admin = helper("admin")
        with mock.patch.object(admin, "run") as run:
            for wrong in (("add", "-x", "ipp://a/ipp/print"), ("add", "A", "file:///etc/shadow"), ("add", "A", "ipp://a/ipp/print -o x"), ("remove", "../a"),
                          ("remove",), ("add", "A", "ipp://a@b/ipp/print")):
                with self.assertRaises(SystemExit, msg=wrong):
                    admin.printer(*wrong)
            with self.assertRaises(SystemExit):
                admin.discovery("off", "a b")
        run.assert_not_called()

    def test_the_firewall_that_is_off_forgets_the_search_too(self):
        admin = helper("admin")
        with mock.patch.object(admin, "run", side_effect=lambda *command, check=True: mock.Mock(returncode=252 if "--state" in command else 0)) as run:
            admin.both("--remove-service=mdns")
        self.assertEqual([call.args for call in run.call_args_list[1:]], [
            ("firewall-offline-cmd", "--remove-service-from-zone=mdns"),
            ("firewall-offline-cmd", "--zone=valcon-phone", "--remove-service-from-zone=mdns")])

    def test_only_printers_in_use_are_kept(self):
        one = {"stays": False, "used": False, "default": False}
        found = [one | {"name": "A"}, one | {"name": "B", "default": True}, one | {"name": "C", "used": True}, one | {"name": "D", "used": True, "stays": True}]
        with mock.patch.object(printers, "as_admin") as admin:
            printers.stop_looking(found)
            admin.assert_called_with("discovery", "off", "B", "C")
            printers.stop_looking(found[:1])
            admin.assert_called_with("discovery", "off", "A")

    def test_troubles_in_plain_words(self):
        for state, message, reasons, said in (
                (4, "Printing.", ["cups-waiting-for-job-completed", "media-empty-warning"], "Out of paper."), (3, "", "none", ""), (3, "", ["none"], ""),
                (4, "The printer may not exist or is unavailable at this time.", ["none"], printing.SILENT), (4, "", ["offline-report"], printing.SILENT),
                (5, "", ["paused"], "Stopped after a fault."), (3, "", ["toner-low-warning", "cover-open-error"], "A cover is open.")):
            self.assertEqual(printers.trouble(state, message, reasons), said, reasons)

    def test_adding_by_address(self):
        answers = {"ipp://192.0.2.9/ipp/print": "", "ipps://192.0.2.9/ipp/print": "  printer-make-and-model (textWithoutLanguage) = HP Laser (M234), 2024\n"}
        with mock.patch.object(printers, "run", side_effect=lambda *command, **_how: answers.get(command[4], "")), \
                mock.patch.object(printers, "as_admin") as admin:
            printers.add_by_address(" http://192.0.2.9/index.html ")
            admin.assert_called_once_with("printer", "add", "HP_Laser_M234_2024", "ipps://192.0.2.9/ipp/print")
            for wrong in ("-o x", "192.0.2.10", "my printer"):
                with self.assertRaises(Failed):
                    printers.add_by_address(wrong)
            admin.assert_called_once()

    def test_the_page_shows_what_waits(self):
        page = printers.Printers(mock.Mock(modules=()))
        each = {"name": "A_B", "words": "A B", "default": False, "stays": True, "used": True, "stopped": True, "trouble": "Out of paper."}
        state = {"closed": False, "printers": [each], "waiting": [(7, "<b>Letter</b>", "A_B", True)], "look": False, "scan": True, "old": True,
                 "reads": {"eng", "ara"}, "scanner": False}
        page.show_state(state)
        self.assertEqual([row.title.text() for row in page.list.rows], ["A B"])
        self.assertEqual([row.title.text() for row in page.queue.rows], ["<b>Letter</b>"])
        self.assertIn("English, Arabic", page.reading.note.text())
        self.assertNotIn("ara", [page.reading.control.itemData(i) for i in range(page.reading.control.count())])
        page.show_state(state | {"closed": True, "printers": [], "waiting": []})
        self.assertEqual([row.title.text() for row in page.list.rows], ["Printing is off"])
        self.assertFalse(page.queue.rows)


if __name__ == "__main__":
    unittest.main()
