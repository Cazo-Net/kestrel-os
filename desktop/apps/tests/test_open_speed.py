#!/usr/bin/python3
"""How long Valcon thinks before a file opens: from "open this" until it hands over to the program's seal, to the store or to the usual app.

A test of time fails on a busy machine and passes on a fast one, so most of what is checked here is counted and not timed: how often the
whole file is read (a second for each GB), how many further programs are started on the way (10 ms for a second Python, and more for what
it loads), and which large modules are loaded. Each number is what the way costs today. A change that raises one makes every opening
slower, so raise it here only if that is meant.

One limit is timed: a tenth of a second, which is what people don't notice. It holds on a computer that starts Python as fast as the one
on which these ways were measured (12 ms), and it grows with the time that this computer needs for that, so a slow or busy test machine
passes too. The fastest of several runs counts, because everything else that the machine does only ever adds time.

The real commands under /usr/bin run, as tests/checks/run.py installs them, in a home of their own. Each run ends where Valcon hands over:
that is noted by a few lines that follow what Python does (HARNESS), and the program, the store's window or the app itself never starts.
"""
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest

home = tempfile.TemporaryDirectory(prefix="valcon-speed-")
HOME = pathlib.Path(home.name)
os.environ["HOME"] = str(HOME)
os.environ.pop("XDG_DATA_HOME", None)
sys.path.insert(0, "/usr/lib/valcon-apps")   # the installed copy, which the commands use too

from valcon_linux import apps as for_linux  # noqa: E402
from valcon_windows import apps as for_windows  # noqa: E402
from valcon_windows import look as windows_file  # noqa: E402
from valcon_windows import support  # noqa: E402

UNNOTICED = .1    # seconds: the limit for Valcon's own part of every opening
MEASURED_AT = .012   # seconds that "python3 -I -c pass" takes on the computer where the ways were measured
LARGE = 64 << 20  # bytes of the file with which readings are counted: more than Python reads for itself, so each reading shows
RUNS = 9
# What a file that is no program must never load, and what no opening may load before the store's window is asked for.
HEAVY = ("PySide6", "valcon_store.window", "valcon_store.hub", "gi.repository.Gtk")
FOR_PROGRAMS = ("valcon_windows.apps", "valcon_linux.apps", "hashlib", "json", "configparser")

HARNESS = r'''
import os, sys
marks, out = sys.argv[1].split(","), sys.argv[2]
sys.argv = sys.argv[3:]
before, started = set(sys.modules), []

def finish(how):
    with open("/proc/self/io") as file:
        read = next(line.split()[1] for line in file if line.startswith("rchar:"))
    with open(out, "w") as file:
        file.write("\n".join([f"end {how}", f"read {read}", *started, *(f"module {name}" for name in sorted(set(sys.modules) - before))]))
    os._exit(0)

def hook(event, args):
    if event == "os.exec":
        started.append(f"exec {os.fsdecode(args[0])}")
        finish("handed over")
    elif event == "subprocess.Popen":
        name = os.path.basename(os.fsdecode(args[0]))
        started.append(f"start {name}")
        if name in marks:
            finish("handed over")
    elif event in ("os.posix_spawn", "os.fork", "os.forkpty", "os.system"):
        started.append(f"start {event}")

sys.addaudithook(hook)
with open(sys.argv[0], encoding="utf-8") as file:
    code = compile(file.read(), sys.argv[0], "exec")
try:
    exec(code, {"__name__": "__main__", "__file__": sys.argv[0]})
except SystemExit as error:
    finish(f"ended {error.code}")
finish("ended")
'''


def program(path, size=1 << 20):
    """A program for Windows of this size: the least that counts as one, and no two alike."""
    optional = bytearray(240)
    struct.pack_into("<H", optional, 0, 0x20B)
    struct.pack_into("<H", optional, 68, 2)   # with a window
    data = b"MZ".ljust(60, b"\0") + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<2H3I2H", 0x8664, 0, 0, 0, 0, 240, 0x22) + bytes(optional)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as file:
        file.write(data + str(path).encode())
        file.truncate(size)
    return str(path)


