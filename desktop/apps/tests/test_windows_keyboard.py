"""Tests of the keyboard file for programs made with GTK 3: python3 test_windows_keyboard.py. No Wine, no screen."""
import pathlib
import struct
import sys
import tempfile
import unittest
from unittest import mock

LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))

from valcon_windows import keyboard

SHIFTS = dict(zip(keyboard.US, keyboard.US_SHIFT))


class File:
    """Reads the file as Windows and GTK 3 do."""

    def __init__(self, data, base=0x7654_0000):
        pe = struct.unpack_from("<I", data, 60)[0]
        assert data[:2] == b"MZ" and data[pe:pe + 4] == b"PE\0\0"
        self.machine, sections, _, _, _, size, self.kind = struct.unpack_from("<2H3I2H", data, pe + 4)
        top = pe + 24
        self.magic, self.wide = struct.unpack_from("<H", data, top)[0], struct.unpack_from("<H", data, top)[0] == 0x20B
        old = struct.unpack_from("<Q", data, top + 24)[0] if self.wide else struct.unpack_from("<I", data, top + 28)[0]
        self.memory = bytearray(struct.unpack_from("<I", data, top + 56)[0])
        places = [struct.unpack_from("<2I", data, top + (112 if self.wide else 96) + 8 * n) for n in range(16)]
        assert sections == 1 and size == (240 if self.wide else 224)
        _, used, at, raw, start = struct.unpack_from("<8s4I", data, top + size)
        assert start + raw == len(data) and at + used <= len(self.memory)
        self.memory[at:at + raw] = data[start:]
        self.base, self.moves = base, 0
        page, length = self.read("<2I", places[5][0])
        assert length == places[5][1]
        for n in range((length - 8) // 2):
            entry = self.read("<H", places[5][0] + 8 + 2 * n)[0]
            if entry >> 12:   # 10: an address of 64 bits, 3: of 32
                assert entry >> 12 == (10 if self.wide else 3)
                form, where = "<Q" if self.wide else "<I", page + (entry & 0xFFF)
                struct.pack_into(form, self.memory, where, self.read(form, where)[0] - old + base)
                self.moves += 1
        _, _, _, _, name, first, count, names, functions, name_list, orders = self.read("<2I2H7I", places[0][0])
        assert (first, count, names, self.read("<H", orders)[0]) == (1, 1, 1, 0)
        self.name, self.function = self.text(name), self.text(self.read("<I", name_list)[0])
        self.code = self.read("<I", functions)[0]

    def read(self, form, at):
        return struct.unpack_from(form, self.memory, at)

    def text(self, at):
        return self.memory[at:self.memory.index(b"\0", at)].decode()

    def address(self, at):
        """An address of 64 bits, also in the small file, as a place in the file."""
        return self.read("<Q", at)[0] - self.base

    def table(self):
        code = self.memory[self.code:self.code + 8]
        if self.wide:
            assert code[:3] == b"\x48\x8d\x05" and code[7] == 0xC3
            return self.code + 7 + struct.unpack_from("<i", code, 3)[0]
        assert code[0] == 0xB8 and code[5:] == b"\x31\xd2\xc3"
        return struct.unpack_from("<I", code, 1)[0] - self.base

    def letters(self):
        kinds, found = self.address(self.table() + 8), {}
        at, columns, size = self.address(kinds), *self.read("<2B", kinds + 8)
        assert (columns, size) == (2, 6) and self.read("<Q", kinds + 16) == (0,)
        while (key := self.memory[at]):
            found[key] = (self.memory[at + 1], *(None if c == keyboard.NONE else chr(c) for c in self.read("<2H", at + 2)))
            at += size
        return found


class X:
    """A stand-in for libX11 with some keyboards: a text of 47 letters without Shift, and one with."""

    def __init__(self, *boards):
        self.boards = boards

        def ask(_display, key, board, shift):
            return ord(self.boards[board][shift][keyboard.US_KEYS.index(key)]) if board < len(self.boards) else 0
        self.XkbKeycodeToKeysym = mock.Mock(side_effect=ask)


US = (keyboard.US, keyboard.US_SHIFT)
RUSSIAN = ("1234567890-=йцукенгшщзхъфывапролджэё\\ячсмитьбю.", '!"№;%:?*()_+ЙЦУКЕНГШЩЗХЪФЫВАПРОЛДЖЭЁ/ЯЧСМИТЬБЮ,')
GERMAN = ("1234567890ß´qwertzuiopü+asdfghjklöä^#yxcvbnm,.-", "!\"§$%&/()=?`QWERTZUIOPÜ*ASDFGHJKLÖÄ°'YXCVBNM;:_")


class Tests(unittest.TestCase):
    def files(self, us):
        return [File(keyboard.library(keyboard.letters(us), wide)) for wide in (True, False)]

    def test_both_sizes_are_libraries(self):
        for file, machine, magic, kind, moves in zip(self.files(True), (0x8664, 0x14C), (0x20B, 0x10B), (0x2022, 0x2102), (9, 10)):
            self.assertEqual((file.machine, file.magic, file.kind, file.moves), (machine, magic, kind, moves))
            self.assertEqual((file.name, file.function), ("kbdvalcon.dll", "KbdLayerDescriptor"))

    def test_shift_ctrl_and_alt(self):
        for file in self.files(True):
            at = file.address(file.table())
            held = file.address(at)
            self.assertEqual(file.read("<8B", held), (0x10, 1, 0x11, 2, 0x12, 4, 0, 0))
            self.assertEqual(file.read("<H4B", at + 8), (3, 0, 1, 15, 15))
            self.assertEqual(file.read("<Q", file.table() + 16), (0,))   # no dead keys

    def test_letters_of_the_united_states(self):
        for file in self.files(True):
            found = file.letters()
            self.assertEqual({found[key][1:] for key in found if 32 < key < 0x60 or key > 0x6F}, set(SHIFTS.items()))
            self.assertEqual((found[0x5A], found[0x32], found[0xBD]), ((1, "z", "Z"), (0, "2", "@"), (0, "-", "_")))
            self.assertEqual((found[0x65], found[0x6B], found[0x0D]), ((0, "5", None), (0, "+", "+"), (0, "\r", "\r")))

    def test_elsewhere_only_what_is_sure(self):
        for file in self.files(False):
            found = file.letters()
            self.assertFalse([key for key in found if key > 0x6F])
            self.assertEqual((found[0x5A], found[0x32]), ((1, "z", "Z"), (0, "2", None)))

    def test_whose_keyboard_is_that_of_the_united_states(self):
        cases = ((US,), True), ((US, RUSSIAN), True), ((RUSSIAN, US), True), ((GERMAN,), False), ((US, GERMAN), False), ((RUSSIAN,), False), ((), False)
        for boards, us in cases:
            self.assertIs(keyboard.is_us(X(*boards), None), us)

    def test_a_key_that_is_told_once(self):
        x = X(RUSSIAN, tuple("".join("\0" if a == b else a for a, b in zip(*both)) for both in zip(US, RUSSIAN)))
        self.assertTrue(keyboard.is_us(x, None))

    def test_numbers_of_languages(self):
        self.assertEqual(keyboard.numbers("de_DE.UTF-8"), [0x407, 0x409, 0x1000])
        self.assertEqual(keyboard.numbers("ar_EG.UTF-8"), [0x409, 0xC01, 0x1000])
        for odd in ("", "C", "en_DK.UTF-8", '"]\n[x', "../.."):
            self.assertEqual(keyboard.numbers(odd), [0x409, 0x1000])

    def test_written_once_for_each_keyboard(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict("os.environ", LANG="de_DE.UTF-8"):
            home = pathlib.Path(folder)
            for name in ("system32", "syswow64"):
                (home / ".wine/drive_c/windows" / name).mkdir(parents=True)
            told = []

            def wine(*command):
                told.append(text := pathlib.Path(command[-1]).read_text())
                if self.saved:
                    (home / ".wine/user.reg").write_text(text)
            self.saved = False
            keyboard.write(X(GERMAN), None, home, wine)   # ended before Wine saved it, so it is written again
            self.saved = True
            for board in (GERMAN, GERMAN, US, US):
                keyboard.write(X(board), None, home, wine)
            self.assertEqual(len(told), 3)
            self.assertIn('Keyboard Layouts\\00000407]\n"Layout File"="kbdvalcon.dll"', told[0])
            self.assertEqual({path.name for path in home.iterdir()}, {".wine"})
            for name, wide in (("system32", True), ("syswow64", False)):
                data = (home / ".wine/drive_c/windows" / name / "kbdvalcon.dll").read_bytes()
                self.assertEqual((File(data).wide, 0xBD in File(data).letters()), (wide, True))


if __name__ == "__main__":
    unittest.main()
