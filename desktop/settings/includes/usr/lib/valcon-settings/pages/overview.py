"""The first page: what people change most, and how the computer is doing."""
from system import Failed, run
from widgets import Page, Slider, Switch, button

from pages.bluetooth import look as bluetooth, turn
from pages.display import lights, night, set_light, set_night
from pages.network import devices, networks, set_wifi, wifi_on
from pages.notifications import quiet_until, set_quiet
from pages.power import battery
from pages.security import firewall
from pages.updates import waiting


def volume():
    try:
        said = run("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
    except Failed:
        return None
    return round(float(said.split()[1]) * 100), "MUTED" in said


class Overview(Page):
    name, title, icon = "overview", "Overview", "go-home-symbolic"
    note = "The settings people change most. Everything else is in the list, or type what you need."

    def build(self):
        card = self.card("Quick settings")
        self.wifi = card.row("Wi-Fi", "", Switch())
        self.wifi.control.chosen.connect(lambda on: self.do(lambda: set_wifi(on)))
        self.blue = card.row("Bluetooth", "", Switch())
        self.blue.control.chosen.connect(lambda on: self.do(lambda: turn(on)))
        self.sound = card.row("Volume", "", Slider())
        self.sound.control.chosen.connect(lambda n: self.do(lambda: run("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{n}%")))
        self.light = card.row("Brightness", "", Slider(5, 100))
        self.light.control.chosen.connect(lambda n: self.do(lambda: [set_light(each[0], n) for each in lights()]))
        self.night = card.row("Night light", "", Switch())
        self.night.control.chosen.connect(lambda on: self.do(lambda: set_night("Constant" if on else "off")))
        self.quiet = card.row("Do not disturb", "", Switch())
        self.quiet.control.chosen.connect(lambda on: self.do(lambda: set_quiet("on" if on else "off")))
        card = self.card("This computer")
        self.states = {}
        for page, title in (("network", "Network"), ("power", "Battery"), ("security", "Firewall"), ("updates", "Updates")):
            self.states[page] = card.row(title, "", button("Open", lambda p=page: self.window_.open(p)))

    def load(self):
        adapters = devices()
        wireless = any(d["kind"] == "wifi" for d in adapters)
        try:
            adapter = bluetooth()[0]
        except Failed:
            adapter = None
        state = {"wifi": wifi_on() if wireless else None, "blue": adapter and bool(adapter.get("Powered")), "volume": volume(),
                 "lights": lights(), "night": night()["mode"] != "off", "quiet": quiet_until() is not None,
                 "network": ", ".join(d["connection"] for d in adapters if d["state"] == "connected") or "Not connected",
                 "power": battery(), "security": firewall(), "updates": len(waiting())}
        state["joined"] = next((n["name"] for n in networks() if n["used"]), "") if state["wifi"] else ""
        return state

    def show_state(self, state):
        self.wifi.set_available(state["wifi"] is not None)
        self.wifi.control.show_value(state["wifi"])
        self.wifi.set_note(state["joined"])
        self.blue.set_available(state["blue"] is not None)
        self.blue.control.show_value(state["blue"])
        self.sound.set_available(state["volume"])
        if state["volume"]:
            self.sound.control.show_value(state["volume"][0])
            self.sound.set_note("Muted" if state["volume"][1] else "")
        self.light.set_available(state["lights"])
        if state["lights"]:
            self.light.control.show_value(state["lights"][0][2])
        self.night.control.show_value(state["night"])
        self.quiet.control.show_value(state["quiet"])
        self.states["network"].set_note(state["network"])
        self.states["power"].set_available(state["power"])
        if state["power"]:
            self.states["power"].set_note(f"{state['power'][0]} %")
        self.states["security"].set_note("On" if state["security"] else "Off: other computers can reach this one")
        self.states["updates"].set_note(f"{state['updates']} waiting" if state["updates"] else "Nothing waiting")
