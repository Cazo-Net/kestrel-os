#!/usr/bin/env python3
"""Tests of the monitor: python3 test_monitor.py [folder for screenshots]. Needs a display and python3-psutil."""
import contextlib
import os
import pathlib
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))
sys.path.append(str(LIB.parents[4] / "desktops/kde/includes/usr/lib/valcon"))     # what all of Valcon's windows are made of
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from PySide6.QtDBus import QDBusConnection
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QToolButton

from valcon_apps import single, ui
from valcon_monitor import chart, ending, model, processor, window

app = QApplication([])


def stat(pid, name, parent=1, ticks=0, started=100, pages=10):
    rest = ["S", parent] + [0] * 9 + [ticks, 0] + [0] * 6 + [started, 0, pages] + [0] * 5
    return f"{pid} ({name}) " + " ".join(map(str, rest))


class TestProcessor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def put(self, path, text):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(f"{text}\n")

    def computer(self):
        return processor.Processor(self.root / "sys", self.root / "proc")

    def test_a_laptop_with_two_kinds_of_core(self):
        cpu = "sys/devices/system/cpu"
        self.put(f"{cpu}/online", "0-3")
        self.put("proc/cpuinfo", "processor\t: 0\nmodel name\t: 13th Gen Intel(R) Core(TM) i5-1340P CPU @ 1.90GHz")
        self.put("sys/devices/cpu_core/cpus", "0-1")
        self.put("sys/devices/cpu_atom/cpus", "2-3")
        for n, (core, hz, most) in enumerate((("0-1", 3400000, 4600000), ("0-1", 800000, 4600000), ("2", 1200000, 3400000), ("3", 700000, 3400000))):
            for name, value in (("topology/physical_package_id", 0), ("topology/core_cpus_list", core), ("cpufreq/scaling_cur_freq", hz),
                                ("cpufreq/cpuinfo_max_freq", most), ("cpufreq/scaling_governor", "powersave"),
                                ("cpufreq/energy_performance_preference", "balance_performance"), ("thermal_throttle/package_throttle_count", 7)):
                self.put(f"{cpu}/cpu{n}/{name}", value)
        self.put(f"{cpu}/cpu0/cache/index0/size", "48K")
        self.put(f"{cpu}/cpu0/cache/index3/size", "12288K")
        p = self.computer()
        self.assertEqual(p.name, "13th Gen Intel Core i5-1340P")
        self.assertEqual(p.about(), "3 cores, 4 threads  ·  up to 4.6 GHz  ·  12 MB of cache")
        self.assertEqual((p.small, p.mode(), p.slowed()), ({2, 3}, "rather fast than economical", 7))
        self.assertEqual([processor.speed(hz) for hz in p.speeds().values()], ["3.4 GHz", "800 MHz", "1.2 GHz", "700 MHz"])

    def test_a_virtual_machine_tells_little(self):
        self.put("proc/cpuinfo", "processor\t: 0\nmodel name\t: QEMU\ncpu MHz\t\t: 2100.000\n\nprocessor\t: 1\nmodel name\t: QEMU\ncpu MHz\t\t: 2200.000\n")
        p = self.computer()
        self.assertEqual((p.speeds(), p.mode(), p.slowed(), p.waits()), ({0: 2.1e9, 1: 2.2e9}, "", None, {}))
        self.assertIn("doesn't tell", processor.verdict(p.waits())[0])

    def test_a_thread_that_is_switched_off(self):
        self.put("sys/devices/system/cpu/online", "0-3")
        p = self.computer()
        self.put("sys/devices/system/cpu/online", "0,2-3")
        with mock.patch.object(processor.psutil, "cpu_percent", return_value=[1.0, 2.0, 3.0]):
            self.assertEqual(p.loads(), {0: 1, 2: 2, 3: 3})

    def test_waiting(self):
        for what, part in (("cpu", "1.20"), ("memory", "0.00"), ("io", "43.10")):
            self.put(f"proc/pressure/{what}", f"some avg10={part} avg60=9.00 avg300=9.00 total=1\nfull avg10=99.00 avg60=0.00 avg300=0.00 total=0")
        found = self.computer().waits()
        self.assertEqual(found, {"cpu": 1.2, "memory": 0, "io": 43.1})
        self.assertIn("The disk holds", processor.verdict(found)[0])
        self.assertIn("a little for the processor", processor.verdict({"cpu": 8, "io": 1})[0])
        self.assertIn("Nothing holds", processor.verdict({"cpu": 1, "io": 1})[0])


