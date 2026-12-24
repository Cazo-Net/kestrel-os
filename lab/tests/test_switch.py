#!/usr/bin/env python3
"""Check what the switch says about small files of each kind. Needs only Python; no app is started."""
import importlib.util
import os
import pathlib
import struct
import sys
import tempfile
import unittest
import unittest.mock

sys.dont_write_bytecode = True   # the build copies these folders as they are
FOLDER = tempfile.TemporaryDirectory()
HERE = pathlib.Path(FOLDER.name)
os.environ["VALCON_SWITCH_MEMORY"] = str(HERE / "memory/apps.json")
LAB = pathlib.Path(__file__).resolve().parents[1] / "files/usr/lib/valcon-lab"


def load(name):
    spec = importlib.util.spec_from_file_location(name, LAB / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


switch, menu = load("switch"), load("menu")


def windows(machine=0x8664, flags=0x22, subsystem=2, dotnet=False):
    wide = machine != 0x14C
    header = bytearray(400)
    header[:4] = b"PE\0\0"
    struct.pack_into("<H", header, 4, machine)
    struct.pack_into("<H", header, 22, flags)
    struct.pack_into("<H", header, 24, 0x20B if wide else 0x10B)
    struct.pack_into("<H", header, 24 + 68, subsystem)
    struct.pack_into("<I", header, 24 + (112 if wide else 96) + 14 * 8, 0x2000 if dotnet else 0)
    return b"MZ" + bytes(58) + struct.pack("<I", 64) + bytes(header)


def linux(machine=62, bits=64, appimage=False):
    return b"\x7fELF" + bytes([2 if bits == 64 else 1, 1, 1, 0]) + (b"AI\2" if appimage else bytes(3)) + bytes(5) + struct.pack("<HH", 2, machine) + bytes(44)


def file(name, data):
    path = HERE / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class Look(unittest.TestCase):
    def test_windows(self):
        facts = switch.look(file("a/app.exe", windows()))
        self.assertEqual((facts["side"], facts["bits"], facts["dotnet"], facts["console"]), ("windows", 64, False, False))
        facts = switch.look(file("a/old.exe", windows(machine=0x14C, subsystem=3, dotnet=True)))
        self.assertEqual((facts["bits"], facts["dotnet"], facts["console"]), (32, True, True))

    def test_name_does_not_matter(self):
        self.assertEqual(switch.look(file("a/holiday.jpg", windows()))["side"], "windows")
        self.assertEqual(switch.look(file("a/setup.exe", b"only text"))["side"], "")

    def test_stops(self):
        for name, data in {"driver.sys": windows(subsystem=1), "part.dll": windows(flags=0x2022), "arm.exe": windows(machine=0xAA64),
                           "dos.exe": b"MZ" + bytes(200), "short.exe": b"MZ", "arm": linux(machine=183), "old": linux(machine=3, bits=32)}.items():
            with self.subTest(name):
                self.assertIn("stop", switch.look(file(f"b/{name}", data)))

    def test_linux(self):
        self.assertEqual(switch.look(file("a/app", linux()))["run"], "direct")
        self.assertEqual(switch.look(file("a/app.AppImage", linux(appimage=True)))["run"], "appimage")
        self.assertEqual(switch.look(file("a/app.deb", b"!<arch>\ndebian-binary   " + bytes(60)))["run"], "deb")

    def test_anticheat(self):
        game = file("game/game.exe", windows())
        self.assertNotIn("anticheat", switch.look(game))
        (HERE / "game/EasyAntiCheat").mkdir()
        self.assertEqual(switch.look(game)["anticheat"], "Easy Anti-Cheat")


class Memory(unittest.TestCase):
    def test_best_way_comes_first_also_after_a_rename(self):
        app = file("m/app.exe", windows() + b"memory")
        facts = switch.look(app)
        self.assertEqual(switch.ways(app, facts)[0][0], "Windows 10")
        switch.remember(app, facts, "Windows 7", True)
        moved = app.rename(HERE / "m/renamed.exe")
        known = switch.remembered()[switch.key(moved)]
        self.assertEqual((known["way"], known["worked"], known["opened"]), ("Windows 7", True, 1))
        self.assertEqual(switch.ways(moved, facts, known["way"])[0][0], "Windows 7")


class Attempt(unittest.TestCase):
    def worked(self, facts, typed):
        way = ("Windows 10", ["sh", "-c", "exit 3"], {}, None)
        with unittest.mock.patch.object(switch, "windows_on_screen", return_value=set()), \
                unittest.mock.patch.object(switch, "LOG", HERE / "log"), \
                unittest.mock.patch.dict(os.environ, {"DISPLAY": ":99"}), \
                unittest.mock.patch.object(sys, "stdout", **{"isatty.return_value": typed, "fileno.return_value": 1}):
            return switch.attempt(facts, way, HERE, [], lambda: None)[0]

    def test_an_error_before_any_window_is_a_failure(self):
        window, tool = {"side": "windows", "run": "exe", "console": False}, {"side": "windows", "run": "exe", "console": True}
        self.assertFalse(self.worked(window, typed=False))
        self.assertFalse(self.worked(window, typed=True))   # started in a terminal
        self.assertTrue(self.worked(tool, typed=True))      # a command-line tool's code is its answer


class Shortcut(unittest.TestCase):
    def test_target_and_arguments(self):
        target = b"C:\\Games\\play.exe\0"
        info = struct.pack("<7I", 28 + len(target), 28, 1, 0, 28, 0, 0) + target
        text = "--full".encode("utf-16-le")
        data = b"\x4c\0\0\0" + bytes(16) + struct.pack("<I", 2 | 32 | 128) + bytes(52) + info + struct.pack("<H", 6) + text
        found = menu.read_shortcut(data)
        self.assertEqual((found["target"], found["arguments"]), ("C:\\Games\\play.exe", "--full"))


if __name__ == "__main__":
    unittest.main()
