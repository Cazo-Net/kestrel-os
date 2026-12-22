"""The first page: what people change most, and how the computer is doing."""
from concurrent.futures import ThreadPoolExecutor

from system import Failed, run
from widgets import Page, Slider, Switch, button, in_background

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
    name, title, icon = "overview", "Home", "go-home-symbolic"
    note = ""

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

    def showEvent(self, event):
        super().showEvent(event)
        in_background(waiting, self.show_updates)   # apt needs seconds, so nothing waits for it

    def show_updates(self, found, error):
        self.states["updates"].set_note(str(error) if error else f"{len(found)} waiting" if found else "Nothing waiting")

    def load(self):
        def adapter():
            try:
                return bluetooth()[0]
            except Failed:
                return None

        def wireless():
            on = wifi_on()
            return on, next((n["name"] for n in networks() if n["used"]), "") if on else ""
        asks = {"adapters": devices, "wireless": wireless, "adapter": adapter, "volume": volume, "lights": lights, "night": night, "quiet": quiet_until,
                "power": battery, "security": firewall}
        with ThreadPoolExecutor(len(asks)) as pool:
            started = {name: pool.submit(ask) for name, ask in asks.items()}
            state = {name: answer.result() for name, answer in started.items()}
        there = any(d["kind"] == "wifi" for d in state["adapters"])
        return state | {
            "wifi": state["wireless"][0] if there else None, "joined": state["wireless"][1],
            "blue": state["adapter"] and bool(state["adapter"].get("Powered")), "night": state["night"]["mode"] != "off", "quiet": state["quiet"] is not None,
            "network": ", ".join(d["connection"] for d in state["adapters"] if d["state"] == "connected") or "Not connected"}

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
