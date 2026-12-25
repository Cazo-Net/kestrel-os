"""The phone link: KDE Connect, only in the networks that the user chose. The service phone-link starts and stops it."""
import pathlib

import cables
from PySide6.QtWidgets import QFileDialog

from pages.network import nm
from system import Failed, call, get_all, has, open_app, owner_agrees, run
from widgets import Page, Row, Switch, button

UNIT = "valcon-phone.service"
ZONE = "valcon-phone"
KDE = "org.kde.kdeconnect"
PATH = "/modules/kdeconnect"
STRICT = pathlib.Path("/run/valcon-security/firewall")
ICONS = {"phone": "smartphone", "tablet": "tablet", "laptop": "computer-laptop", "tv": "video-television"}
NOT_PAIRED, ASKED, ASKS, PAIRED = range(4)
# What a phone may do only when the user allows it. phone-link turns these off for a new phone.
EXTRAS = (("clipboard", "Shared clipboard", "What you copy on one is ready to paste on the other. Passwords too."),
          ("mousepad", "Phone as touchpad and keyboard", "Whoever holds the phone can use this computer."),
          ("sendnotifications", "Show this computer's notifications on the phone", ""))


def networks():
    """[(name, uuid, chosen, router, marked)] of the Wi-Fi and cable networks that this computer is in. Wi-Fi has the
    router False. "marked" is the firewall zone that the user gave the network elsewhere, such as "public", or ""."""
    found = []
    for name, uuid, kind, device in nm("-f", "NAME,UUID,TYPE,DEVICE", "connection", "show", "--active"):
        if kind in ("802-11-wireless", "802-3-ethernet"):
            zone = run("nmcli", "-g", "connection.zone", "connection", "show", uuid)
            router = kind == "802-3-ethernet" and cables.router(device)
            found.append((name, uuid, zone == ZONE and (router is False or router in cables.chosen().get(uuid, ())), router,
                          "" if zone == ZONE else zone))
    return found


def choose(uuid, on, router=False):
    """The firewall zone stays with the network, and opens the phone link's ports on it alone. All cable networks
    share one connection, so for those the router is remembered too."""
    if on and router is not False and not router:
        raise Failed("This network has no router that answers, so Valcon could not recognize it again.")
    left = router is not False and not on and cables.choose(uuid, router, False)
    run("nmcli", "connection", "modify", uuid, "connection.zone", ZONE if on or left else "")
    if on and router:       # last, because the user can refuse the question for a password before it
        cables.choose(uuid, router, True)


def turn(on, here):
    if on:
        owner_agrees()
        if not any(chosen for _name, _uuid, chosen, _router, _marked in here):
            for _name, uuid, _chosen, router, marked in here:
                # A network that has a firewall zone of its own, such as "public", is opened only by its own switch.
                if not marked and (router is False or router):
                    choose(uuid, True, router)
        run("systemctl", "--user", "enable", "--now", UNIT)
        return
    run("systemctl", "--user", "disable", "--now", UNIT)
    for uuid in run("nmcli", "-g", "UUID", "connection", "show").split():
        if run("nmcli", "-g", "connection.zone", "connection", "show", uuid, check=False) == ZONE:
            choose(uuid, False)
    cables.FILE.unlink(missing_ok=True)


def device(phone, method, *args):
    return call(KDE, f"{PATH}/devices/{phone}", KDE + ".device", method, *args)


def phones():
    """The phones that are near or paired, or None while the link is not running."""
    try:
        known = call(KDE, PATH, KDE + ".daemon", "devices", "bb", "false", "false")
    except Failed:
        return None
    found = []
    for phone in known:
        path = f"{PATH}/devices/{phone}"
        try:
            here = {"id": phone, "battery": -1, "extras": {}, **get_all(KDE, path, KDE + ".device")}
        except Failed:
            continue    # it left in this moment
        if here["pairState"] == PAIRED:
            here["extras"] = {name: device(phone, "isPluginEnabled", "s", f"kdeconnect_{name}") for name, _title, _note in EXTRAS}
            if here["isReachable"]:
                try:
                    here["battery"] = get_all(KDE, path + "/battery", KDE + ".device.battery").get("charge", -1)
                except Failed:
                    pass    # not every device tells
        if here["isReachable"] or here["pairState"] == PAIRED:
            found.append(here)
    return sorted(found, key=lambda p: (p["pairState"] != PAIRED, not p["isReachable"], p["name"].lower()))


def allow_here(uuid, on, router):
    if on:
        owner_agrees()
    choose(uuid, on, router)


