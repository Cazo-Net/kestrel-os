"""Bluetooth, through BlueZ. Pairing is done by KDE's own assistant."""
import pathlib

import fixes
from system import Failed, call, open_app, put, run
from widgets import Page, Row, Switch, button

RFKILL = "/usr/sbin/rfkill"
RADIOS = pathlib.Path("/sys/class/rfkill")
KINDS = {"audio-headset": "Headset", "audio-headphones": "Headphones", "audio-card": "Speaker", "input-keyboard": "Keyboard",
         "input-mouse": "Mouse", "input-tablet": "Tablet", "input-gaming": "Game controller", "phone": "Phone", "computer": "Computer"}


def blocked():
    """A switch in the computer turns Bluetooth off. ThinkPads and others then take the adapter away until it is on again."""
    try:
        return any((radio / "type").read_text().strip() == "bluetooth" and (radio / "soft").read_text().strip() == "1"
                   for radio in RADIOS.glob("*"))
    except OSError:   # one went away just now
        return False


def look():
    """(adapter or None, [paired devices])"""
    if not pathlib.Path("/sys/class/bluetooth").is_dir():
        return None, []   # without an adapter BlueZ does not start, and asking it takes 25 seconds
    objects = call("org.bluez", "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", system=True)
    adapter, found = None, []
    for path, parts in sorted(objects.items()):
        if "org.bluez.Adapter1" in parts and not adapter:
            adapter = {"path": path, **parts["org.bluez.Adapter1"]}
        if parts.get("org.bluez.Device1", {}).get("Paired"):
            found.append({"path": path, "battery": parts.get("org.bluez.Battery1", {}).get("Percentage"), **parts["org.bluez.Device1"]})
    return adapter, found


def turn(on):
    if on:
        run(RFKILL, "unblock", "bluetooth", check=False)
    adapter = fixes.wait_for(lambda: look()[0], 10 if on else 0)
    if not adapter:
        raise Failed("The Bluetooth adapter did not answer. Try the button below that repairs Bluetooth.")
    put("org.bluez", adapter["path"], "org.bluez.Adapter1", "Powered", "b", on, system=True)


def join(path, name, on):
    try:
        call("org.bluez", path, "org.bluez.Device1", "Connect" if on else "Disconnect", system=True)
    except Failed as why:   # BlueZ only says "br-connection-page-timeout" and the like
        raise Failed(f"{name} did not answer. Turn it on, bring it closer and try again. ({why})" if on else str(why)) from None


class Bluetooth(Page):
    name, title, icon = "bluetooth", "Bluetooth", "network-bluetooth-symbolic"
    note = "Headphones, keyboards, mice and phones."
    words = "wireless headphones headset pair device"
    fix = ("Bluetooth does not work?", "headphones lost connection", fixes.bluetooth)
    more = (("kcm_bluetooth", "All Bluetooth options"),)

    def build(self):
        card = self.card()
        self.power = card.row("Bluetooth", "", Switch())
        self.power.control.chosen.connect(lambda on: self.do(lambda: turn(on)))
        self.add = card.row("New device", "Put the device in pairing mode first.",
                            button("Add device", lambda: self.do(lambda: open_app("bluedevil-wizard"))), words="pair connect")
        self.seen = card.row("Visible to others", "Lets new devices find this computer. Off is safer.", Switch(),
                             words="discoverable", advanced=True)
        self.seen.control.chosen.connect(lambda on: self.do(
            lambda: put("org.bluez", self.adapter, "org.bluez.Adapter1", "Discoverable", "b", on, system=True)))
        self.devices = self.card("Your devices")
        self.shown = None

    def load(self):
        if run("systemctl", "is-active", "bluetooth.service", check=False) != "active":
            stopped = run("systemctl", "is-enabled", "bluetooth.service", check=False) in ("masked", "masked-runtime")
            return None, [], stopped, blocked()
        return (*look(), False, blocked())

    def show_state(self, state):
        adapter, found, stopped, off = state
        self.power.control.setEnabled(bool(adapter or off and not stopped))
        on = bool(adapter and adapter.get("Powered"))
        self.power.control.show_value(on)
        self.power.set_note("On" if on else "Off" if adapter else "Turned off by security mode" if stopped else "Off" if off else
                            "This computer has no Bluetooth, or its driver is missing.")
        self.add.set_available(on)
        self.seen.set_available(on)
        self.devices.set_available(on)
        if adapter:
            self.adapter = adapter["path"]
            self.seen.control.show_value(adapter.get("Discoverable"))
        look_now = [(d["path"], d.get("Alias"), d.get("Connected"), d["battery"]) for d in found]
        if look_now != self.shown:
            self.shown = look_now
            self.devices.replace_rows([self.device_row(d) for d in found])

    def device_row(self, device):
        path, joined = device["path"], device.get("Connected")
        parts = [KINDS.get(device.get("Icon"), ""), "Connected" if joined else "Not connected",
                 f"{device['battery']} % battery" if device["battery"] is not None else ""]
        name = device.get("Alias") or device.get("Address", "")
        row = Row(name, ", ".join(p for p in parts if p), button(
            "Disconnect" if joined else "Connect",
            lambda: self.do(lambda: join(path, name, not joined), wait="" if joined else f"Connecting to {name}…")),
            icon=device.get("Icon", "preferences-system-bluetooth"))
        row.line.insertWidget(row.line.count() - 1, button("Remove", lambda: self.do(
            lambda: call("org.bluez", self.adapter, "org.bluez.Adapter1", "RemoveDevice", "o", path, system=True))))
        return row
