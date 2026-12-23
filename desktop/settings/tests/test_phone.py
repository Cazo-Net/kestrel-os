#!/usr/bin/env python3
"""The phone link with a second KDE Connect in the place of a phone, on a small network of its own.

Needs a Debian 13 with the packages that settings/kdeconnect/build.sh makes, dbus-run-session, iproute2
and python3-gi, and no screen. It starts itself again in its own network, so nothing leaves this computer.
"""
import importlib.machinery
import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest

HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings/phone-link"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings/phone-link")
DEVICE = "org.kde.kdeconnect.device"
# KDE Connect waits for a program that shows notifications before it goes on.
NOTIFIER = """
from gi.repository import Gio, GLib
part = lambda name, takes, gives: f'<method name="{name}">' + "".join(f'<arg type="{t}"/>' for t in takes) + "".join(
    f'<arg type="{t}" direction="out"/>' for t in gives) + "</method>"
answers = {"Notify": GLib.Variant("(u)", (1,)), "GetCapabilities": GLib.Variant("(as)", (["body"],)),
           "GetServerInformation": GLib.Variant("(ssss)", ("t", "t", "1", "1.2")), "CloseNotification": None}
node = Gio.DBusNodeInfo.new_for_xml('<node><interface name="org.freedesktop.Notifications">' + part("Notify", ["s", "u", "s", "s", "s", "as", "a{sv}", "i"], "u")
    + part("GetCapabilities", "", ["as"]) + part("GetServerInformation", "", "ssss") + part("CloseNotification", "u", "") + "</interface></node>")
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
bus.register_object("/org/freedesktop/Notifications", node.interfaces[0], lambda *a: a[6].return_value(answers[a[4]]), None, None)
Gio.bus_own_name_on_connection(bus, "org.freedesktop.Notifications", 0, None, None)
GLib.MainLoop().run()
"""


def phone_link(switch):
    """The program itself, with a file in the place of "is this a chosen network?"."""
    loader = importlib.machinery.SourceFileLoader("phone_link", str(PROGRAM))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("phone_link", loader))
    loader.exec_module(module)
    link = module.Link(lambda: os.path.exists(switch))
    module.GLib.timeout_add(300, lambda: link.look_soon() or True)
    link.run()


class Side:
    """One of the two devices: a session of its own, in the network of process number."""

    def __init__(self, folder, number, command):
        self.home = folder
        (folder / "run").mkdir(parents=True, mode=0o700)
        self.environment = {"HOME": str(folder), "PATH": "/usr/bin:/bin:/usr/sbin", "LANG": "C.UTF-8", "QT_QPA_PLATFORM": "offscreen",
                            "XDG_RUNTIME_DIR": str(folder / "run"), "DBUS_SESSION_BUS_ADDRESS": f"unix:path={folder}/run/bus"}
        self.enter = ["nsenter", "-n", "-t", str(number)]
        # as in Valcon, nothing but the phone link itself starts KDE Connect
        (folder / "bus.conf").write_text(f"""<busconfig><type>session</type><listen>unix:path={folder}/run/bus</listen>
            <policy context="default"><allow send_destination="*"/><allow receive_sender="*"/><allow own="*"/></policy></busconfig>""")
        self.running = [self.start("dbus-daemon", "--nofork", f"--config-file={folder}/bus.conf")]
        wait(lambda: (folder / "run/bus").exists())
        self.running += [self.start(sys.executable, "-c", NOTIFIER), self.start(*command)]

    def start(self, *command):
        with (self.home / "log").open("a") as log:
            return subprocess.Popen([*self.enter, *command], env=self.environment, stderr=log)

    def ask(self, *command):
        return subprocess.run([*self.enter, *command], env=self.environment, capture_output=True, text=True).stdout.strip()

    def other(self):
        return self.ask("kdeconnect-cli", "--list-devices", "--id-only")

    def device(self, method, *args):
        return self.ask("busctl", "--user", "call", "org.kde.kdeconnect", f"/modules/kdeconnect/devices/{self.other()}", DEVICE, method, *args)

    def listens(self):
        return ":1716 " in self.ask("ss", "-Hlntu")

    def stop(self):
        for p in reversed(self.running):
            p.terminate()
            p.wait()


