"""What may interrupt you, and how."""
import datetime

from system import read, read_bool, read_int, write
from widgets import Choice, Page, Switch

FILE = "plasmanotifyrc"
FOREVER = datetime.timedelta(days=365)   # what Plasma writes for "until turned off"
PLACES = ((0, "Near the bell"), (1, "Top left"), (2, "Top center"), (3, "Top right"), (4, "Bottom left"), (5, "Bottom center"), (6, "Bottom right"))
NAMES = ("CloseToWidget", "TopLeft", "TopCenter", "TopRight", "BottomLeft", "BottomCenter", "BottomRight")
SPANS = (("off", "Off"), (60, "For 1 hour"), (240, "For 4 hours"), ("morning", "Until tomorrow at 8:00"), ("on", "Until I turn it off"))


def quiet_until():
    """The end of "do not disturb", or None. Plasma keeps it as year,month,day,hour,minute,second."""
    try:
        end = datetime.datetime(*(int(float(part)) for part in read(FILE, "DoNotDisturb", "Until").split(",")[:6]))
    except (ValueError, TypeError, OverflowError):     # nothing there, or no date
        return None
    return end if end > datetime.datetime.now() else None


def set_quiet(span):
    now = datetime.datetime.now().replace(microsecond=0)
    if span == "off":
        end = now - datetime.timedelta(days=1)
    elif span == "on":
        end = now + FOREVER
    elif span == "morning":
        end = (now + datetime.timedelta(days=now.hour >= 8)).replace(hour=8, minute=0, second=0)
    else:
        end = now + datetime.timedelta(minutes=span)
    write(FILE, "DoNotDisturb", "Until", ",".join(str(n) for n in end.timetuple()[:6]))


class Notifications(Page):
    name, title, icon = "notifications", "Notifications", "notifications-symbolic"
    also = ("do-not-disturb", "quiet")
    note = "What may interrupt you, and how."
    words = "alerts messages popup bell quiet focus assist do not disturb"
    more = (("kcm_notifications", "Notifications of each program"),)

    def build(self):
        card = self.card()
        self.quiet = card.row("Do not disturb", "", Choice(SPANS), words="silence mute focus quiet dnd")
        self.quiet.control.chosen.connect(lambda v: self.do(lambda: set_quiet(v)))
        self.share = card.row("Quiet while sharing the screen", "Keeps messages out of presentations and calls.", Switch(), words="presentation meeting", advanced=True)
        self.share.control.chosen.connect(lambda on: self.do(lambda: write(FILE, "DoNotDisturb", "WhenScreenSharing", on)))
        card = self.card("Pop-ups")
        self.place = card.row("Where they appear", "", Choice(PLACES), words="position corner", advanced=True)
        self.place.control.chosen.connect(lambda v: self.do(lambda: write(FILE, "Notifications", "PopupPosition", NAMES[v])))
        self.time = card.row("How long they stay", "", Choice(((3000, "3 seconds"), (5000, "5 seconds"), (10000, "10 seconds"), (20000, "20 seconds"))),
                             words="timeout duration")
        self.time.control.chosen.connect(lambda v: self.do(lambda: write(FILE, "Notifications", "PopupTimeout", v)))
        self.low = card.row("Show unimportant ones too", "", Switch(), words="low priority", advanced=True)
        self.low.control.chosen.connect(lambda on: self.do(lambda: write(FILE, "Notifications", "LowPriorityPopups", on)))
        self.urgent = card.row("Urgent ones may always appear", "Also while do not disturb is on, such as an empty battery.", Switch(),
                               words="critical", advanced=True)
        self.urgent.control.chosen.connect(lambda on: self.do(lambda: write(FILE, "Notifications", "CriticalPopupsInDoNotDisturbMode", on)))

    def load(self):
        place = read(FILE, "Notifications", "PopupPosition", default="CloseToWidget")
        return {"until": quiet_until(), "share": read_bool(FILE, "DoNotDisturb", "WhenScreenSharing", default=True),
                "place": NAMES.index(place) if place in NAMES else 0, "time": read_int(FILE, "Notifications", "PopupTimeout", default=5000),
                "low": read_bool(FILE, "Notifications", "LowPriorityPopups", default=True),
                "urgent": read_bool(FILE, "Notifications", "CriticalPopupsInDoNotDisturbMode", default=True)}

    def show_state(self, state):
        until = state["until"]
        lasting = until and until - datetime.datetime.now() > datetime.timedelta(days=30)
        self.quiet.control.set_options(SPANS)
        self.quiet.control.show_value("off" if not until else "on" if lasting else "until", until and f"Until {until:%H:%M}")
        self.quiet.set_note("Messages wait in the bell's list." if until else "")
        self.share.control.show_value(state["share"])
        self.place.control.show_value(state["place"])
        self.time.control.show_value(state["time"], f"{state['time'] / 1000:g} seconds")
        self.low.control.show_value(state["low"])
        self.urgent.control.show_value(state["urgent"])
