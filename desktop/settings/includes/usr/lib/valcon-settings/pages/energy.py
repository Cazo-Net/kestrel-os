"""Energy: what the battery gives, what the computer uses, and what keeps it awake."""
import datetime
import pathlib
import re
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from pages.power import STATES, SERVICE, UPOWER, virtual
from system import Failed, call, get_all, has, open_app
from widgets import Choice, Page, Row, button, faint, over, scaled, text

SPANS = ((3600, "Last hour"), (6 * 3600, "Last 6 hours"), (24 * 3600, "Last day"), (7 * 24 * 3600, "Last week"))


def meters():
    """Every battery and every device with its own battery, such as a wireless mouse."""
    found = []
    try:
        paths = call(UPOWER, "/org/freedesktop/UPower", UPOWER, "EnumerateDevices", system=True)
    except Failed:
        return []
    for path in paths:
        device = get_all(UPOWER, path, f"{UPOWER}.Device", system=True)
        if device.get("Type") != 1 and device.get("IsPresent", True):   # 1 is the power cable
            found.append({**device, "path": path})
    return found


def history(path, kind, seconds):
    """[(time, value)] from the oldest to the newest. UPower keeps it, also across restarts."""
    points = call(UPOWER, path, f"{UPOWER}.Device", "GetHistory", "suu", kind, seconds, 200, system=True)
    return sorted((when, value) for when, value, state in points if state)   # state 0 marks a gap


def processor_time():
    """{process id: (name, processor seconds)} of everything that runs."""
    found = {}
    for path in pathlib.Path("/proc").glob("[0-9]*/stat"):
        try:
            words = path.read_text(errors="replace")
        except OSError:
            continue   # it ended meanwhile
        name, rest = words[words.index("(") + 1:words.rindex(")")], words[words.rindex(")") + 2:].split()
        found[path.parent.name] = name, (int(rest[11]) + int(rest[12])) / 100
    return found


def busiest(before, after, seconds):
    """[(program, percent of one processor core)], the busiest first."""
    used = {}
    for number, (name, total) in after.items():
        spent = total - before.get(number, (name, total))[1]
        if spent > 0:
            used[name] = used.get(name, 0) + spent
    return sorted(((name, 100 * spent / seconds) for name, spent in used.items()), key=lambda pair: -pair[1])[:5]


def warmth():
    """The warmest processor or board sensor in degrees, or None."""
    found = []
    for path in pathlib.Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            found.append(int(path.read_text()) / 1000)
        except (OSError, ValueError):
            pass
    found = [value for value in found if 0 < value < 150]
    return max(found) if found else None


def blockers():
    """Programs that keep the computer or the screen awake: [(program, reason)]."""
    try:
        listed = call(*SERVICE[:2], "org.kde.Solid.PowerManagement.PolicyAgent", "ListInhibitions")
        return [(who, why) for who, why in listed]
    except (Failed, ValueError):
        return []


