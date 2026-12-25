#!/usr/bin/env python3
"""Tests of what the pages say when something goes wrong: python3 test_pages.py. Needs Valcon's files where the image has them, and a display."""
import datetime
import json
import os
import pathlib
import runpy
import sys
import tempfile
import time
import unittest
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
os.environ.pop("XDG_CONFIG_HOME", None)
PROGRAM = pathlib.Path("/usr/lib/valcon-settings")
sys.path[:0] = ["/usr/lib/valcon-settings", "/usr/lib/valcon-apps", "/usr/lib/valcon"]
sys.dont_write_bytecode = True

from PySide6.QtWidgets import QApplication, QScrollArea

app = QApplication([])
import system
import widgets
from pages import appearance, bluetooth, energy, network, notifications, phone, power, region, storage, timeline, users
from system import Failed


def wait(until, seconds=5):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        app.processEvents()
        time.sleep(.01)
    app.processEvents()


def config(name, words):
    folder = pathlib.Path(home.name, ".config")
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(words)


def refuse(*_args, **_options):
    raise Failed("It refused.")


class TabsOfAGroup(unittest.TestCase):
    def test_a_narrow_window_puts_them_into_a_second_line(self):
        tabs = widgets.Tabs()
        tabs.set_options([(name, name) for name in ("Updates", "Storage", "Accessibility", "About this computer")])
        tabs.show_value("Storage")
        tabs.set_room(28, 2000)
        wide = tabs.sizeHint()
        tabs.set_room(28, wide.width() // 2)
        self.assertLessEqual(tabs.sizeHint().width(), wide.width() // 2)
        self.assertGreater(tabs.sizeHint().height(), wide.height())
        self.assertEqual(tabs.value(), "Storage")
        self.assertEqual(tabs.parts[3].geometry(), tabs.boxes[3])
        tabs.set_room(28, 2000)
        self.assertEqual(tabs.sizeHint(), wide)

    def test_another_text_size(self):
        tabs = widgets.Tabs()
        tabs.set_options([("a", "Time and language"), ("b", "Accessibility")])
        tabs.show_value("b")
        tabs.set_room(28, 900)
        before, usual = tabs.widths, app.font()
        large = app.font()
        large.setPointSizeF(2 * usual.pointSizeF())
        self.addCleanup(app.setFont, usual)
        app.setFont(large)
        tabs.set_room(28, 900)
        self.assertGreater(tabs.widths[0], before[0])
        self.assertEqual(tabs.value(), "b")


class Long(widgets.Page):
    """A page that is longer than its window."""
    name = title = "long"
    icon, again = "", 0
    trouble = None

    def build(self):
        card = self.card()
        for number in range(40):
            card.row(f"Setting {number}")

    def load(self):
        if self.trouble:
            raise Failed(self.trouble)


class Messages(unittest.TestCase):
    def setUp(self):
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.window = mock.Mock(modules={}, areas={})
        self.page = Long(self.window)
        self.window.areas[self.page] = self.area
        self.area.setWidget(self.page)
        self.area.resize(700, 400)
        self.area.show()
        self.addCleanup(self.area.deleteLater)
        wait(lambda: not self.page.loading)
        self.bar = self.area.verticalScrollBar()

    def settle(self):
        wait(lambda: not self.page.jobs and not self.page.loading)
        wait(lambda: False, .1)

    def test_a_failed_change_far_below_is_seen(self):
        self.bar.setValue(self.bar.maximum())
        self.assertGreater(self.bar.value(), 100)
        self.page.do(refuse)
        self.settle()
        self.assertEqual(self.page.message.text(), "It refused.")
        self.assertLess(self.bar.value(), 40)

    def test_a_change_that_works_moves_nothing(self):
        self.bar.setValue(self.bar.maximum())
        self.page.do(lambda: None)
        self.settle()
        self.assertEqual(self.bar.value(), self.bar.maximum())

    def test_what_could_not_be_read_goes_and_never_scrolls(self):
        self.bar.setValue(self.bar.maximum())
        self.page.trouble = "No answer."
        self.page.refresh()
        self.settle()
        self.assertIn("No answer.", self.page.message.text())
        self.assertGreater(self.bar.value(), 100)
        self.page.trouble = None
        self.page.refresh()
        self.settle()
        self.assertEqual(self.page.message.text(), "")

    def test_a_look_at_the_system_leaves_the_words_of_a_failed_change(self):
        self.page.do(refuse)
        self.settle()
        self.page.refresh()
        self.settle()
        self.page.unread("screens", None)
        self.assertEqual(self.page.message.text(), "It refused.")

    def test_the_wait_is_said_and_goes(self):
        self.page.do(lambda: time.sleep(.2), wait="Connecting…")
        self.assertEqual(self.page.message.text(), "Connecting…")
        self.settle()
        self.assertEqual(self.page.message.text(), "")


class Broken(unittest.TestCase):
    """Files with nonsense in them, and services that do not answer, leave the rest of a page alone."""

    def test_quiet(self):
        for words in ("x,y", "2026,13,45,1,1,1", "2026,1", "nan,1,1,1,1,1", "", "1e400,1,1,1,1,1"):
            config("plasmanotifyrc", f"[DoNotDisturb]\nUntil={words}\n")
            self.assertIsNone(notifications.quiet_until(), words)
        config("plasmanotifyrc", "[DoNotDisturb]\nUntil=2999,1,2,3,4,5.5\n")
        self.assertEqual(notifications.quiet_until().year, 2999)

    def test_a_full_disk_is_said(self):
        """KDE's own program reports success there, and the choice jumped back without a word."""
        config("full-test", "[A]\nb=old\n")
        with mock.patch.object(system.shutil, "disk_usage", return_value=mock.Mock(free=0)), self.assertRaisesRegex(Failed, "^The disk is full, so that was not saved"):
            system.write("full-test", "A", "b", "new")
        self.assertEqual(system.read("full-test", "A", "b"), "old")

    def test_quiet_for_an_hour_after_another_time_zone(self):
        """The window stays open while its own page Time and language sets the zone."""
        self.addCleanup(time.tzset)
        keep = lambda *said: config("plasmanotifyrc", f"[DoNotDisturb]\nUntil={said[-1]}\n")     # not every test system has KDE's program for it
        with mock.patch.dict(os.environ, TZ="UTC"), mock.patch.object(notifications, "write", keep):
            time.tzset()
            os.environ["TZ"] = "Asia/Tokyo"     # 9 hours later
            done = []
            widgets.in_background(lambda: notifications.set_quiet(60), lambda *said: done.append(said))
            wait(lambda: done)
            left = notifications.quiet_until() - datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
        self.assertAlmostEqual(left.total_seconds() / 3600, 10, places=1)

    def test_fonts_and_animations(self):
        config("kdeglobals", "[General]\nfont=Inter,big\n[KDE]\nAnimationDurationFactor=quick\n")
        self.assertEqual((appearance.text_size(), appearance.animations()), (11, 1.0))

    def test_timers(self):
        config("powerdevilrc", "[AC][Display]\nTurnOffDisplayWhenIdle=true\nTurnOffDisplayIdleTimeoutSec=soon\n")
        self.assertEqual(power.timer("AC", "off"), power.DEFAULTS["AC"]["off"])

    def test_a_bar_that_does_not_answer(self):
        page = region.Region(mock.Mock(modules={}))
        self.addCleanup(page.deleteLater)
        with mock.patch.object(region, "plasma", refuse), mock.patch.object(region, "run", return_value="Timezone=Asia/Singapore"):
            self.assertEqual(page.load()["style"], 1)

    def test_services_that_are_not_there(self):
        for page in (power, energy, users):
            for name in ("call", "get_all"):
                silent = mock.patch.object(page, name, refuse)
                silent.start()
                self.addCleanup(silent.stop)
        self.assertIsNone(power.battery())
        self.assertEqual(energy.meters(), [])
        self.assertEqual([user["Uid"] for user in users.people()], [os.getuid()])

    def test_no_network_service(self):
        with self.assertRaisesRegex(Failed, "^The network service is not running"):
            system.run("sh", "-c", "echo 'Error: NetworkManager is not running.' >&2; exit 8")
        with self.assertRaisesRegex(Failed, "^No network with SSID"):
            system.run("sh", "-c", "echo 'Error: No network with SSID x found.' >&2; exit 10")

    def test_a_timeline_without_the_password_shows_the_programs(self):
        page = timeline.Timeline(mock.Mock(modules={}))
        self.addCleanup(page.deleteLater)
        event = {"kind": "program", "time": time.time()}
        with mock.patch.multiple(timeline, may_read=lambda: True, as_root=refuse, programs=lambda _since: [event], earlier=lambda: None):
            self.assertEqual(page.load(), {"events": [event], "points": [], "whole": False})

    def test_a_disk_that_was_just_pulled_out(self):
        real = storage.shutil.disk_usage
        stick = {"path": "/dev/sdb1", "label": "STICK", "mountpoints": ["/media/me/STICK"], "rm": True, "hotplug": True, "model": ""}

        def usage(place):
            if place != "/":
                raise PermissionError(place)
            return real("/")
        with mock.patch.object(storage, "run", return_value=json.dumps({"blockdevices": [stick]})), mock.patch.object(storage.shutil, "disk_usage", usage):
            self.assertEqual([place["where"] for place in storage.places()], ["/"])

    def test_no_damage_says_what_the_check_can_not_see(self):
        """Home folders have no checksums in an installed Valcon ("chattr +C"), so a check can't promise that their files are whole."""
        self.assertNotIn("Your own files", storage.no_damage(0, 0, True))
        for home in (False, None):      # None: a result from before this was looked at
            self.assertIn("in Valcon and its programs", storage.no_damage(0, 0, home))
            self.assertIn("Only a backup protects them", storage.no_damage(0, 1, home))
        self.assertIn("could be repaired", storage.no_damage(0, 1, False))

        def flags(number):
            return lambda _file, _request, _room: number.to_bytes(8, "little")
        with mock.patch.object(storage, "run", return_value="1234-abcd"):
            with mock.patch.object(storage.fcntl, "ioctl", flags(0x800000 | 0x80)):
                self.assertFalse(storage.home_has_checksums())
            with mock.patch.object(storage.fcntl, "ioctl", flags(0x80)):
                self.assertTrue(storage.home_has_checksums())
            with mock.patch.object(storage.fcntl, "ioctl", side_effect=OSError(25, "not for this file system")):
                self.assertFalse(storage.home_has_checksums())
        with mock.patch.object(storage, "run", side_effect=lambda *command, **_: command[-1]), mock.patch.object(storage.fcntl, "ioctl", flags(0)):
            self.assertFalse(storage.home_has_checksums())      # home is on another disk, which the check does not read

    def test_eject(self):
        files = {"path": "/dev/mapper/luks-1", "label": "STICK", "mountpoints": ["/media/ada/STICK"], "fstype": "ext4", "rm": False, "hotplug": False}
        half = {"path": "/dev/sdb1", "label": None, "mountpoints": [None], "fstype": "crypto_LUKS", "rm": True, "hotplug": True, "children": [files]}
        stick = {"path": "/dev/sdb", "label": None, "mountpoints": [None], "fstype": None, "rm": True, "hotplug": True, "children": [half]}
        said = []

        def run(*command, **_):
            said.append(command)
            if command[1] == "unmount":
                files["mountpoints"] = [None]
            return json.dumps({"blockdevices": [stick]} if command[0] == "lsblk" else {"data": "/drives/Stick"} if "Drive" in command else {"data": True})
        with mock.patch.object(storage, "run", run), mock.patch.object(storage.shutil, "disk_usage", return_value=mock.Mock(total=9, free=5)):
            place = next(p for p in storage.places() if p["removable"])
            self.assertEqual(storage.eject(place), "You can take out “STICK” now.")
        self.assertIn(("udisksctl", "lock", "-b", "/dev/sdb1"), said)
        self.assertEqual(said[-1][-4:], ("org.freedesktop.UDisks2.Drive", "Eject", "a{sv}", "0"))
        with mock.patch.object(storage, "run", side_effect=storage.Failed("Error unmounting /dev/sdb1: target is busy")), self.assertRaisesRegex(storage.Failed, "still open"):
            storage.eject(place)


class Wifi(unittest.TestCase):
    def setUp(self):
        self.page = network.Network(mock.Mock(modules={}))
        self.addCleanup(self.page.deleteLater)

    def test_disconnect_finds_the_connection_that_is_in_use(self):
        def uuids(used, *rows):
            return network.known({"range": [{"name": name, "used": True, "device": device} for device, name in used.items()],
                                  "saved": [{"name": name, "uuid": f"u-{name}", "kind": "802-11-wireless", "device": device} for name, device in rows]})
        self.assertEqual(uuids({"wlan0": "Home"}, ("Upstairs", "wlan0"))["Home"], "u-Upstairs", "saved under another name")
        self.assertEqual(uuids({"wlan0": "Home", "wlan1": "Lab"}, ("Home", "wlan0"), ("Lab", "wlan1")), {"Home": "u-Home", "Lab": "u-Lab"})
        self.assertEqual(uuids({"wlan0": "A"}, ("A 1", "wlan0"), ("A", ""), ("Hotspot", "wlan1"))["A"], "u-A 1", "an older one has its name")

    def test_what_nmcli_says(self):
        said = {"device": "*:wlan0:Home:80:WPA2\n :wlan0:Cafe\\: free:40:", "connection": "Upstairs:u-1:802-11-wireless:yes:wlan0\nOld:u-2:802-11-wireless:no:"}
        with mock.patch.object(network, "run", lambda *command, **_: said[next(c for c in command if c in said)]):
            self.assertEqual([(n["name"], n["used"]) for n in network.networks()], [("Home", True), ("Cafe: free", False)])
            self.assertEqual(network.known({"range": network.networks(), "saved": network.saved()}), {"Upstairs": "u-1", "Old": "u-2", "Home": "u-1"})

    def test_an_old_password_says_what_to_do(self):
        with mock.patch.object(network, "run", side_effect=Failed("Error: Connection activation failed: Secrets were required, but not provided")):
            with self.assertRaisesRegex(Failed, "saved password for Home .* Forget"):
                network.rejoin("Home", "u-1")

    def test_someone_who_is_no_administrator_adds_a_network_for_herself(self):
        for groups, kept in (((), True), (("netdev",), False), (("sudo",), False)):
            with mock.patch.object(network, "run", return_value="") as run, mock.patch.object(network.os, "getgroups", return_value=[5]), \
                    mock.patch.object(network.grp, "getgrall", return_value=[mock.Mock(gr_name=g, gr_gid=5) for g in groups]):
                network.join("Cafe")
            self.assertEqual(run.call_args.args[-2:] == ("private", "yes"), kept, groups)

    def test_a_network_needs_a_name(self):
        dialog = network.Password(self.page, "", ask_name=True)
        go = next(b for b in dialog.findChildren(network.QDialogButtonBox)[0].buttons() if b.text().replace("&", "") == "Connect")
        self.assertFalse(go.isEnabled())
        dialog.network.setText("Cellar")
        self.assertTrue(go.isEnabled())


class Places(unittest.TestCase):
    def test_typing_a_city_finds_it(self):
        list_ = widgets.Choice(sorted(((zone, region.place(zone)) for zone in ("Asia/Kuala_Lumpur", "Asia/Singapore", "America/Argentina/Buenos_Aires", "UTC")),
                                      key=lambda each: each[1]))
        self.assertEqual([list_.itemText(i) for i in range(4)],
                         ["Buenos Aires (America, Argentina)", "Kuala Lumpur (Asia)", "Singapore (Asia)", "UTC"])
        list_.show_value("UTC")
        list_.view().keyboardSearch("sing")
        self.assertEqual(list_.view().currentIndex().data(), "Singapore (Asia)")

    def test_languages_in_words(self):
        self.assertEqual([region.tongue(code) for code in ("en_US.UTF-8", "de", "ms_MY", "C.UTF-8")],
                         ["English (United States)", "German", "Malay (Malaysia)", "C.UTF-8"])


class Headphones(unittest.TestCase):
    def test_a_silent_device_is_explained(self):
        with mock.patch.object(bluetooth, "call", side_effect=Failed("Call failed: br-connection-page-timeout")):
            with self.assertRaisesRegex(Failed, "Headset did not answer. Turn it on"):
                bluetooth.join("/org/bluez/x", "Headset", True)


class PhoneLink(unittest.TestCase):
    """Turning the link on opens it in the networks of this moment, but not in one that the user gave a firewall zone."""

    def turn_on(self, zones):
        """zones: {name: firewall zone}. Gives the zone of each network afterwards."""
        def run(*command, **_options):
            if command[:4] == ("nmcli", "-g", "connection.zone", "connection"):
                return zones[command[-1]]
            if command[:3] == ("nmcli", "connection", "modify"):
                zones[command[3]] = command[5]
            return ""
        with (mock.patch.object(phone, "nm", return_value=[(name, name, "802-11-wireless", "wlan0") for name in zones]),
              mock.patch.object(phone, "run", side_effect=run), mock.patch.object(phone, "owner_agrees")):
            here = phone.networks()
            phone.turn(True, here)
        return here, zones

    def test_a_network_marked_public_stays_closed(self):
        here, zones = self.turn_on({"home": "", "cafe": "public"})
        self.assertEqual([(name, marked) for name, _uuid, _chosen, _router, marked in here], [("home", ""), ("cafe", "public")])
        self.assertEqual(zones, {"home": "valcon-phone", "cafe": "public"})

    def test_a_chosen_network_is_not_marked(self):
        here, zones = self.turn_on({"home": "valcon-phone", "work": ""})
        self.assertEqual([(chosen, marked) for _name, _uuid, chosen, _router, marked in here], [(True, ""), (False, "")])
        self.assertEqual(zones, {"home": "valcon-phone", "work": ""})

    def test_its_own_switch_asks_first(self):
        page, switch, done = mock.Mock(), mock.Mock(), []
        page.do.side_effect = lambda change: done.append(change)
        page.sure.return_value = False
        phone.Phone.allow_here(page, "cafe", "cafe", True, False, "public", switch)
        self.assertIn("public", page.sure.call_args.args[1])
        switch.show_value.assert_called_once_with(False)
        self.assertEqual(done, [])
        page.sure.return_value = True
        phone.Phone.allow_here(page, "cafe", "cafe", True, False, "public", switch)
        phone.Phone.allow_here(page, "home", "home", True, False, "", switch)
        self.assertEqual((len(done), page.sure.call_count), (2, 2))


class Name(unittest.TestCase):
    """The computer's new name gets its address, or sudo would look for it on the network."""

    def rename(self, hosts, name="falcon-2"):
        with mock.patch.dict(os.environ):   # the program empties its environment
            admin = runpy.run_path(str(PROGRAM / "admin"))
        file = pathlib.Path(home.name, "hosts")
        file.write_text(hosts)
        run = mock.Mock()
        with mock.patch.dict(admin["rename"].__globals__, HOSTS=file, run=run), mock.patch.object(os, "uname", return_value=mock.Mock(nodename="valcon")):
            admin["rename"](name)
        run.assert_called_once_with("hostnamectl", "set-hostname", name)
        return file.read_text()

    def test_the_old_name_goes_and_the_rest_stays(self):
        self.assertEqual(self.rename("127.0.0.1 localhost\n127.0.1.1 valcon.lan valcon nas\n10.0.0.5 target\n"),
                         "127.0.0.1 localhost\n127.0.1.1 falcon-2 nas\n10.0.0.5 target\n")

    def test_without_a_line_for_it(self):
        self.assertEqual(self.rename("127.0.0.1 localhost\n"), "127.0.0.1 localhost\n127.0.1.1 falcon-2\n")

    def test_names_that_are_refused(self):
        for name in ("", "-x", "x-", "Big", "a b", "a\nb", "x" * 64, "ü"):
            with self.assertRaises(SystemExit, msg=name):
                self.rename("", name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