def appimage(path, size=1 << 20):
    head = bytearray(b"\x7fELF\x02\x01\x01\0AI\x02".ljust(64, b"\0"))
    struct.pack_into("<2H", head, 16, 2, 62)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as file:
        file.write(bytes(head) + str(path).encode())
        file.truncate(size)
    return str(path)


def ran_for_windows(path):
    """This program ran here before, so a double click opens it without the store."""
    key = windows_file.key(path)
    app = for_windows.App(key)
    app.home.mkdir(parents=True)
    app.save(worked=True, name=pathlib.Path(path).stem, files=[key], alone=True)
    return path


def ran_for_linux(path):
    app = for_linux.of_file(path)
    (app.place / "app/squashfs-root").mkdir(parents=True)
    (app.place / "app/squashfs-root/AppRun").write_text("#!/bin/sh\n")
    app.save(worked=True, name=pathlib.Path(path).stem, everything=False)
    return path


class Speed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(home.cleanup)
        for needed in ("valcon-open", "valcon-store", "valcon-windows", "valcon-linux-app"):
            if not os.path.exists(f"/usr/bin/{needed}"):
                raise AssertionError(f"/usr/bin/{needed} is not here: this test runs the installed commands, start it with tests/checks/run.py")
        cls.harness = HOME / "harness.py"
        cls.harness.write_text(HARNESS)
        (HOME / "run").mkdir(mode=0o700)
        cls.env = {"HOME": str(HOME), "XDG_RUNTIME_DIR": str(HOME / "run"), "PATH": os.environ["PATH"], "LANG": "C.UTF-8",
                   **{name: os.environ[name] for name in ("DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS") if name in os.environ}}
        (support.PLACE / f"support-{support.VERSION}" / "home").mkdir(parents=True)   # Windows support counts as here
        cls.note = HOME / "Documents/notes.txt"
        cls.note.parent.mkdir()
        cls.note.write_text("words\n" * 2000)
        (HOME / "engagements/acme/work").mkdir(parents=True)
        (HOME / "engagements/acme/scope.toml").write_text('name = "acme"\n')

    def run_it(self, marks, *command, timed=False):
        """Run a command until it hands over. Returns what it did on the way, or only the seconds that it took."""
        out = HOME / "report"
        out.unlink(missing_ok=True)
        # Valcon's own modules are compiled when the image is built. Here they are not, so what Python compiles is kept for the next run.
        words = [sys.executable, "-I", "-X", f"pycache_prefix={HOME / 'compiled'}", str(self.harness), marks, str(out), *command]
        began = time.perf_counter()
        done = subprocess.run(words, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        took = time.perf_counter() - began
        if timed:
            return took
        self.assertTrue(out.exists(), done.stdout.decode(errors="replace")[-2000:])
        lines = out.read_text().splitlines()
        return {"end": lines[0].removeprefix("end "), "read": int(lines[1].split()[1]),
                "started": [line for line in lines[2:] if line.startswith(("exec ", "start "))],
                "modules": {line.split()[1] for line in lines[2:] if line.startswith("module ")}, "said": done.stdout.decode(errors="replace")[-2000:]}

    def loaded(self, report, names):
        """Which of these modules were loaded, or parts of them."""
        return sorted(name for name in report["modules"] if any(name == heavy or name.startswith(heavy + ".") for heavy in names))

    def nothing(self):
        return min(self.seconds(sys.executable, "-I", "-c", "pass") for _ in range(RUNS))

    @staticmethod
    def seconds(*words):
        began = time.perf_counter()
        subprocess.run(words, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return time.perf_counter() - began

    def in_time(self, name, marks, *command):
        """The fastest of several runs stays under what people don't notice, on this computer's own scale."""
        for patience in (1, 2, 4):   # a machine that is busy with other tests gets more runs before this one fails
            least = self.nothing()
            took = min(self.run_it(marks, *command, timed=True) for _ in range(RUNS * patience))
            limit = UNNOTICED * max(1, least / MEASURED_AT)
            if took <= limit:
                break
        print(f"{name}: {took * 1000:.0f} ms (limit {limit * 1000:.0f} ms, Python alone {least * 1000:.0f} ms)", file=sys.stderr)
        self.assertLessEqual(took, limit, f"{name}: Valcon's own part of opening it takes {took * 1000:.0f} ms, and people notice more than "
                                          f"{limit * 1000:.0f} ms here. Python alone starts in {least * 1000:.0f} ms on this computer.")

    def test_a_usual_file(self):
        """A document goes to its own app, and nothing that only programs need is loaded for it."""
        report = self.run_it("", "/usr/bin/valcon-open", str(self.note))
        self.assertEqual((report["end"], report["started"]), ("handed over", ["exec /usr/bin/xdg-open"]), report["said"])
        self.assertEqual(self.loaded(report, HEAVY + FOR_PROGRAMS), [])
        self.assertLess(report["read"], LARGE // 4)
        self.in_time("A usual file", "", "/usr/bin/valcon-open", str(self.note))

    def test_a_program_that_is_new(self):
        """A program that never ran here goes to the store, which first asks whether it is open already (busctl). Until then the file is read
        once at most, nothing else is started, and nothing of the store's window is loaded: also when valcon-open was asked."""
        for command in ("valcon-open", "valcon-store"):   # KDE leads an AppImage to the first, and a program for Windows to the second
            for make, name in ((program, "New.exe"), (appimage, "New.AppImage")):
                with self.subTest(command=command, name=name):
                    large = make(HOME / f"Downloads/new/large/{command}/{name}", LARGE)
                    report = self.run_it("busctl", f"/usr/bin/{command}", large)
                    self.assertEqual((report["end"], report["started"]), ("handed over", ["start busctl"]), report["said"])
                    self.assertLessEqual(report["read"] // LARGE, 1, "the whole file is read more than once")
                    self.assertEqual(self.loaded(report, HEAVY), [])
                    small = make(HOME / f"Downloads/new/small/{command}/{name}")
                    self.in_time(f"{name} that is new, through {command}", "busctl", f"/usr/bin/{command}", small)

    def test_a_program_that_ran_before(self):
        """A double click on a program that ran here before leads to its seal in the same process: no second start of Python, and the whole
        file is read once, however it was opened."""
        ways = (("valcon-store", program, ran_for_windows, "Tool.exe"), ("valcon-open", program, ran_for_windows, "Other.exe"),
                ("valcon-open", appimage, ran_for_linux, "Tool.AppImage"))
        for command, make, ran, name in ways:
            with self.subTest(command=command, name=name):
                large = ran(make(HOME / f"Downloads/ran/large/{command}/{name}", LARGE))
                report = self.run_it("bwrap", f"/usr/bin/{command}", large)
                self.assertEqual((report["end"], report["started"]), ("handed over", ["start bwrap"]), report["said"])
                self.assertEqual(report["read"] // LARGE, 1, "the whole file is read more than once, or not at all")
                self.assertEqual(self.loaded(report, HEAVY), [])
                small = ran(make(HOME / f"Downloads/ran/small/{command}/{name}"))
                self.in_time(f"{name} that ran before, through {command}", "bwrap", f"/usr/bin/{command}", small)

    def test_a_client_s_program(self):
        """A program in a client's folder goes to that client's workspace, before anything of it is read."""
        large = program(HOME / "engagements/acme/work/Thing.exe", LARGE)
        report = self.run_it("", "/usr/bin/valcon-open", large)
        self.assertEqual((report["end"], report["started"]), ("handed over", ["exec /usr/bin/valcon-client"]), report["said"])
        self.assertEqual((report["read"] // LARGE, self.loaded(report, HEAVY)), (0, []))
        self.in_time("A client's program", "", "/usr/bin/valcon-open", large)


if __name__ == "__main__":
    unittest.main()
