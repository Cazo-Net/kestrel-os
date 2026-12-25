"""The processor in detail: what each core does, how fast it runs, and what the programs have to wait for."""
import re
from pathlib import Path

import psutil
import surface

from valcon_apps import ui
from valcon_apps.ui import Card, box, label, plain

from . import model
from .chart import Meter

WAITS = (("cpu", "Processor", "for a free core", "Close busy programs, or give the work more time."),
         ("memory", "Memory", "for memory", "Close programs with much memory. If this happens often, the computer needs more."),
         ("io", "Disk", "for the disk", "A copy, an update or a scan may be running. On an old spinning disk this is normal."))
LITTLE, MUCH = 5, 20        # percent of the time
MODES = {"performance": "always fast", "powersave": "saves power", "schedutil": "follows the load", "ondemand": "follows the load", "conservative": "follows the load slowly"}
WISHES = {"performance": "always fast", "balance_performance": "rather fast than economical", "default": "balanced", "balance_power": "rather economical than fast",
          "power": "saves power"}


def read(path, default=""):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return default


def number(path):
    text = read(path)
    return int(text) if text.isdigit() else 0


def threads_in(text):
    """The numbers in a list as the kernel writes it, such as 0-3,8."""
    found = set()
    for part in filter(None, text.split(",")):
        first, _, last = part.partition("-")
        found.update(range(int(first), int(last or first) + 1))
    return found


class Processor:
    def __init__(self, system="/sys", proc="/proc"):
        self.system, self.proc = Path(system), Path(proc)
        self.folder = self.system / "devices/system/cpu"
        self.threads = sorted(threads_in(read(self.folder / "online"))) or list(range(model.CORES))
        self.name = plain((re.search(r"^(?:model name|Model)\s*: (.+)", read(self.proc / "cpuinfo"), re.M) or [0, "Processor"])[1], 80)
        self.name = " ".join(re.sub(r"\((R|TM|tm)\)|\bCPU\b|@.*", " ", self.name).split())
        # Threads of one core share its calculating parts. A virtual machine may not tell.
        self.cores = {(read(self.of(n, "topology/physical_package_id")), read(self.of(n, "topology/core_cpus_list")) or n) for n in self.threads}
        # Intel names its two kinds of core
        self.small = threads_in(read(self.system / "devices/cpu_atom/cpus")) if (self.system / "devices/cpu_core/cpus").exists() else set()
        self.most = max((number(self.of(n, "cpufreq/cpuinfo_max_freq")) for n in self.threads), default=0) * 1000

    def of(self, n, what):
        return self.folder / f"cpu{n}" / what

    def about(self):
        """One line that doesn't change."""
        cache = max((size for i in range(5) if (size := self.cache(i))), default=0)
        parts = [f"{len(self.cores)} core{'s' * (len(self.cores) > 1)}" + (f", {len(self.threads)} threads" if len(self.threads) != len(self.cores) else "")]
        parts += [f"up to {speed(self.most)}"] * bool(self.most) + [f"{cache / 1024:.0f} MB of cache"] * (cache >= 1024)
        return "  ·  ".join(parts)

    def cache(self, i):
        text = read(self.of(self.threads[0], f"cache/index{i}/size"))
        return int(text[:-1]) if re.fullmatch(r"\d+K", text) else 0

    def speeds(self):
        """The speed of each thread in Hz. Empty where the computer doesn't tell."""
        found = {n: hz * 1000 for n in self.threads if (hz := number(self.of(n, "cpufreq/scaling_cur_freq")))}
        if not found:
            told = re.findall(r"^processor\s*: (\d+)$.*?(?:^cpu MHz\s*: ([\d.]+)$|\Z|^$)", read(self.proc / "cpuinfo"), re.M | re.S)
            found = {int(n): float(mhz) * 1e6 for n, mhz in told if mhz}
        return found

    def loads(self):
        """Percent of each thread since the last look. The kernel leaves out those that are switched off."""
        return dict(zip(sorted(threads_in(read(self.folder / "online"))) or self.threads, psutil.cpu_percent(percpu=True)))

    def mode(self):
        first = self.threads[0]
        wish = read(self.of(first, "cpufreq/energy_performance_preference"))
        chosen = read(self.of(first, "cpufreq/scaling_governor"))
        return MODES["performance"] if chosen == "performance" else WISHES.get(wish) or MODES.get(chosen, "")

    def slowed(self):
        """How often heat slowed it down since the start. None where it doesn't count that, as on AMD."""
        counts = [read(self.of(n, "thermal_throttle/package_throttle_count")) for n in self.threads]
        counts = [int(c) for c in counts if c.isdigit()]
        return max(counts) if counts else None

    def waits(self):
        """{what: percent of the last ten seconds in which at least one program could not go on for lack of it}"""
        found = {}
        for what, *_ in WAITS:
            if m := re.search(r"^some avg10=([\d.]+)", read(self.proc / "pressure" / what), re.M):
                found[what] = float(m[1])
        return found