def wait(what, seconds=15):
    end = time.monotonic() + seconds
    while not (found := what()):
        if time.monotonic() > end:
            raise AssertionError("it did not happen in time")
        time.sleep(.1)
    return found


class PhoneLink(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        folder = pathlib.Path(d.name)
        far = subprocess.Popen(["unshare", "-n", "sleep", "1000"])
        self.addCleanup(far.wait)
        self.addCleanup(far.kill)
        wait(lambda: os.readlink(f"/proc/{far.pid}/ns/net") != os.readlink("/proc/self/ns/net"))
        subprocess.run(f"""ip link set lo up; ip link add near type veth peer name far netns {far.pid}; ip addr add 192.0.2.2/24 brd + dev near; ip link set near up; ip route add default dev near
            nsenter -n -t {far.pid} sh -c 'ip link set lo up; ip addr add 192.0.2.3/24 brd + dev far; ip link set far up; ip route add default dev far'""", shell=True, check=True)
        self.addCleanup(subprocess.run, ["ip", "link", "del", "near"])
        self.switch = folder / "chosen network"
        self.here = Side(folder / "here", os.getpid(), [sys.executable, __file__, "--link", self.switch])
        self.addCleanup(self.here.stop)
        self.switch.touch()
        wait(self.here.listens)
        self.phone = Side(folder / "phone", far.pid, ["kdeconnectd"])
        self.addCleanup(self.phone.stop)
        wait(lambda: self.here.other() and self.phone.other())

    def pair(self, asks, accepts):
        asks.device("requestPairing")
        wait(lambda: accepts.device("isPairRequestedByPeer") == "b true", 5)
        self.assertEqual(asks.device("verificationKey"), accepts.device("verificationKey"))
        accepts.device("acceptPairing")
        wait(lambda: asks.device("isPaired") == accepts.device("isPaired") == "b true", 5)

    def test_from_here(self):
        for plugin in ("clipboard", "lockdevice", "mousepad", "runcommand", "sendnotifications"):
            self.assertEqual(self.here.device("isPluginEnabled", "s", f"kdeconnect_{plugin}"), "b false", plugin)
        self.pair(self.here, self.phone)
        self.assertNotIn("lockdevice", self.here.device("loadedPlugins"))
        self.assertIn("share", self.here.device("loadedPlugins"))
        file = self.here.home / "a file.txt"
        file.write_text("from here")
        self.here.ask("kdeconnect-cli", "-d", self.here.other(), "--share", str(file))
        wait(lambda: any(f.read_text() == "from here" for f in self.phone.home.rglob("a file.txt")))
        self.here.device("setPluginEnabled", "sb", "kdeconnect_clipboard", "true")
        self.here.device("unpair")
        wait(lambda: self.phone.device("isPaired") == "b false")
        wait(lambda: self.here.device("isPluginEnabled", "s", "kdeconnect_clipboard") == "b false")

    def test_from_the_phone(self):
        self.pair(self.phone, self.here)
        file = self.phone.home / "photo.txt"
        file.write_text("from the phone")
        self.phone.ask("kdeconnect-cli", "-d", self.phone.other(), "--share", str(file))
        wait(lambda: any(f.read_text() == "from the phone" for f in self.here.home.rglob("photo.txt")))
        self.switch.unlink()        # another network
        wait(lambda: not self.here.listens())
        self.assertIn("BluetoothLinkProvider", (self.here.home / ".config/kdeconnect/config").read_text())
        self.switch.touch()         # home again: the phone is still known
        wait(lambda: self.here.other() and self.here.device("isPaired") == "b true", 30)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--link"]:
        phone_link(sys.argv[2])
    elif os.environ.get("PHONE_TEST") != "inside":
        os.environ["PHONE_TEST"] = "inside"
        os.execvp("unshare", ["unshare", "--user", "--map-root-user", "--net", sys.executable, *sys.argv])
    else:
        unittest.main()