class Phone(Page):
    name, title, icon, again = "phone", "Phone", "smartphone-symbolic", 2
    also = ("phone-link", "kdeconnect")
    words = "android iphone kde connect files notifications sms link mobile"
    more = (("kcm_kdeconnect", "Everything a phone may do"),)

    def build(self):
        card = self.card()
        self.link = card.row("Phone link", "", Switch())
        self.link.control.chosen.connect(lambda on: self.do(lambda: turn(on, networks())))
        self.places = self.card("Where it works")
        self.phones = self.card("Phones")
        self.shown = None

    def load(self):
        if not has("kdeconnectd"):
            return None
        on = run("systemctl", "--user", "is-enabled", UNIT, check=False) == "enabled"
        return {"on": on, "failed": on and run("systemctl", "--user", "is-active", UNIT, check=False) == "failed", "strict": STRICT.exists(),
                "here": networks(), "phones": phones() if on else None}

    def show_state(self, state):
        on, strict, here = state["on"], state["strict"], state["here"]
        chosen = [name for name, _uuid, chosen, _router, _marked in here if chosen]
        self.link.control.show_value(on)
        self.link.control.setEnabled(on or not strict)
        self.link.set_note("Closed while security mode is on." if strict else
                           "Send files both ways, and see your phone's notifications here." if not on else
                           "KDE Connect ended again and again, so it was stopped. Turn the link off and on to try again." if state["failed"] else
                           f"On in {' and '.join(chosen)}." if chosen else "Waiting for a network that you allow.")
        live = on and not strict
        if (live, state) == self.shown:
            return
        self.shown = live, state
        rows = []
        for name, uuid, used, router, marked in here if live else ():
            switch = Switch(name)
            switch.show_value(used)
            switch.chosen.connect(lambda on, n=name, u=uuid, r=router, m=marked, s=switch: self.allow_here(n, u, on, r, m, s))
            rows.append(Row(name, "Phones and computers in this network can find this one." if used else
                            f"The link is closed here, because this network has the firewall zone “{marked}”." if marked else
                            "The link is closed here. Allow it at home, not in a café or at a client.", switch))
        self.places.replace_rows(rows)
        self.places.set_available(rows)
        near = state["phones"]
        rows = [row for phone in near or () for row in self.phone_rows(phone)]
        if near is not None:
            rows.append(Row("Add a phone", "Install KDE Connect on it, from Google Play, F-Droid or the App Store. Join the same network and open it. It then shows up here."))
        self.phones.replace_rows(rows)
        self.phones.set_available(live and rows)

    def phone_rows(self, phone):
        number, state, near = phone["id"], phone["pairState"], phone["isReachable"]
        ask = lambda method: lambda: self.do(lambda: device(number, method))    # noqa: E731
        buttons, code = [], phone.get("verificationKey", "")
        if state == PAIRED:
            note = "Not here now" if not near else f"Connected, {phone['battery']} % battery" if phone["battery"] >= 0 else "Connected"
            if near:
                buttons.append(button("Send files", lambda: self.send(number)))
                if phone["type"] == "phone":
                    buttons.append(button("Messages", lambda: self.do(lambda: open_app("kdeconnect-sms", "--device", number))))
            buttons.append(button("Remove", ask("unpair")))
        elif state == ASKS:
            note = f"Wants to connect. Accept only if the phone shows the same code: {code}"
            buttons += [button("Accept", ask("acceptPairing"), main=True), button("Refuse", ask("cancelPairing"))]
        elif state == ASKED:
            note = f"Accept on the phone. It must show the same code: {code}"
            buttons.append(button("Cancel", ask("cancelPairing")))
        else:
            note = "Not connected"
            buttons.append(button("Connect", ask("requestPairing")))
        row = Row(phone["name"], note, buttons[-1], icon=ICONS.get(phone["type"], "computer"))
        for extra in buttons[:-1]:
            row.line.insertWidget(row.line.count() - 1, extra)
        yield row
        for name, title, warning in EXTRAS if state == PAIRED else ():
            switch = Switch(title)
            switch.show_value(phone["extras"][name])
            switch.chosen.connect(lambda on, n=name: self.do(lambda: self.allow(number, n, on)))
            yield Row(title, warning, switch, advanced=True)

    def allow_here(self, name, uuid, on, router, marked, switch):
        if on and marked and not self.sure(f"Open the phone link in {name}?", f"This network has the firewall zone “{marked}”. "
                                           "The phone link takes it out of that zone, and every phone and computer in this network "
                                           "can then find this computer and ask to connect.", "Open it here"):
            switch.show_value(False)
            return
        self.do(lambda: allow_here(uuid, on, router))

    @staticmethod
    def allow(phone, name, on):
        if on and name != "sendnotifications":
            owner_agrees()
        device(phone, "setPluginEnabled", "sb", f"kdeconnect_{name}", str(on).lower())

    def send(self, phone):
        files, _kind = QFileDialog.getOpenFileUrls(self, "Send files to the phone")
        if files:
            self.do(lambda: call(KDE, f"{PATH}/devices/{phone}/share", KDE + ".device.share", "shareUrls", "as", len(files),
                                 *(f.toString(f.ComponentFormattingOption.FullyEncoded) for f in files)))