def speed(hz):
    return f"{hz / 1e9:.1f} GHz" if hz >= 1e9 else f"{hz / 1e6:.0f} MHz"


def verdict(waits):
    """What to say about the waiting: a heading, and what helps."""
    if not waits:
        return "This computer doesn't tell what programs wait for", ""
    what = max(waits, key=waits.get)
    _, name, _, help_ = next(w for w in WAITS if w[0] == what)
    if waits[what] >= MUCH:
        return {"cpu": "The processor holds your programs back", "memory": "Too little memory holds your programs back", "io": "The disk holds your programs back"}[what], help_
    if waits[what] >= LITTLE:
        return f"Programs wait a little for the {name.lower()}", "That is normal while something loads or many programs work."
    return "Nothing holds your programs back", "If one is slow all the same, it waits for the network or for itself."


class Page(ui.Scroll):
    def __init__(self):
        self.processor = Processor()
        self.now = label("", "title", wrap=False)
        self.state = label("", muted=True)
        line = box(box(label(self.processor.name, "heading"), label(self.processor.about(), "note"), gap=2), self.now, across=True)
        line.setStretch(0, 1)
        top = Card(line, self.state)

        many = len(self.processor.threads)
        self.cells, flow = {}, surface.Flow(170 if many <= 32 else 130, gap=16, most=2 if many <= 4 else 8)
        for n in self.processor.threads:
            meter, load, hz = Meter(alarm=False), label("", wrap=False), label("", "note", wrap=False)
            title = label(f"{n + 1}" + (", small" if n in self.processor.small else ""), "note", wrap=False)
            meter.setAccessibleName(f"Thread {n + 1}")
            flow.add(ui.page(box(title, 1, hz, load, across=True, gap=10), meter, gap=4))
            self.cells[n] = meter, load, hz
        heading = "Each core" if many == len(self.processor.cores) else "Each thread"
        cores = Card(label(heading, "heading"), flow, gap=12)

        self.verdict, self.help = label("", "heading"), label("", muted=True)
        self.lines, rows = {}, box(gap=12)
        for what, name, reason, _ in WAITS:
            meter, part = Meter(alarm=False), label("", wrap=False)
            meter.setAccessibleName(name)
            line = ui.page(box(label(name, wrap=False), label(f"time in which programs waited {reason}", "note", wrap=False), 1, part, across=True, gap=10), meter, gap=4)
            rows.addWidget(line)
            self.lines[what] = line, meter, part
        super().__init__(ui.page(top, cores, Card(self.verdict, self.help, rows, gap=10), 1, margins=16, gap=12))

    def fill(self):
        p = self.processor
        loads, speeds, waits = p.loads(), p.speeds(), p.waits()
        for n, (meter, load, hz) in self.cells.items():
            busy = loads.get(n, 0)
            meter.set(busy / 100)
            meter.setAccessibleDescription(f"{busy:.0f} %")
            load.setText(f"{busy:.0f} %")
            hz.setText(speed(speeds[n]) if n in speeds else "")
        self.now.setText(f"{sum(loads.values()) / max(1, len(loads)):.0f} %")
        heat, slowed, mode = model.temperature(), p.slowed(), p.mode()
        facts = [f"Fastest now: {speed(max(speeds.values()))}" if speeds else "", f"{heat:.0f} °C" if heat else "", f"Power mode: {mode}" if mode else ""]
        self.state.setText("  ·  ".join(filter(None, facts)) + (f"\nHeat slowed it down {slowed} times since the start. Dust, or a blocked fan, is a common cause." if slowed else ""))
        self.state.setVisible(bool(self.state.text()))
        for what, (line, meter, part) in self.lines.items():
            line.setVisible(what in waits)
            meter.set(waits.get(what, 0) / 100)
            meter.setAccessibleDescription(f"{waits.get(what, 0):.0f} %")
            part.setText(f"{waits.get(what, 0):.0f} %")
        title, help_ = verdict(waits)
        self.verdict.setText(title)
        self.help.setText(help_)
        self.help.setVisible(bool(help_))
