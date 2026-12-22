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
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from PySide6.QtWidgets import QApplication, QLabel

from valcon_apps import ui
from valcon_monitor import chart, model, window

app = QApplication([])


def stat(pid, name, parent=1, ticks=0, started=100, pages=10):
    rest = ["S", parent] + [0] * 9 + [ticks, 0] + [0] * 6 + [started, 0, pages] + [0] * 5
    return f"{pid} ({name}) " + " ".join(map(str, rest))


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
        self.process(70, "kwin_wayland", exe="/usr/bin/kwin_wayland")
        self.process(71, "kwin_wayland", exe="/tmp/kwin_wayland")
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

    def test_disks_are_not_counted_twice(self):
        from types import SimpleNamespace as S
        (self.root / "block/sda/device").mkdir(parents=True)
        load = model.Load(self.root)
        both = {"sda": S(r=5, w=1), "dm-0": S(r=5, w=1)}
        self.assertEqual(load.total(both, "block", "r", "w"), (5, 1))
        self.assertEqual(load.total({"lo": S(r=9, w=9), "vda": S(r=5, w=1)}, "block", "r", "w"), (5, 1))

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

    def test_overview(self):
        self.wait(30, lambda: len(self.w.cpu.values) > 2)
        self.assertGreaterEqual(len(self.w.cpu.values), 3)
        self.assertRegex(self.w.values["Memory"][0].text(), r"[\d.]+ [GM]B")
        self.w.cpu.pointer = self.w.network.pointer = 400
        self.shot("monitor-overview")

    def test_end_a_program(self):
        p = self.child()
        self.w.tabs.setCurrentIndex(1)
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

    def test_details_follow_a_program_that_changes(self):
        p = self.child("import os; print('ready', flush=True); input(); os.execv('/usr/bin/sleep', ['python3', '100'])", stdin=subprocess.PIPE)
        self.addCleanup(p.stdin.close)
        p.stdout.readline()
        self.w.tabs.setCurrentIndex(1)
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
            self.assertTrue(self.w.alive(p.pid, started))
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
            self.w.tabs.setCurrentIndex(2)
            t = self.w.links_table
            rows = {t.topLevelItem(i).text(2): t.topLevelItem(i).text(1) for i in range(t.topLevelItemCount())}
            self.assertEqual(rows[f"Port {wide.getsockname()[1]}"], "Open to the network")
            self.assertEqual(rows[f"Port {local.getsockname()[1]}"], "On this computer only")
            self.assertIn(str(wide.getsockname()[1]), self.w.doors_note.text())
            self.shot("monitor-network")
            self.w.search.setText(str(wide.getsockname()[1]))
            self.assertEqual(t.topLevelItemCount(), 1)
            self.w.go_to(t.topLevelItem(0).data(0, window.Role.UserRole))
            self.assertEqual(self.w.pages.currentIndex(), 1)
            self.assertTrue(any("other computers" in x.text() for x in self.w.findChildren(QLabel)))
            c.close()

    def test_search_and_selection_survive_updates(self):
        p = self.child()
        self.w.tabs.setCurrentIndex(1)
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

    def test_it_is_light(self):
        self.w.tabs.setCurrentIndex(1)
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


if __name__ == "__main__":
    unittest.main()
