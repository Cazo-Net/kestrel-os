"""The first page: how the computer is doing, and what people change most."""
import shutil
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout

import surface
from pages.about import computer, first, release
from pages.appearance import desktop, set_theme, theme_pictures
from pages.bluetooth import blocked, look as bluetooth, turn
from pages.display import lights, night, set_light, set_night
from pages.network import devices, networks, set_wifi, wifi_on
from pages.notifications import quiet_until, set_quiet
from pages.power import battery
from pages.security import firewall
from pages.updates import waiting
from system import Failed, run
from widgets import Flow, Page, Pictures, Slider, in_background


def volume():
    try:
        said = run("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
    except Failed:
        return None
    return round(float(said.split()[1]) * 100), "MUTED" in said


class Overview(Page):
    name, title, icon = "overview", "Home", "go-home-symbolic"
    also = ("settings", "system settings", "control panel", "preferences", "options", "configure")
    headless = True     # its large card is the heading

    def build(self):
        self.column.addWidget(self.hero())
        self.tiles = {}
        row = Flow(172)
        for page, icon, title in (("network", "world", "Network"), ("security", "shield-check", "Firewall"),
                                  ("updates", "download", "Updates"), ("power", "battery-2", "Battery"), ("storage", "database", "Disk")):
            self.tiles[page] = surface.Tile(icon, title, lambda p=page: self.window_.open(p))
            row.add(self.tiles[page])
        self.column.addWidget(row)
        self.flow = row

        self.toggles = Flow(200)
        self.wifi = self.toggle("wifi", "Wi-Fi", set_wifi)
        self.blue = self.toggle("bluetooth", "Bluetooth", turn)
        self.night = self.toggle("moon", "Night light", lambda on: set_night("Constant" if on else "off"))
        self.quiet = self.toggle("bell-off", "Do not disturb", lambda on: set_quiet("on" if on else "off"))
        self.column.addWidget(self.toggles)
        self.themes = theme_pictures(desktop().themes(), lambda name: self.do(lambda: set_theme(name)), 128, notes=False)
        self.card("Look", bare=True).add(Pictures("Theme", "", self.themes))
        card = self.card()
        self.sound = card.row("Volume", "", Slider(), icon="volume")
        self.sound.control.chosen.connect(lambda n: self.do(lambda: run("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{n}%")))
        self.light = card.row("Brightness", "", Slider(5, 100), icon="sun")
        self.light.control.chosen.connect(lambda n: self.do(lambda: [set_light(each[0], n) for each in lights()]))

    def toggle(self, icon, title, change):
        tile = surface.Toggle(icon, title)
        tile.chosen.connect(lambda on: self.do(lambda: change(on)))
        self.toggles.add(tile)
        return tile

    def hero(self):
        names = release()
        self.large = surface.Hero("strike")
        tag = surface.Tag("This computer")
        self.headline = surface.words("", 2.45, 650, "loud")
        self.line = surface.words("", 1.05, tone="soft")
        about = dict(computer())
        self.facts = "   ·   ".join(filter(None, (f"Valcon {names.get('VERSION_ID', '')}".strip(), about["Memory"] and about["Memory"] + " of memory",
                                                    about["Running for"] and "on for " + about["Running for"])))
        self.detail = surface.words(self.facts, .9, tone="quiet")
        self.go = surface.Button("Check for updates", lambda: self.next_step(), main=True)
        more = surface.Button("About this computer", lambda: self.window_.open("about"))
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addWidget(self.go)
        buttons.addWidget(more)
        buttons.addStretch(1)
        inside = QVBoxLayout(self.large)
        inside.setContentsMargins(36, 32, 36, 30)
        inside.setSpacing(0)
        inside.addWidget(tag)
        inside.addSpacing(10)
        for label in (self.headline, self.line):
            label.setMaximumWidth(470)
            inside.addWidget(label)
            inside.addSpacing(4)
        inside.addSpacing(4)
        inside.addWidget(self.detail)
        inside.addStretch(1)
        inside.addSpacing(12)
        inside.addLayout(buttons)
        self.updates = None
        self.next_step = lambda: self.window_.open("updates")
        self.judge(None)
        return self.large

    def judge(self, state):
        """The large words: what needs the user first."""
        host = first("/proc/sys/kernel/hostname") or "This computer"
        if state is None:
            words = "One moment.", "Looking at how this computer is doing.", "Check for updates", "updates"
        elif state["security"] is False:
            words = "The firewall is off.", "Other computers on the network can reach this one.", "Turn it on", "security"
        elif self.updates:
            many = len(self.updates)
            words = (f"{many} updates are waiting." if many > 1 else "One update is waiting."), "They repair faults and close security holes.", "See the updates", "updates"
        elif state["network"] == "Not connected":
            words = "You are offline.", "Connect to a network to get updates and new apps.", "Choose a network", "network"
        else:
            words = "Everything is fine.", f"{host} is protected and up to date." if self.updates == [] else f"{host} is protected.", "Check for updates", "updates"
        self.headline.setText(words[0])
        self.line.setText(words[1])
        self.go.setText(words[2])
        self.go.updateGeometry()
        self.next_step = lambda: self.window_.open(words[3])

    def showEvent(self, event):
        super().showEvent(event)
        self.asked = False

    def loaded(self, state, error):
        super().loaded(state, error)
        if not self.asked:
            self.asked = True
            in_background(waiting, self.show_updates)   # apt needs seconds, so it comes last and nothing waits for it

    def show_updates(self, found, error):
        self.updates = None if error else found
        self.tiles["updates"].say("Can't tell" if error else f"{len(found)} waiting" if found else "Nothing waiting", bool(found))
        if error:
            self.tiles["updates"].setToolTip(str(error))
        self.judge(self.state)

    state = None      # nothing is known yet

    def load(self):
        def adapter():
            try:
                return bluetooth()[0] or ({"Powered": False} if blocked() else None)
            except Failed:
                return None

        def wireless():
            on = wifi_on()
            return on, next((n["name"] for n in networks() if n["used"]), "") if on else ""
        asks = {"adapters": devices, "wireless": wireless, "adapter": adapter, "volume": volume, "lights": lights, "night": night, "quiet": quiet_until,
                "power": battery, "security": firewall, "free": free, "theme": lambda: desktop().current_theme()}
        with ThreadPoolExecutor(len(asks)) as pool:
            started = {name: pool.submit(ask) for name, ask in asks.items()}
        state, self.faults = {}, {}
        for name, answer in started.items():    # what can't be read leaves the rest alone
            state[name] = None
            try:
                state[name] = answer.result()
            except Exception as fault:
                self.faults[name] = str(fault)
        there = any(d["kind"] == "wifi" for d in state["adapters"] or ())
        wireless = state["wireless"] or (None, "")
        return state | {
            "wifi": wireless[0] if there else None, "joined": wireless[1],
            "blue": bool(state["adapter"].get("Powered")) if state["adapter"] else None,
            "night": state["night"] and state["night"]["mode"] != "off", "quiet": state["quiet"] is not None,
            "network": None if state["adapters"] is None else
            ", ".join(d["connection"] for d in state["adapters"] if d["state"] == "connected") or "Not connected"}

    def show_state(self, state):
        self.state = state
        self.themes.show_value(state["theme"])
        self.toggles.show_only(self.wifi, state["wifi"] is not None)
        self.wifi.show_value(state["wifi"])
        self.wifi.set_note(state["joined"])
        self.toggles.show_only(self.blue, state["blue"] is not None)
        self.blue.show_value(state["blue"])
        self.sound.set_available(state["volume"])
        if state["volume"]:
            self.sound.control.show_value(state["volume"][0])
            self.sound.set_note("Muted" if state["volume"][1] else "")
        self.light.set_available(state["lights"])
        if state["lights"]:
            self.light.control.show_value(state["lights"][0][2])
        self.night.show_value(state["night"])
        self.quiet.show_value(state["quiet"])
        self.tell("network", "adapters", state["network"], state["network"] == "Not connected")
        self.flow.show_only(self.tiles["power"], bool(state["power"]))
        if state["power"]:
            self.tiles["power"].say(f"{state['power'][0]} %")
        self.tell("security", "security", "On" if state["security"] else "Off", not state["security"])
        self.tell("storage", "free", state["free"])
        self.judge(state)

    def tell(self, tile, part, words, alarm=False):
        """Show what was read on a tile, or that it could not be read, and why."""
        if part in self.faults:
            self.tiles[tile].say("Can't tell")
            self.tiles[tile].setToolTip(self.faults[part])
        else:
            self.tiles[tile].say(words, alarm)


def free():
    """How much room is left where the user's files are."""
    left = shutil.disk_usage("/home").free / 1e9
    return f"{left:.0f} GB free" if left >= 10 else f"{left:.1f} GB free"