class Graph(QWidget):
    """One line over time, with its highest and lowest value."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(170)
        self.points, self.unit, self.span, self.top = [], "", 3600, 1

    def show_points(self, points, unit, span, top=None):
        self.points, self.unit, self.span = points, unit, span
        self.top = top or max([value for _when, value in points] + [1]) * 1.15
        self.setAccessibleName(f"From {points[0][1]:.0f} to {points[-1][1]:.0f} {unit}" if points else "No history")
        self.update()

    def paintEvent(self, _event):
        paint = QPainter(self)
        paint.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(52, 12, -16, -26)
        quiet = self.palette().color(QPalette.ColorRole.PlaceholderText)
        if len(self.points) < 2:
            paint.setPen(quiet)
            paint.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Not enough history yet. It fills while the computer runs.")
            return
        for part in (0, 0.5, 1):
            y = area.bottom() - part * area.height()
            paint.setPen(over(self, 0.12))
            paint.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            paint.setPen(quiet)
            paint.drawText(QRectF(0, y - 10, 46, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{part * self.top:.0f} {self.unit}")
        now = time.time()
        for part in (0, 0.5, 1):
            when = datetime.datetime.fromtimestamp(now - (1 - part) * self.span)
            words = "Now" if part == 1 else f"{when:%a %H:%M}" if self.span > 86400 else f"{when:%H:%M}"
            x = area.left() + part * area.width()
            side = (Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignHCenter, Qt.AlignmentFlag.AlignRight)[round(part * 2)]
            paint.drawText(QRectF(x - part * 100, area.bottom() + 6, 100, 18), side, words)
        line = [QPointF(area.right() - (now - when) / self.span * area.width(), area.bottom() - min(value / self.top, 1) * area.height())
                for when, value in self.points if now - when <= self.span]
        accent = QColor(self.palette().color(QPalette.ColorRole.Highlight))
        paint.setPen(QPen(accent, 2))
        paint.drawPolyline(QPolygonF(line))
        if line:
            fill = QLinearGradient(area.topLeft(), area.bottomLeft())
            fill.setColorAt(0, faint(accent, .34))
            fill.setColorAt(1, faint(accent, .02))
            paint.setPen(Qt.PenStyle.NoPen)
            paint.setBrush(fill)
            paint.drawPolygon(QPolygonF([QPointF(line[0].x(), area.bottom()), *line, QPointF(line[-1].x(), area.bottom())]))


class Energy(Page):
    name, title, icon, again = "energy", "Energy use", "speedometer-symbolic", 3
    also = ("consumption", "watts")
    note = "How much power this computer uses, and what uses it."
    words = "battery watt power consumption usage monitor history health temperature"

    def build(self):
        self.why = self.card()
        self.absent = self.why.row("Power use can't be measured here", "")
        self.battery = self.card("Battery")
        self.level = self.battery.row("Charge", "", words="percent level")
        self.rate = self.battery.row("Power now", "", words="watt draw consumption")
        self.health = self.battery.row("Health", "", words="capacity wear cycles")
        self.past = self.card("History")
        what = self.past.row("Show", "", Choice((("charge", "Charge"), ("rate", "Power use"))), words="graph chart")
        self.span = Choice(SPANS)
        self.span.setAccessibleDescription("Time span")
        what.line.addWidget(self.span)
        self.what = what.control
        for choice in (self.what, self.span):
            choice.setMinimumWidth(130)     # there are two in this row
            choice.chosen.connect(lambda _value: self.refresh())
        self.graph = Graph()
        frame = Row("")
        frame.title.hide()
        frame.line.setContentsMargins(0, 4, 0, 4)
        frame.lines.addWidget(self.graph)
        self.past.add(frame)
        self.busy = self.card("Working hardest now", "activity")
        self.heat = self.card()
        self.warm = self.heat.row("Temperature", "", words="heat hot processor sensor")
        self.awake = self.card("Keeping the computer awake", "sun")
        self.others = self.card("Other devices", "battery-2")
        card = self.card()
        self.monitor = card.row("Every running program", "", button("Open", lambda: self.do(lambda: open_app(
            "valcon-monitor" if has("valcon-monitor") else "plasma-systemmonitor"))), words="processes task manager")
        self.column.addWidget(scaled(text("Programs don't report their power use. The share of one processor core they keep busy is the closest "
                                          "measure, so 200 % means two full cores.", quiet=True), 0.88))
        self.before = None

    def load(self):
        found = meters()
        main = next((d for d in found if d.get("Type") == 2 and d.get("PowerSupply")), None)
        now = time.monotonic(), processor_time()
        if self.before is None:
            self.before = now
            time.sleep(0.6)
            now = time.monotonic(), processor_time()
        used = busiest(self.before[1], now[1], max(now[0] - self.before[0], 0.1))
        self.before = now
        past = history(main["path"], self.what.value(), self.span.value()) if main else []
        return {"main": main, "others": [d for d in found if d is not main], "used": used, "past": past, "virtual": virtual(),
                "awake": blockers(), "warm": warmth()}

    def show_state(self, state):
        main = state["main"]
        self.why.set_available(not main)
        self.absent.set_note("This is a virtual machine. It has no battery and no power meter, so there is nothing to measure. On a laptop, this page "
                             "shows the charge, the power in watts and their history." if state["virtual"] else
                             "This computer has no battery, and it does not report how much power it draws.")
        self.battery.set_available(main)
        self.past.set_available(main)
        if main:
            left = main.get("TimeToEmpty") or main.get("TimeToFull") or 0
            self.level.set_note(", ".join(part for part in (
                f"{main['Percentage']:.0f} %", STATES.get(main["State"], ""),
                f"{left // 3600} h {left % 3600 // 60} min " + ("left" if main["State"] == 2 else "until full") if left else "") if part))
            self.rate.set_note(f"{main['EnergyRate']:.1f} W " + ("into the battery" if main["State"] == 1 else "from the battery")
                               if main.get("EnergyRate") else "None: the computer runs from the cable" if main["State"] in (4, 5) else "Not reported")
            whole, new, cycles = main.get("EnergyFull", 0), main.get("EnergyFullDesign", 0), main.get("ChargeCycles", -1)
            self.health.set_note(", ".join(part for part in (
                f"Holds {whole:.1f} of its original {new:.1f} Wh ({100 * whole / new:.0f} %)" if whole and new else "Not reported",
                f"charged {cycles} times" if cycles > 0 else "") if part))
            kind = self.what.value()
            self.graph.show_points(state["past"], "%" if kind == "charge" else "W", self.span.value(), 100 if kind == "charge" else None)
        self.fill(self.busy, [(name, f"{share:.0f} %") for name, share in state["used"] if share >= 0.5] or [("Nothing", "The computer rests.")])
        self.warm.set_available(state["warm"])
        self.warm.set_note(f"{state['warm']:.0f} °C, the warmest sensor" if state["warm"] else "")
        self.fill(self.awake, state["awake"] or [("Nothing", "It dims and sleeps as you chose.")])
        self.others.set_available(state["others"])
        self.fill(self.others, [(" ".join(filter(None, (d.get("Vendor"), d.get("Model")))) or re.sub(r".*/", "", d["path"]),
                                 f"{d['Percentage']:.0f} %") for d in state["others"]])
        self.monitor.set_available(has("valcon-monitor") or has("plasma-systemmonitor"))

    def fill(self, card, pairs):
        """Write into the rows that are there, so the page does not jump every few seconds."""
        if len(card.rows) != len(pairs):
            card.replace_rows([Row(name, note, icon=card.icon) for name, note in pairs])
        for row, (name, note) in zip(card.rows, pairs):
            row.title.setText(name)
            row.set_note(note)
