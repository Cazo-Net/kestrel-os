"""Speakers, microphones and the volume of each program, through PipeWire."""
import json
import pathlib

import fixes
from system import read_bool, run, write
from widgets import Choice, Page, Row, Slider, Switch, button

TEST = pathlib.Path("/usr/share/sounds/freedesktop/stereo/audio-test-signal.oga")
CLEAR = pathlib.Path("/usr/lib/valcon-settings/clear-voice.conf")
CLEAR_ON = pathlib.Path.home() / ".config/pipewire/filter-chain.conf.d/valcon-clear-voice.conf"
CHIME = pathlib.Path("/usr/share/sounds/freedesktop/stereo/complete.oga")


def listed(kind):
    return json.loads(run("pactl", "-f", "json", "list", kind) or "[]")


def percent(thing):
    levels = [int(channel["value_percent"].strip("% ")) for channel in thing["volume"].values()]
    return max(levels, default=0)


def set_clear(on):
    CLEAR_ON.unlink(missing_ok=True)
    if on:
        CLEAR_ON.parent.mkdir(parents=True, exist_ok=True)
        CLEAR_ON.symlink_to(CLEAR)
        run("systemctl", "--user", "enable", "filter-chain.service")
    run("systemctl", "--user", "restart", "filter-chain.service")


class Sound(Page):
    name, title, icon, again = "sound", "Sound", "audio-volume-high-symbolic", 3
    also = ("audio", "volume", "microphone")
    note = "Speakers, microphones and the volume of each program."
    words = "audio volume speaker microphone mute music mixer"
    fix = ("No sound?", "silent quiet speakers headphones", fixes.sound)
    more = (("kcm_pulseaudio", "Channels, balance and device details"), ("kcm_soundtheme", "Notification sounds"))

    def build(self):
        out = self.card("Output")
        self.out = self.side(out, "sink", "Speakers", "headphones hdmi output device")
        self.test = out.row("Test the speakers", "", button("Play a sound", lambda: self.do(
            lambda: run("pw-play", TEST if TEST.exists() else CHIME, timeout=30))))
        self.profile = out.row("Mode", "How the device is used, such as stereo or surround.", Choice(), words="profile surround hdmi", advanced=True)
        self.profile.control.chosen.connect(lambda v: self.do(lambda: run("pactl", "set-card-profile", self.sound_card, v)))
        self.loud = out.row("Allow more than 100 %", "Louder, but it can distort.", Switch(), words="boost amplify", advanced=True)
        self.loud.control.chosen.connect(lambda on: self.do(lambda: write("plasmaparc", "General", "RaiseMaximumVolume", on)))
        into = self.card("Input")
        self.into = self.side(into, "source", "Microphone", "input device recording")
        self.clear = into.row("Clear voice", "Takes noise and echo out of your voice, in calls, games and recordings.", Switch(),
                              words="noise suppression cancelling echo background fan keyboard krisp rtx broadcast discord call meeting")
        self.clear.control.chosen.connect(lambda on: self.do(lambda: set_clear(on)))
        self.programs = self.card("Programs")
        other = self.card("System")
        self.events = other.row("Notification sounds", "", Switch(), words="event beep")
        self.events.control.chosen.connect(lambda on: self.do(lambda: write("kdeglobals", "Sounds", "Enable", on)))
        self.keys = other.row("Click when the volume changes", "", Switch(), words="feedback", advanced=True)
        self.keys.control.chosen.connect(lambda on: self.do(lambda: write("plasmaparc", "General", "AudioFeedback", on)))
        self.shown = None

    def side(self, card, kind, title, words):
        device = card.row(title, "", Choice(), words=words)
        volume = card.row("Volume" if kind == "sink" else "Microphone volume", "", Slider())
        mute = card.row("Mute" if kind == "sink" else "Mute the microphone", "", Switch())
        device.control.chosen.connect(lambda name: self.do(lambda: run("pactl", f"set-default-{kind}", name)))
        volume.control.chosen.connect(lambda n: self.do(lambda: run("pactl", f"set-{kind}-volume", f"@DEFAULT_{kind.upper()}@", f"{n}%")))
        mute.control.chosen.connect(lambda on: self.do(lambda: run("pactl", f"set-{kind}-mute", f"@DEFAULT_{kind.upper()}@", int(on))))
        return device, volume, mute

    def load(self):
        info = json.loads(run("pactl", "-f", "json", "info"))
        return {"sink": ([s for s in listed("sinks") if s["name"] != "auto_null"], info.get("default_sink_name")),
                "source": ([s for s in listed("sources") if not s["name"].endswith(".monitor") and s["name"] != "valcon-clear-voice"], info.get("default_source_name")),
                "programs": listed("sink-inputs"), "cards": listed("cards"),
                "clear": CLEAR_ON.exists(), "loud": read_bool("plasmaparc", "General", "RaiseMaximumVolume"),
                "events": read_bool("kdeglobals", "Sounds", "Enable", default=True),
                "keys": read_bool("plasmaparc", "General", "AudioFeedback", default=True)}

    def show_state(self, state):
        for rows, kind, none in ((self.out, "sink", "No speakers or headphones found."), (self.into, "source", "No microphone found.")):
            device, volume, mute = rows
            things, name = state[kind]
            now = next((thing for thing in things if thing["name"] == name), None)
            device.control.set_options((thing["name"], thing["description"]) for thing in things)
            device.control.show_value(name if now else None)
            device.control.setVisible(bool(things))
            device.set_note("" if things else none)
            volume.set_available(now)
            mute.set_available(now)
            if now:
                volume.control.bar.setMaximum(150 if kind == "sink" and state["loud"] else 100)
                volume.control.show_value(percent(now))
                mute.control.show_value(now["mute"])
        sink = next((s for s in state["sink"][0] if s["name"] == state["sink"][1]), None)
        self.test.set_available(sink)
        owner = next((c for c in state["cards"] if sink and c["name"] == sink["properties"].get("device.name")), None)
        self.profile.set_available(owner)
        if owner:
            self.sound_card = owner["name"]
            self.profile.control.set_options((name, p["description"]) for name, p in owner["profiles"].items()
                                             if p.get("available", True) or name == owner["active_profile"])
            self.profile.control.show_value(owner["active_profile"])
        self.clear.set_available(state["source"][0])
        self.clear.control.show_value(state["clear"])
        self.loud.control.show_value(state["loud"])
        self.events.control.show_value(state["events"])
        self.keys.control.show_value(state["keys"])
        names = [(p["index"], p["properties"].get("application.name") or p["properties"].get("media.name", "Program")) for p in state["programs"]]
        if names != self.shown:
            self.shown = names
            self.programs.replace_rows([self.program_row(*each) for each in names])
        for row, program in zip(self.programs.rows, state["programs"]):
            row.control.show_value(percent(program))

    def program_row(self, index, name):
        slider = Slider()
        slider.chosen.connect(lambda n: self.do(lambda: run("pactl", "set-sink-input-volume", index, f"{n}%")))
        return Row(name, "", slider, icon="volume")
