"""Makes shortcuts such as Ctrl+S work in programs made with GTK 3 (Geany, Xournal++, GnuCash, Inkscape). Runs behind the seal, for inside.py.

Windows has a file kbd*.dll for each keyboard, with a table of the letter on each key. GTK 3 reads that table itself, and Wine has none, so
GTK knows no key that has a letter. This writes such a file, in both sizes that programs have, 32 and 64 bits. The table is made here, and
the only code in the file is one function that gives the table's address.

It is only about shortcuts. What the user types reaches GTK 3 in another way, already as letters of the right keyboard. That is why one table
serves nearly everybody: Wine names a key after its Latin letter or digit on each keyboard (Z is Z in German too). It names the other keys
as it finds room, so the table has these only where all Latin letters are as in the United States. Elsewhere they stay as they were.
"""
import ctypes
import locale
import os
import re
import struct

NAME = "kbdvalcon.dll"
VERSION = 1   # count up when the file would come out differently
KEYS = r"HKEY_LOCAL_MACHINE\System\CurrentControlSet\Control\Keyboard Layouts"
NOTES = r"HKEY_CURRENT_USER\Software\Valcon"   # where notes about settings are kept
NONE = 0xF000   # says that a key has no letter with Shift. GTK then takes the one without.
START, FILE_START = 0x1000, 0x200   # where the content is in memory and in the file
# The numbers that X has for the keys of these letters, from the top left. Then the names (virtual keys) that Windows has for the keys with signs.
US_KEYS = (*range(10, 22), *range(24, 36), *range(38, 50), *range(51, 62))
US = "1234567890-=qwertyuiop[]asdfghjkl;'`\\zxcvbnm,./"
US_SHIFT = '!@#$%^&*()_+QWERTYUIOP{}ASDFGHJKL:"~|ZXCVBNM<>?'
SIGNS = {";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF, "`": 0xC0, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE}


def is_us(x, display):
    """True if one of the user's keyboards is that of the United States, and each other one has no Latin letters, such as the Russian one."""
    x.XkbKeycodeToKeysym.restype = ctypes.c_ulong
    # A key that is the same on all of them is only told for the first.
    boards = [[[x.XkbKeycodeToKeysym(display, key, board, shift) or x.XkbKeycodeToKeysym(display, key, 0, shift) for key in US_KEYS]
               for shift in (0, 1)] for board in range(4)]
    us = [list(map(ord, US)), list(map(ord, US_SHIFT))]
    return us in boards and all(board == us or not any(chr(sign).isalpha() for sign in board[0] if sign < 128) for board in boards)


def letters(us):
    """Of each key: its name in Windows, whether Caps Lock matters, the letter, and that with Shift, or None."""
    keys = [(ord(big), 1, big.lower(), big) for big in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
    keys += [(ord(digit), 0, digit, US_SHIFT[US.index(digit)] if us else None) for digit in "0123456789"]
    keys += [(SIGNS[sign], 0, sign, US_SHIFT[US.index(sign)]) for sign in SIGNS if us]
    keys += [(0x60 + n, 0, str(n), None) for n in range(10)]   # the number pad
    others = {0x6A: "*", 0x6B: "+", 0x6D: "-", 0x6E: ".", 0x6F: "/", 8: "\b", 13: "\r", 27: "\x1b", 32: " "}
    return keys + [(key, 0, sign, sign) for key, sign in others.items()]


def library(keys, wide):
    """The bytes of the file. wide: for programs with 64 bits. The table is the same, as Windows with 64 bits has wide addresses in both."""
    base, body, addresses = 0x180000000 if wide else 0x10000000, bytearray(8), []

    def add(data):
        body.extend(bytes(-len(body) % 8) + data)
        return len(body) - len(data)

    def point(at, to):
        struct.pack_into("<Q", body, at, base + START + to)
        addresses.append(at)
    # The table, KBDTABLES in Microsoft's kbd.h: which keys are Shift, Ctrl and Alt, the letters without and with Shift, and nothing else.
    held = add(bytes((0x10, 1, 0x11, 2, 0x12, 4, 0, 0)))
    columns = add(struct.pack("<QH4B", 0, 3, 0, 1, 15, 15))   # nothing held: the first letter, Shift: the second, Ctrl: none
    chars = add(b"".join(struct.pack("<2B2H", key, caps, *(ord(c) if c else NONE for c in both)) for key, caps, *both in keys) + bytes(6))
    kinds = add(struct.pack("<Q2B6x", 0, 2, 6) + bytes(16))
    empty = add(bytes(16))
    table = add(struct.pack("<7QB7x2QI2B2xQ2I", *[0] * 10, 1 << 16, 0, 0, 0, 4, 0))
    point(columns, held)
    point(kinds, chars)
    for place, to in ((0, columns), (8, kinds), (24, empty), (32, empty), (48, empty), (64, empty), (72, empty)):   # 16 and 40 are for dead keys: none
        point(table + place, to)
    if wide:
        body[:8] = b"\x48\x8d\x05" + struct.pack("<i", table - 7) + b"\xc3"   # lea rax, [table]; ret
    else:
        body[:8] = b"\xb8" + struct.pack("<I", base + START + table) + b"\x31\xd2\xc3"   # mov eax, table; xor edx, edx; ret
        addresses.append(1)
    # The rest is what every such file has (Microsoft's "PE format"): the function's name, the addresses to change if it is loaded elsewhere, a head.
    name = add(NAME.encode() + b"\0")
    function = add(b"KbdLayerDescriptor\0")
    lists = add(struct.pack("<2IH", START, START + function, 0))
    exports = add(struct.pack("<2I2H7I", 0, 0, 0, 0, START + name, 1, 1, 1, START + lists, START + lists + 4, START + lists + 8))
    moves = b"".join(struct.pack("<H", (10 if wide else 3) << 12 | at) for at in sorted(addresses)) + bytes(len(addresses) % 2 * 2)
    moved = add(struct.pack("<2I", START, 8 + len(moves)) + moves)
    size = len(body)
    body.extend(bytes(-size % 512))
    places = [0] * 32
    places[0:2], places[10:12] = (START + exports, 40), (START + moved, 8 + len(moves))
    top = struct.pack("<H2x5I", 0x20B if wide else 0x10B, len(body), 0, 0, 0, START) + (b"" if wide else bytes(4))
    top += struct.pack("<Q2I6H4I2H" if wide else "<3I6H4I2H", base, START, 512, 6, 0, 0, 0, 6, 0, 0, 2 * START, FILE_START, 0, 2, 0x140)
    top += struct.pack("<4Q2I" if wide else "<6I", 1 << 20, 1 << 12, 1 << 20, 1 << 12, 0, 16) + struct.pack("<32I", *places)
    head = b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0"
    head += struct.pack("<2H3I2H", 0x8664 if wide else 0x14C, 1, 0, 0, 0, len(top), 0x2022 if wide else 0x2102) + top
    head += struct.pack("<8s6I2HI", b".text", size, START, len(body), FILE_START, 0, 0, 0, 0, 0x60000020)
    return head.ljust(FILE_START, b"\0") + bytes(body)


def numbers(language):
    """Under which numbers Wine may look for the keyboard. It goes by the language, not by the keyboard: de_DE.UTF-8 is 0407."""
    language = language.partition(".")[0].partition("@")[0]
    # English if the language isn't installed, and 1000 if Windows doesn't know it.
    return sorted({0x0409, 0x1000} | {number & 0xFFFF for number, name in locale.windows_locale.items() if name == language})


def noted(home, name):
    """The note that was written into the registry together with a setting, or None. Wine saves the registry only now and then, and a program
    can be ended before that. A note in a file of its own would then speak of a setting that is lost."""
    try:
        saved = (home / ".wine/user.reg").read_text("utf-8", "replace")
    except OSError:
        return None
    found = re.search(rf'^"Valcon {name}"="(.*)"$', saved, re.M)
    return found and found[1]


def write(x, display, home, wine):
    """Write the files, if the keyboard or the language changed. x is libX11, wine runs a command of Wine and returns its exit code."""
    us, places = is_us(x, display), numbers(os.environ.get("LANG", ""))
    wanted = repr((VERSION, us, places))
    if noted(home, "keyboard") == wanted:
        return
    for folder, wide in (("system32", True), ("syswow64", False)):
        file = home / ".wine/drive_c/windows" / folder / NAME
        new = file.with_suffix(".new")
        new.write_bytes(library(letters(us), wide))
        new.replace(file)   # a program that runs keeps the old one
    file = home / "keyboard.reg"
    file.write_text("\n".join(["REGEDIT4", "", *(f'[{KEYS}\\{number:08X}]\n"Layout File"="{NAME}"\n' for number in places),
                               f'[{NOTES}]\n"Valcon keyboard"="{wanted}"\n']))
    wine("regedit", "/S", str(file))
    file.unlink()