class TestReading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)

    def process(self, pid, name, command=(), exe="", cgroup="", **more):
        d = self.root / str(pid)
        d.mkdir(exist_ok=True)
        (d / "stat").write_text(stat(pid, name, **more))
        (d / "cmdline").write_bytes(b"".join(c.encode() + b"\0" for c in command))
        (d / "cgroup").write_text(f"0::{cgroup}\n")
        (d / "exe").unlink(missing_ok=True)
        (d / "exe").symlink_to(exe or "/usr/bin/true")

    def test_awkward_names(self):
        for i, name in enumerate(("a) S 1 (b", ") ) )", "x y", "\n")):
            self.process(10 + i, name)
        found = model.Programs(self.root).look()
        self.assertEqual([found[pid].name for pid in sorted(found)], ["a) S 1 (b", ") ) )", "x y", "\n"])

    def test_scripts_and_cut_names(self):
        for name, command, expected in (
                ("python3", ["/usr/bin/python3", "-I", "/usr/bin/valcon-vault"], "valcon-vault"),
                ("python3.13", ["python3", "-c", "print('/etc/x')"], "python3.13"),
                ("python3", ["python3", "-m", "http.server"], "python3"),
                ("bash", ["/bin/bash", "--norc", "-lc", "cat /dev/null"], "bash"),
                ("bash", ["-bash"], "bash"), ("sh", ["sh", "/opt/run.sh"], "run.sh"),
                ("a-very-long-nam", ["/usr/bin/a-very-long-name-indeed", "x"], "a-very-long-name-indeed"),
                ("Web Content", ["/usr/lib/firefox-esr/firefox-esr -contentproc"], "Web Content"), ("x", [], "x")):
            self.assertEqual(model.nice_name(name, command), expected)

    def test_units(self):
        for text, expected in (
                ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-firefox\\x2desr@77d1.service", "firefox-esr"),
                ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-org.kde.konsole-1234.scope/tab(1).scope", "tab(1).scope"),
                ("0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-org.kde.konsole-1234.scope", "org.kde.konsole"),
                ("0::/user.slice/user-1000.slice/user@1000.service/session.slice/pipewire.service", "pipewire.service"),
                ("0::/user.slice/user-1000.slice/session-2.scope", ""), ("0::/user.slice/user-1000.slice/user@1000.service/init.scope", ""),
                ("0::/", ""), ("", "")):
            self.assertEqual(model.unit(text), expected, text)

    def test_what_the_user_started(self):
        user = "0::/user.slice/user-1000.slice/user@1000.service"
        for path, expected in (
                (f"{user}/app.slice/app-firefox\\x2desr@77d1.service", True), (f"{user}/app.slice/app-org.kde.konsole-1234.scope/tab(1).scope", True),
                (f"{user}/app.slice/app-flatpak-org.gimp.GIMP-12.scope", True), ("0::/user.slice/user-1000.slice/session-2.scope", True),
                (f"{user}/app.slice/app-org.kde.discover.notifier@autostart.service", False), (f"{user}/session.slice/pipewire.service", False),
                (f"{user}/app.slice/app-dbus-:1.2-org.kde.kwalletd6@0.service", False), (f"{user}/app.slice/dbus-:1.2-org.kde.kwalletd6@0.service", False),
                (f"{user}/init.scope", False), ("0::/system.slice/ssh.service", False), ("0::/", False), ("", False)):
            self.assertEqual(bool(model.OF_THE_USER(path)), expected, path)

    def weigh(self, programs, *parts):
        """Let the kernel say how much of a process's 40 kB of memory counts."""
        for pid, part in enumerate(parts, 20):
            (self.root / str(pid) / "smaps_rollup").write_text(f"5500-7ffd ---p 00000000 00:00 0    [rollup]\nRss:       40 kB\nPss:       {part} kB\nPss_Dirty:  1 kB\n")
        programs.look()
        programs.weigh(programs.all.values())
        return [programs.all[pid].memory // 1024 for pid in sorted(programs.all)]

    def test_shared_memory_counts_in_part(self):
        for pid in (20, 21, 22):
            self.process(pid, "x")
        programs = model.Programs(self.root)
        programs.page = 4096
        programs.look()
        self.assertEqual([p.memory for p in programs.all.values()], [40960] * 3)
        self.assertEqual(self.weigh(programs, 30, 4), [30, 4, 40])      # the last one does not tell
        self.assertEqual(self.weigh(programs, 10, 4), [30, 4, 40])      # nothing has changed, so nothing is read
        self.process(20, "x", pages=20)
        self.assertEqual(self.weigh(programs, 20, 8), [20, 4, 40])
        with mock.patch.object(model.time, "monotonic", return_value=time.monotonic() + 31):
            self.assertEqual(self.weigh(programs, 20, 8), [20, 8, 40])

    def test_weighing_stops_in_time(self):
        for pid in range(20, 60):
            self.process(pid, "x")
        programs = model.Programs(self.root)
        self.weigh(programs)
        later, moments = time.monotonic() + 100, iter(n * .004 for n in range(100))
        with mock.patch.object(model.time, "monotonic", lambda: later + next(moments)), mock.patch.object(model, "small_file", return_value="Pss: 1 kB") as read:
            programs.weigh(programs.all.values())
            self.assertEqual(read.call_count, 2)    # of those that it knows, as many as 10 ms allow
            programs.weigh(programs.all.values())
        self.assertEqual(len({c[0][0] for c in read.call_args_list}), 4)    # and then it goes on with others

    def test_steam_games(self):
        steam = "/user.slice/user-0.slice/user@0.service/app.slice/app-steam@1.service"
        top = "/home/x/.local/share/Steam"
        self.process(20, "steam", [f"{top}/ubuntu12_32/steam"], cgroup=steam)
        self.process(21, "reaper", [f"{top}/ubuntu12_32/reaper", "SteamLaunch", "AppId=1245620", "--", f"{top}/steamapps/common/SteamLinuxRuntime_sniper/_v2-entry-point",
                                    "--", f"{top}/steamapps/common/Proton 9.0/proton", "waitforexitandrun", f"{top}/steamapps/common/ELDEN RING/Game/start.exe"],
                     cgroup=steam, parent=20, started=110)
        self.process(22, "wineserver", cgroup=steam, parent=21, started=120)
        self.process(23, "eldenring.exe", cgroup=steam, parent=22, started=130)
        self.process(24, "steamwebhelper", cgroup=steam, parent=20, started=105)
        self.process(25, "reaper", [f"{top}/ubuntu12_32/reaper", "SteamLaunch", "AppId=7", "--", "/games/x"], cgroup=steam, parent=20, started=140)
        self.process(26, "reaper", ["/usr/bin/reaper", "AppId=8"], cgroup=steam, parent=20, started=150)
        programs = model.Programs(self.root)
        programs.look()
        self.assertEqual({(main.name, main.is_game): [p.pid for p in all_] for _, main, all_ in programs.groups()},
                         {("steam", ""): [20, 24, 26], ("ELDEN RING", "1245620"): [21, 22, 23], ("Steam game 7", "7"): [25]})
        self.process(21, "reaper-new", [f"{top}/ubuntu12_32/reaper"], cgroup=steam, parent=20, started=110)
        self.assertEqual(programs.look()[21].name, "ELDEN RING")

    def test_groups_and_load(self):
        app_ = "/user.slice/user@0.service/app.slice/app-firefox@1.service"
        self.process(20, "firefox", cgroup=app_, ticks=0)
        self.process(21, "Web Content", cgroup=app_, parent=20, started=120)
        self.process(22, "other", cgroup="/", started=130)
        self.process(2, "kthreadd", parent=0)
        self.process(3, "kworker/0:0", parent=2)
        programs = model.Programs(self.root)
        programs.look()
        self.process(20, "firefox", cgroup=app_, ticks=10 ** 6)
        with mock.patch.object(model.time, "monotonic", lambda: time.time_ns() / 1e9 + 1e6):
            programs.look()
        groups = {main.name: all_ for _, main, all_ in programs.groups(True)}
        self.assertEqual({k: len(v) for k, v in groups.items()}, {"firefox": 2, "other": 1, "kthreadd": 2})
        self.assertGreater(groups["firefox"][0].cpu, 0)
        self.assertEqual(groups["other"][0].cpu, 0)
        self.process(20, "new", started=999, ticks=5)   # the same number, another process
        self.assertEqual((programs.look()[20].name, programs.all[20].cpu), ("new", 0))
        self.process(20, "newer", started=999, ticks=10 ** 6, exe="/usr/bin/false")   # the same process, another program
        self.assertEqual(programs.look()[20].name, "newer")
        self.assertGreater(programs.all[20].cpu, 0)

    def test_notes(self):
        self.process(30, "x", ["/tmp/x"], exe="/tmp/x")
        self.process(31, "y", ["/usr/bin/y"], exe="/usr/bin/y (deleted)")
        self.process(32, "kworker/3:1", ["[kworker/3:1]"])
        self.process(33, "true", ["/usr/bin/true"])
        found = {p.pid: " ".join(p.notes()) for p in model.Programs(self.root).look().values()}
        for pid, word in ((30, "temporary"), (31, "update"), (32, "kernel process")):
            self.assertIn(word, found[pid])
        self.assertEqual(found[33], "")
        self.assertIn("other computers", model.Programs(self.root).look()[33].notes(True)[0])

    def test_parents_in_a_circle(self):
        for pid, parent in ((60, 61), (61, 60)):   # the number of a parent that ended was used again
            self.process(pid, "x", cgroup="/system.slice/x.service", parent=parent, started=100 + pid)
        programs = model.Programs(self.root)
        programs.look()
        self.assertEqual([(main.pid, len(all_)) for _, main, all_ in programs.groups(True)], [(60, 2)])

    def test_parts_of_the_desktop(self):
        self.process(70, "dbus-daemon", exe="/usr/bin/dbus-daemon")   # one that is there also without a desktop
        self.process(71, "dbus-daemon", exe="/tmp/dbus-daemon")
        self.process(72, "kwin_wayland")
        (self.root / "72/exe").unlink()
        found = model.Programs(self.root).look()
        self.assertEqual([found[pid].session for pid in (70, 71, 72)], [True, False, True])

    def test_processes_that_vanish(self):
        self.process(40, "a")
        (self.root / "41").mkdir()
        self.process(42, "b")
        (self.root / "42/stat").write_text("42 (b")
        self.assertEqual(list(model.Programs(self.root).look()), [40])

    def test_sockets(self):
        (self.root / "net").mkdir()
        head = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        row = " 0: {} {} {} 00000000:00000000 00:00000000 00000000 {} 0 {} 1\n"
        (self.root / "net/tcp").write_text(head + row.format("00000000:0016", "00000000:0000", "0A", 0, 900) + row.format("0100007F:0277", "00000000:0000", "0A", 0, 901)
                                           + row.format("0500A8C0:C001", "08080808:01BB", "01", 1000, 902) + row.format("0500A8C0:C002", "08080808:01BB", "06", 0, 0) + "junk\n")
        (self.root / "net/tcp6").write_text(head + row.format("00000000000000000000000001000000:1F90", "0" * 32 + ":0000", "0A", 1000, 903)
                                            + row.format("0" * 32 + ":1F91", "0" * 32 + ":0000", "0A", 1000, 904)
                                            + row.format("0000000000000000FFFF00000500A8C0:C003", "0000000000000000FFFF000001010101:0050", "01", 1000, 905))
        (self.root / "net/udp").write_text(head + row.format("00000000:0044", "00000000:0000", "07", 0, 906) + row.format("00000000:D000", "00000000:0000", "07", 1000, 907))
        (self.root / "50/fd").mkdir(parents=True)
        (self.root / "50/fd/3").symlink_to("socket:[902]")
        found = {s.inode: s for s in model.sockets(self.root)}
        self.assertEqual(sorted(found), ["900", "901", "902", "903", "904", "905", "906", "907"])
        self.assertEqual({i for i, s in found.items() if s.open_to_network}, {"900", "904", "906"})
        s = found["902"]
        self.assertEqual((s.pid, str(s.local), str(s.remote), s.remote_port, s.state, s.uid), (50, "192.168.0.5", "8.8.8.8", 443, "Connected", 1000))
        self.assertEqual(str(found["905"].remote), "1.1.1.1")

    def test_a_program_that_closes_a_file_meanwhile_keeps_its_connections(self):
        (self.root / "net").mkdir()
        (self.root / "net/tcp").write_text("head\n 0: 0500A8C0:C001 08080808:01BB 01 0:0 0:0 0 1000 0 902 1\n")
        (self.root / "50/fd").mkdir(parents=True)
        for n in range(10):
            if n == 5:
                (self.root / "50/fd/5").symlink_to("socket:[902]")
            else:
                (self.root / f"50/fd/{n}").write_text("")     # no link can be read, as when it has just been closed
        self.assertEqual([s.pid for s in model.sockets(self.root)], [50])

    def test_disks_are_not_counted_twice(self):
        from types import SimpleNamespace as S
        (self.root / "block/disk/device").mkdir(parents=True)    # no name of a real one, because Load looks at those too
        both = {"disk": S(r=5, w=1), "dm-0": S(r=5, w=1)}
        self.assertEqual(model.Load(self.root).total(both, "block", "r", "w"), (5, 1))
        self.assertEqual(model.Load(self.root).total({"lo": S(r=9, w=9), "vda": S(r=5, w=1)}, "block", "r", "w"), (5, 1))

    def test_the_last_network_card_is_unplugged(self):
        """What a virtual network has counted since the start did not pass in this second."""
        from types import SimpleNamespace as S
        (self.root / "class/net/wlan0/device").mkdir(parents=True)
        load = model.Load(self.root)
        self.assertEqual(load.total({"wlan0": S(r=5, w=1), "docker0": S(r=9 ** 9, w=9 ** 9)}, "class/net", "r", "w"), (5, 1))
        self.assertEqual(load.total({"docker0": S(r=9 ** 9, w=9 ** 9)}, "class/net", "r", "w"), (0, 0))

    def test_free_space_is_what_programs_can_use(self):
        """ext4 keeps a part for the system, so a disk can be full for the user before all of it is used."""
        from types import SimpleNamespace as S
        with mock.patch.object(model.psutil, "disk_partitions", return_value=[S(mountpoint="/", device="/dev/sda1", fstype="ext4")]), \
                mock.patch.object(model.psutil, "disk_usage", return_value=S(total=1000, used=950, free=0)):
            self.assertEqual(model.storage(), [("/", 0, 1000)])

    def test_when_it_began_follows_the_clock(self):
        """As when the clock is set right after the start of a computer that also has Windows."""
        self.process(20, "x", started=100)
        programs = model.Programs(self.root)
        p, before = programs.look()[20], time.time()
        began = programs.began(p)
        with mock.patch.object(model.time, "time", return_value=before + 7200):
            self.assertAlmostEqual(programs.began(p) - began, 7200, delta=5)

    def test_programs_that_ended_are_forgotten(self):
        """The traffic page looks up one process after the other, for as long as it is open."""
        programs = model.Programs(self.root)
        programs.look()
        self.process(1, "stays")
        programs.find(1)
        for pid in range(2, 2500):
            self.process(pid, "x")
            programs.find(pid)
            shutil.rmtree(self.root / str(pid))
        self.assertLess(len(programs.all), 1100)
        self.assertIn(1, programs.all)

    def test_odd_names_of_control_groups(self):
        apps = model.Apps()
        self.assertEqual(apps.find(model.unit("0::/app.slice/app-a\\x00b-1.scope")), ("", ""))    # any program can make one
        self.assertEqual(model.unit("0::/app.slice/app-Caf\\xc3\\xa9@1.service"), "Café")

    def test_words(self):
        self.assertEqual([model.size(n) for n in (0, 999, 1000, 1_549_000, 99_960_000, 2.5e12, 3e16)],
                         ["0 B", "999 B", "1.0 kB", "1.5 MB", "100 MB", "2.5 TB", "30000 TB"])
        self.assertEqual([chart.round_up(n, 1) for n in (0, 1, 1.2, 3, 7, 1100)], [1, 1, 2, 5, 10, 2000])


class TestDisguises(unittest.TestCase):
    """Programs that pretend to be another one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.programs = model.Programs()

    def copy(self, name, of="sleep"):
        return shutil.copy(f"/usr/bin/{of}", f"{self.tmp.name}/{name}")

    def start(self, *command, **more):
        p = subprocess.Popen(command, stdin=subprocess.PIPE, **more)
        for step in (p.wait, p.kill, p.stdin.close):
            self.addCleanup(step)
        return p

    def look(self, p, until):
        """The process once it is what the test waits for."""
        end = time.time() + 30
        while not until(found := self.programs.look()[p.pid]) and time.time() < end:
            time.sleep(.02)
        self.assertTrue(until(found), (found.name, found.exe, found.command))
        return found

    def test_it_turns_into_another_program(self):
        p = self.start("/usr/bin/bash", "-c", f"read x; exec -a bash '{self.copy('bash')}' 100")
        before = self.look(p, lambda q: q.exe == "/usr/bin/bash")
        self.assertEqual(before.notes(), [])
        p.stdin.write(b"\n")
        p.stdin.flush()
        after = self.look(p, lambda q: q.exe == f"{self.tmp.name}/bash")
        self.assertIn("temporary", after.notes()[0])
        self.assertEqual(after.started, before.started)

    def test_a_script_starts_another_script(self):
        for name, text in (("first", "read x; exec bash " + self.tmp.name + "/second"), ("second", "read x")):
            pathlib.Path(self.tmp.name, name).write_text(text)
        p = self.start("/usr/bin/bash", f"{self.tmp.name}/first")
        self.look(p, lambda q: q.name == "first")
        p.stdin.write(b"\n")
        p.stdin.flush()
        self.assertEqual(self.look(p, lambda q: q.name == "second").script, f"{self.tmp.name}/second")

    def test_its_file_is_deleted(self):
        p = self.start(self.copy("x"), "100")
        self.look(p, lambda q: q.exe.endswith("/x"))
        os.unlink(f"{self.tmp.name}/x")
        self.assertIn("deleted", self.look(p, lambda q: q.exe.endswith(" (deleted)")).notes()[0])

    def test_it_is_not_really_python(self):
        p = self.start("python3", "-f", "/usr/bin/true", executable=self.copy("python3", of="tail"), stdout=subprocess.DEVNULL)
        found = self.look(p, lambda q: q.exe.endswith("/python3"))
        self.assertEqual((found.name, found.script), ("python3", ""))

    def test_it_has_its_own_view_of_the_disk(self):
        p = self.start("/usr/bin/bwrap", "--die-with-parent", "--dev-bind", "/", "/", "--ro-bind", self.copy("x"), "/usr/bin/sort", "/usr/bin/sort", "100")
        end = time.time() + 30
        found = []
        while not found and time.time() < end:
            found = [q for q in self.programs.look().values() if q.exe == "/usr/bin/sort"]
        self.assertIn("own view", found[0].notes()[0])
        self.assertIsNone(p.poll())

    def test_it_hides(self):
        p = self.start(sys.executable, "-c", "import ctypes; ctypes.CDLL(None).prctl(4, 0); input()")
        self.assertIn("look into it", self.look(p, lambda q: not q.exe).notes()[0])


START = """
import sys, time
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget
from valcon_apps import ui

class Window(QWidget):
    def __init__(self):
        super().__init__()
        time.sleep(1)
        print("opened", flush=True)

    def come(self, page, token):
        print(page, flush=True)
        self.asked = getattr(self, "asked", 0) + 1
        if self.asked == 2:
            QTimer.singleShot(500, QApplication.quit)   # the other start needs its answer first, or it opens a window itself

ui.start("NAME", "Test", Window, single=True)
"""


class TestWindow(unittest.TestCase):
    def setUp(self):
        self.w = window.Window()
        self.w.show()
        self.addCleanup(self.w.close)

    def wait(self, seconds, until=lambda: False):
        end = time.time() + seconds
        while time.time() < end and not until():
            app.processEvents()
            time.sleep(.01)

    def shot(self, name):
        self.wait(.2)
        if SHOTS:
            SHOTS.mkdir(exist_ok=True)
            self.w.grab().save(str(SHOTS / f"{name}.png"))

    def child(self, code="import time; time.sleep(100)", **more):
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, **more)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def row(self, pid):
        """The row of one process, whichever app it is in."""
        for key, (_, _, all_) in self.w.groups.items():
            p = next((p for p in all_ if p.pid == pid), None)
            if p:
                return self.w.rows[key if len(all_) == 1 else (key, p.pid, p.started)]
        return None

    def test_no_page_has_a_control_without_words(self):
        for page in range(len(window.PAGES)):
            self.w.tabs.setCurrentIndex(page)
            for b in self.w.findChildren(QAbstractButton):
                if b.isVisible() and not isinstance(b, QToolButton):   # those are the arrow and the cross inside Qt's own controls
                    self.assertTrue(b.text() or not b.icon().isNull(), f"{b} on page {page}")

    def test_overview(self):
        self.wait(30, lambda: len(self.w.cpu.values) > 2)
        self.assertGreaterEqual(len(self.w.cpu.values), 3)
        self.assertRegex(self.w.values["Memory"][0].text(), r"[\d.]+ [GM]B")
        self.w.cpu.pointer = self.w.network.pointer = 400
        self.shot("monitor-overview")

    def test_processor(self):
        self.w.open("processor")
        page = self.w.processor
        self.assertEqual(len(page.cells), model.CORES)
        self.child("while True: pass")
        self.wait(20, lambda: any(cell[1].text().removesuffix(" %").isdigit() and int(cell[1].text()[:-2]) > 50 for cell in page.cells.values()))
        self.assertTrue(page.verdict.text())
        self.shot("monitor-processor")

    def test_end_a_program(self):
        p = self.child()
        self.w.tabs.setCurrentIndex(window.PROGRAMS)
        self.w.tree.setCurrentItem(self.row(p.pid))
        self.wait(30, lambda: self.w.origin.text() != "…")
        self.assertIn(f"process {p.pid}", self.w.live.text())
        self.assertIn("Package python3", self.w.origin.text())
        self.shot("monitor-programs")
        with mock.patch.object(ui, "ask", return_value=False):
            self.w.end()
        self.assertIsNone(p.poll())
        with mock.patch.object(ui, "ask", return_value=True) as asked:
            self.w.end()
        self.assertEqual(p.wait(5), -signal.SIGTERM)
        self.assertIn("not saved", asked.call_args[0][2])
        self.w.refresh()
        self.assertIsNone(self.w.shown)
        self.assertIsNone(self.row(p.pid))

    def test_a_program_of_another_user_cannot_be_ended(self):
        """The key Delete also works where there is no button End."""
        p = self.child()
        self.w.tabs.setCurrentIndex(window.PROGRAMS)
        self.w.tree.setCurrentItem(self.row(p.pid))
        _, _, all_ = self.w.chosen()
        for each in all_:
            each.mine = False
        with mock.patch.object(ui, "ask", return_value=True) as asked, mock.patch.object(ui, "tell") as told:
            self.w.end()
        asked.assert_not_called()
        self.assertIn("another user", told.call_args[0][2])
        self.assertIsNone(p.poll())

    def test_the_way_from_a_connection_to_a_game(self):
        """Everything of a game has Steam's control group, but a row of its own."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for pid, name, parent, command in ((20, "steam", 1, ["steam"]), (21, "reaper", 20, ["reaper", "SteamLaunch", "AppId=7"]), (22, "game.exe", 21, ["game.exe"])):
            d = pathlib.Path(tmp.name, str(pid))
            d.mkdir()
            (d / "stat").write_text(stat(pid, name, parent, started=100 + pid))
            (d / "cmdline").write_bytes(b"".join(c.encode() + b"\0" for c in command))
            (d / "cgroup").write_text("0::/user.slice/app-steam@1.service\n")
        self.w.programs = model.Programs(tmp.name)
        self.w.programs.look()
        self.w.go_to((22, 122))
        self.assertEqual(self.w.shown, (os.getuid(), 21))
        self.assertFalse(self.w.everything.isChecked())

    def test_the_overview_counts_cores_and_not_threads(self):
        self.w.processor.processor.cores = {1, 2, 3}
        self.w.beat = 1
        self.w.take_load()
        self.assertTrue(self.w.values["Processor"][1].text().startswith("3 cores"))

    def test_details_follow_a_program_that_changes(self):
        p = self.child("import os; print('ready', flush=True); input(); os.execv('/usr/bin/sleep', ['python3', '100'])", stdin=subprocess.PIPE)
        self.addCleanup(p.stdin.close)
        p.stdout.readline()
        self.w.tabs.setCurrentIndex(window.PROGRAMS)
        self.w.refresh()
        self.w.tree.setCurrentItem(self.row(p.pid))
        self.wait(30, lambda: self.w.origin.text() != "…")
        self.assertIn("Package python3", self.w.origin.text())
        p.stdin.write(b"\n")
        p.stdin.flush()
        self.wait(30, lambda: self.w.refresh() or "coreutils" in self.w.origin.text())
        self.assertEqual(self.w.origin.text(), "Package coreutils")

    def test_a_program_that_refuses(self):
        p = self.child("import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('ready', flush=True); time.sleep(100)")
        p.stdout.readline()
        started = model.Programs().look()[p.pid].started
        with mock.patch.object(ui, "ask", return_value=True):
            self.w.send([(p.pid, started)], signal.SIGTERM)
            self.assertTrue(ending.alive(p.pid, started))
            self.w.insist("x", [(p.pid, started)])
        self.assertEqual(p.wait(5), -signal.SIGKILL)

    def test_another_program_with_the_same_number_is_safe(self):
        p = self.child()
        self.w.send([(p.pid, 12345)], signal.SIGKILL)
        time.sleep(.2)
        self.assertIsNone(p.poll())

    def test_connections(self):
        with socket.create_server(("0.0.0.0", 0)) as wide, socket.create_server(("127.0.0.1", 0)) as local, \
                socket.create_connection(local.getsockname()) as c:
            self.w.tabs.setCurrentIndex(window.NETWORK)
            t = self.w.links_table
            rows = {t.topLevelItem(i).text(2): t.topLevelItem(i).text(1) for i in range(t.topLevelItemCount())}
            self.assertEqual(rows[f"Port {wide.getsockname()[1]}"], "Open to the network")
            self.assertEqual(rows[f"Port {local.getsockname()[1]}"], "On this computer only")
            self.assertIn(str(wide.getsockname()[1]), self.w.doors_note.text())
            self.shot("monitor-network")
            self.w.search.setText(str(wide.getsockname()[1]))
            self.assertEqual(t.topLevelItemCount(), 1)
            self.w.go_to(t.topLevelItem(0).data(0, window.Role.UserRole))
            self.assertEqual(self.w.pages.currentIndex(), window.PROGRAMS)
            self.assertTrue(any("other computers" in x.text() for x in self.w.findChildren(QLabel)))
            c.close()

    def test_programs_without_a_window(self):
        p, q = self.child(), self.child()
        w = self.w
        w.open("memory")
        self.assertEqual((w.pages.currentIndex(), w.tree.sortColumn(), w.tree.header().sortIndicatorOrder()), (window.PROGRAMS, 2, window.Qt.SortOrder.DescendingOrder))
        self.assertRegex(w.in_use.text(), r"^[\d.]+ [GM]B of [\d.]+ [GM]B of memory in use$")
        w.windows.stop()             # KWin's answer would come in between
        w.windows.pids = {q.pid, 1}
        for each in w.programs.look().values():
            each.terminal, each.by_user = False, each.pid in (p.pid, q.pid)
        with mock.patch.object(window, "SOON", 0):
            w.refresh()
            self.assertIn("1 program without a window holds ", w.in_use.text())
            self.assertEqual(w.no_window.text(), "Without a window (1)")
            self.assertEqual((self.row(p.pid).text(4), self.row(q.pid).text(4)), (f"No window  ·  {p.pid}", str(q.pid)))
            w.no_window.setChecked(True)
            self.assertEqual(list(w.groups), [(p_.uid, p_.pid) if not p_.unit else (p_.uid, p_.unit) for p_ in [w.programs.all[p.pid]]])
            w.tree.setCurrentItem(self.row(p.pid))
            self.assertTrue(any("goes on without a window" in x.text() for x in w.findChildren(QLabel)))
            self.shot("monitor-memory")
            with mock.patch.object(ui, "ask", return_value=True):
                next(k for k in w.tree.findChildren(QShortcut) if k.key() == window.Qt.Key.Key_Delete).activated.emit()
            self.assertEqual(p.wait(5), -signal.SIGTERM)
            w.refresh()
            self.assertEqual((w.tree.topLevelItemCount(), w.no_window.isVisible()), (0, True))
            w.no_window.setChecked(False)
            self.assertFalse(w.no_window.isVisible())
        w.windows.pids = {1}
        w.refresh()
        self.assertNotIn(q.pid, [key[1] for key in w.alone], "a program that has just started may still open its window")
        w.windows.pids = None   # not KWin, or it does not answer
        with mock.patch.object(window, "SOON", 0):
            w.refresh()
        self.assertEqual((w.alone, w.no_window.isVisible()), ({}, False))

    @unittest.skipUnless(QDBusConnection.sessionBus().interface().isServiceRegistered("org.kde.KWin").value(), "needs KWin")
    def test_kwin_tells_who_has_a_window(self):
        single.Door().shown_by_another("valcon-monitor")   # KWin answers to the app's name
        self.w.open("programs")
        self.wait(30, lambda: self.w.windows.pids is not None)
        p = self.child("from PySide6.QtWidgets import *; a = QApplication([]); w = QLabel('Test'); w.show(); a.exec()")
        self.wait(60, lambda: p.pid in self.w.windows.pids)
        self.assertIn(p.pid, self.w.windows.pids)
        self.assertIn(os.getpid(), self.w.windows.pids)
        p.kill()
        self.wait(60, lambda: p.pid not in self.w.windows.pids)
        self.assertNotIn(p.pid, self.w.windows.pids)
        self.w.open("overview")
        self.assertIsNone(self.w.windows.pids)

    def test_search_and_selection_survive_updates(self):
        p = self.child()
        self.w.tabs.setCurrentIndex(window.PROGRAMS)
        self.w.tree.setCurrentItem(self.row(p.pid))
        shown = self.w.shown
        for column in range(5):
            self.w.tree.sortByColumn(column, window.Qt.SortOrder.AscendingOrder)
            self.w.refresh()
        self.assertEqual(self.w.shown, shown)
        self.w.search.setText("no such program")
        self.assertEqual(self.w.tree.topLevelItemCount(), 0)
        self.assertIsNone(self.w.shown)
        self.w.search.clear()
        self.assertGreater(self.w.tree.topLevelItemCount(), 0)

    def test_a_second_start_shows_the_open_window(self):
        door = single.Door()
        self.assertFalse(door.shown_by_another("valcon-monitor"))
        door.lead_to(self.w)
        for page in ("--network", "--no-such-page", "--traffic"):
            other = subprocess.Popen([sys.executable, "-c", START.replace("NAME", "valcon-monitor"), page], env=os.environ | {"PYTHONPATH": os.pathsep.join((sys.path[0], sys.path[-1]))})
            self.wait(30, lambda: other.poll() is not None)
            self.assertEqual(other.poll(), 0)
            self.assertEqual(self.w.pages.currentIndex(), window.TRAFFIC if page == "--traffic" else window.NETWORK)

    def test_starts_at_the_same_moment_give_one_window(self):
        """As when the user clicks an icon three times, because the computer is slow."""
        all_ = [subprocess.Popen([sys.executable, "-c", START.replace("NAME", "valcon-test"), f"--page{i}"], stdout=subprocess.PIPE, text=True,
                                 env=os.environ | {"PYTHONPATH": os.pathsep.join((sys.path[0], sys.path[-1]))}) for i in range(3)]
        said = [p.communicate(timeout=30)[0].split() for p in all_]
        self.assertEqual(sorted(map(len, said)), [0, 0, 3])
        self.assertEqual(len(set(sum(said, []))), 3, said)

    def test_it_is_light(self):
        self.w.tabs.setCurrentIndex(window.PROGRAMS)
        before = time.process_time()
        for _ in range(20):
            self.w.refresh()
        cost = (time.process_time() - before) / 20
        before = time.process_time()
        for _ in range(20):
            for pid in self.w.programs.all:
                with contextlib.suppress(OSError):
                    window.model.small_file(f"/proc/{pid}/stat")
        least = (time.process_time() - before) / 20
        print(f"\nOne update of the program list takes {cost * 1000:.1f} ms for {len(self.w.programs.all)} processes, "
              f"of which {least * 1000:.1f} ms are for reading what the kernel says about them")
        self.assertLess(cost, .002 + 10 * least)   # so the limit also fits a slow computer

    def test_nothing_runs_while_hidden(self):
        self.w.hide()
        self.assertFalse(self.w.clock.isActive())
        self.w.show()
        self.assertTrue(self.w.clock.isActive())
        self.w.clock.stop()   # from here on, the test is the clock
        self.wait(30, self.w.windowHandle().isExposed)
        self.w.cpu.values.clear()
        self.w.at = time.monotonic() - 1
        self.w.tick()
        self.assertEqual(len(self.w.cpu.values), 1)
        self.w.at -= 60
        self.w.tick()
        self.assertEqual(len(self.w.cpu.values), 0, "a minute is missing, so the chart starts again")
        self.w.tick()
        awake = time.clock_gettime
        with mock.patch.object(time, "clock_gettime", lambda which: awake(which) + 3600 * (which == time.CLOCK_BOOTTIME)):
            self.w.tick()    # the monotonic clock stands still while the computer sleeps
        self.assertEqual(len(self.w.cpu.values), 0)


if __name__ == "__main__":
    unittest.main()
