#!/usr/bin/env python3
"""The steps to a free VPN, in the window, without a network. It needs the packages of the desktop image.

    QT_QPA_PLATFORM=offscreen python3 tests/test_free.py [FOLDER FOR PICTURES]
"""
import json
import os
import pathlib
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "includes/usr/lib/valcon-privacy"))
import vpn  # noqa: E402
import state  # noqa: E402
import free  # noqa: E402
import window  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

PICTURES = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and os.path.isdir(sys.argv[-1]) else None
CONF = "[Interface]\nPrivateKey = x\n[Peer]\n"
# Stands in for /usr/bin/valcon-privacy: it writes down what it was asked to do.
TOOL = """#!/usr/bin/python3
import json, sys
folder = {folder!r}
open(folder + "/calls", "a").write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1] == "import":
    if {fail}: sys.exit("This is not a WireGuard file.")
    open(folder + "/vpns", "a").write(sys.argv[3] + "\\n")
"""
app = QApplication([])


class Connection:
    def __init__(self, name): self.name = name
    def get_id(self): return self.name
    def get_uuid(self): return "id of " + self.name


class Steps(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = pathlib.Path(self.tmp.name)
        self.downloads = self.folder / "Downloads"
        self.downloads.mkdir()
        test = self

        class Switch:
            def all(self):
                vpns = test.folder / "vpns"
                return [Connection(n) for n in vpns.read_text().splitlines()] if vpns.exists() else []
        self.replace(vpn, "Switch", Switch)
        self.replace(state, "read", lambda _: {"state": "off", "title": "Off", "detail": "", "block": "off", "vpn": None,
                                               "routes": dict.fromkeys(("IPv4", "IPv6", "DNS"), "outside")})
        self.replace(free.QStandardPaths, "writableLocation", lambda _: str(self.downloads))
        self.opened = []
        self.replace(free.QDesktopServices, "openUrl", lambda u: self.opened.append(u.toString()))

    def replace(self, where, name, new):
        self.addCleanup(setattr, where, name, getattr(where, name))
        setattr(where, name, new)

    def tool(self, fail=False):
        path = self.folder / "tool"
        path.write_text(TOOL.format(folder=str(self.folder), fail=fail))
        path.chmod(0o755)
        self.replace(window, "TOOL", str(path))

    def calls(self):
        path = self.folder / "calls"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def until(self, true, seconds=8):
        end = time.time() + seconds
        while not true() and time.time() < end:
            app.processEvents()
            time.sleep(0.01)
        self.assertTrue(true())

    def picture(self, widget, name):
        app.processEvents()
        if PICTURES:
            widget.grab().save(str(PICTURES / f"{name}.png"))

    def go(self, inside):
        """Open the steps from the window as a person does, and do something in them."""
        shown = window.Window()
        shown.show()
        self.picture(shown, "window")
        problems = []

        def run():
            try:
                inside(app.activeModalWidget())
            except BaseException as e:  # noqa: BLE001 - raised again below, outside Qt
                problems.append(e)
                app.activeModalWidget().reject()
        QTimer.singleShot(50, run)
        shown.free.click()
        if problems:
            raise problems[0]
        return shown

    def test_the_downloaded_file_is_added_and_turned_on(self):
        self.tool()
        (self.folder / "vpns").write_text("Client\n")
        old = self.downloads / "old.conf"
        old.write_text(CONF)
        os.utime(old, (1, 1))
        new = self.downloads / "wg-US-FREE#12 (1).conf"

        def person(steps):
            self.assertFalse(steps.add.isEnabled())
            steps.account.click()
            steps.download.click()
            self.picture(steps, "steps-1")
            new.write_text(CONF)
            self.until(steps.add.isEnabled)
            self.picture(steps, "steps-2")
            steps.add.click()
        shown = self.go(person)
        self.assertEqual(self.opened, [free.ACCOUNT, free.FILES])
        self.until(lambda: len(self.calls()) == 2 and not shown.job)
        self.assertEqual(self.calls(), [["import", str(new), "Proton VPN"], ["on", "id of Proton VPN"]])

    def test_one_thing_at_a_time(self):
        self.tool()
        w = window.Window()
        w.run("off")
        w.run("block", "on")    # a second press before the first is done
        self.until(lambda: not w.job)
        self.assertEqual(self.calls(), [["off"]])

    def test_nothing_can_be_pressed_without_an_answer(self):
        def fail(_):
            raise vpn.Problem("NetworkManager does not answer.")
        self.replace(state, "read", fail)
        w = window.Window()
        self.assertEqual(w.detail.text(), "NetworkManager does not answer.")
        self.assertFalse(any(b.isEnabled() for b in (w.button, w.choice, w.block, w.add, w.free, w.remove)))

    def test_cancel_changes_nothing(self):
        self.tool()
        self.go(lambda steps: steps.reject())
        self.assertEqual(self.calls(), [])

    def test_a_file_that_does_not_work_is_not_turned_on(self):
        self.tool(fail=True)
        seen = []
        self.replace(QMessageBox, "exec", lambda box: seen.append(box.informativeText()))

        def person(steps):
            (self.downloads / "a.conf").write_text(CONF)
            self.until(steps.add.isEnabled)
            steps.add.click()
        self.go(person)
        self.until(lambda: seen)
        self.assertEqual((seen, len(self.calls())), (["This is not a WireGuard file."], 1))

    def test_other_files_are_not_offered(self):
        (self.downloads / "app.conf").write_text("[Settings]\n")
        (self.folder / "elsewhere").write_text(CONF)
        (self.downloads / "link.conf").symlink_to(self.folder / "elsewhere")
        (self.downloads / "folder.conf").mkdir()
        os.mkfifo(self.downloads / "pipe.conf")
        self.assertIsNone(free.newest(self.downloads, 0))
        self.assertIsNone(free.newest(self.folder / "missing", 0))


class Names(unittest.TestCase):
    def test_a_file_with_any_name_can_be_read(self):
        with tempfile.TemporaryDirectory() as folder:
            key = "YAnz5TF+lXXJte14tji3zlMNftft3QnRgPDvs5qSrWY="
            path = pathlib.Path(folder) / "wg-US-FREE#12 (1).conf"
            path.write_text(f"[Interface]\nPrivateKey = {key}\nAddress = 10.2.0.2/32\nDNS = 10.2.0.1\n[Peer]\nPublicKey = {key}\n"
                            "AllowedIPs = 0.0.0.0/0, ::/0\nEndpoint = 192.0.2.1:51820\n")
            self.assertEqual(vpn.load(str(path)).get_id(), "wg-US-FREE#12 (1)")


if __name__ == "__main__":
    unittest.main()
