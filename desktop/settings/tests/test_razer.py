#!/usr/bin/env python3
"""Whether "razer" says the same to each mouse as OpenRazer does, and what it does when a mouse doesn't answer."""
import importlib.machinery
import importlib.util
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("razer", str(PROGRAM / "razer"))
razer = importlib.util.module_from_spec(importlib.util.spec_from_loader("razer", loader))
loader.exec_module(razer)


def short(sent):
    return f"{sent[1:16].hex().rstrip('0')}~{sent[88]:02x}"


class Messages(unittest.TestCase):
    def test_same_as_openrazer(self):
        known, told = razer.known(), 0
        for line in (HERE.parent / "razer-messages.txt").read_text().splitlines():
            if line.startswith("#"):
                continue
            what, messages, mice = line.split(" | ")
            for product in mice.split():
                sent = []
                mouse = razer.Mouse("", known[product], None)
                mouse.ask = lambda message: sent.append(message) or bytes(80)
                name, _, value = what.partition("=")
                getattr(mouse, "set_" + name)(int(value)) if value else getattr(mouse, name)()
                self.assertEqual(" ".join(map(short, sent)), messages, (what, product))
                self.assertTrue(all(len(m) == 90 and m[0] == m[89] == 0 and not any(m[16:88]) for m in sent))
                told += 1
        self.assertGreater(told, 80 * 5)

    def test_table(self):
        for mouse in razer.known().values():
            self.assertTrue(mouse["numbers"][0])
            self.assertIn(mouse["part"], (0, 3))
            self.assertGreaterEqual(mouse["dots"], 2000)
            self.assertEqual(bool(mouse["rate"]), mouse["numbers"][1] is not False)


class Fake:
    """Stands in for the kernel: keeps what a mouse was told, and answers."""
    def __init__(self, product, busy=0, status=2):
        self.dots, self.step, self.battery, self.busy, self.status = 800, 1, 128, busy, status
        self.new, self.asked = razer.known()[product]["new"], None

    def __call__(self, _file, call, data):
        assert call >> 16 & 0x3FFF == 91 == len(data) and call >> 30 == 3 and call >> 8 & 0xFF == ord("H")
        if call & 0xFF == 6:
            self.asked, self.left = data[1:], self.busy
            return data
        if self.left:
            self.left -= 1
            return bytes([0, 1]) + bytes(89)
        asked = self.asked
        answer = bytearray(asked)
        answer[0] = self.status
        what = asked[6], asked[7]
        if what == (4, 5):
            self.dots = asked[9] << 8 | asked[10]
        elif what == (4, 0x85):
            answer[9:13] = [*divmod(self.dots, 256), *divmod(self.dots, 256)]
        elif what == (0, 5):
            self.step = asked[8]
        elif what == (0, 0x40):
            self.step = asked[9]
        elif what == (0, 0x85):
            answer[8] = self.step
        elif what == (0, 0xC0):
            answer[9] = self.step
        elif what == (7, 0x80):
            answer[9] = self.battery
        return b"\0" + bytes(answer)


class Computer(unittest.TestCase):
    """A computer with mice, made of files."""
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        (self.root / "hid").mkdir()
        (self.root / "dev").mkdir()
        for name, value in ("HID", self.root / "hid"), ("DEV", self.root / "dev"), ("SAVED", self.root / "keep/razer.json"):
            patch = mock.patch.object(razer, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for patch in mock.patch.object(razer.time, "sleep"), mock.patch.object(razer.fcntl, "flock"):
            patch.start()
            self.addCleanup(patch.stop)

    def plug(self, product, part, number, maker="1532"):
        inside = self.root / f"usb/{number}/0003:{maker}:{product.upper()}.{number:04X}"
        (inside / f"hidraw/hidraw{number}").mkdir(parents=True)
        (inside.parent / "bInterfaceNumber").write_text(f"{part:02x}\n")
        (self.root / "hid" / inside.name).symlink_to(inside)
        (self.root / f"dev/hidraw{number}").touch()
        return inside.name

    def with_kernel(self, fake):
        return mock.patch.object(razer.fcntl, "ioctl", fake)

    def test_only_the_part_that_listens(self):
        self.plug("0099", 0, 1)
        right = self.plug("0099", 3, 2)
        self.plug("0203", 0, 3)              # a keyboard
        self.plug("0078", 0, 4, "046d")      # another maker
        self.assertEqual([path for path, _ in razer.paths()], [right])

    def test_list_and_change(self):
        for product, rate in ("007b", 500), ("00c1", 4000):
            with self.subTest(product):
                self.setUp()
                path, fake = self.plug(product, 0, 1), Fake(product, busy=2)
                with self.with_kernel(fake):
                    self.assertEqual(razer.everyone()[0]["dots"], 800)
                    razer.change("dots", path, 3200)
                    razer.change("rate", path, rate)
                    said = razer.everyone()[0]
                self.assertEqual((said["dots"], said["rate"], said["battery"]), (3200, rate, 50))
                self.assertEqual(json.loads(razer.SAVED.read_text()), {product: {"dots": 3200, "rate": rate}})

    def test_refused(self):
        path = self.plug("0078", 0, 1)
        with self.with_kernel(Fake("0078")):
            for what, number in ("dots", 16100), ("dots", 50), ("rate", 8000), ("rate", 250):
                self.assertRaises(SystemExit, razer.change, what, path, number)
            self.assertRaises(SystemExit, razer.change, "dots", "../../0003:1532:0078.0001", 800)
        for words in [], ["dots", path], ["dots", path, "-5"], ["dots", path, "٣٢٠٠"], ["list", "x"]:
            self.assertRaises(SystemExit, razer.main, words)
        self.assertFalse(razer.SAVED.exists())

    def test_asleep(self):
        path = self.plug("007b", 0, 1)
        for fake in Fake("007b", status=4), Fake("007b", busy=99), mock.Mock(side_effect=OSError):
            with self.with_kernel(fake):
                self.assertEqual(razer.everyone(), [])
                self.assertRaises(SystemExit, razer.change, "dots", path, 800)
        self.assertFalse(razer.SAVED.exists())

    def test_restore(self):
        self.plug("0078", 0, 1)
        razer.SAVED.parent.mkdir()
        razer.SAVED.write_text(json.dumps({"0078": {"dots": 1200, "rate": 500}, "0099": {"dots": 1}}))
        fake = Fake("0078")
        with self.with_kernel(fake):
            razer.restore()
        self.assertEqual((fake.dots, fake.step), (1200, 2))
        with self.with_kernel(Fake("0078", status=4)):
            razer.restore()                  # gives up quietly


if __name__ == "__main__":
    unittest.main()
