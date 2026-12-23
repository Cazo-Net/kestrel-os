#!/usr/bin/env python3
"""Plug a pretended USB printer into this computer, to see if it gets set up. For a test machine, as root.

    usb_printer.py MAKER MODEL LANGUAGES [VENDOR:PRODUCT]

Such as "Brother" "HL-2030 series" "PJL,HBP". What gets printed goes to /tmp/printed. Ctrl+C unplugs it.
"""
import pathlib
import socket
import struct
import subprocess
import sys

ATTACH = pathlib.Path("/sys/devices/platform/vhci_hcd.0/attach")
OUT = pathlib.Path("/tmp/printed")


class Printer:
    def __init__(self, maker, model, languages, number="04f9:0027"):
        self.words = ["", maker, model, "A1B2C3D4"]
        vendor, product = (int(n, 16) for n in number.split(":"))
        text = f"MFG:{maker};CMD:{languages};MDL:{model};CLS:PRINTER;".encode()
        self.says = struct.pack(">H", len(text) + 2) + text
        body = struct.pack("<9B", 9, 4, 0, 0, 2, 7, 1, 2, 0) + struct.pack("<BBBBHB", 7, 5, 1, 2, 64, 0) + struct.pack("<BBBBHB", 7, 5, 0x82, 2, 64, 0)
        self.config = struct.pack("<BBHBBBBB", 9, 2, 9 + len(body), 1, 1, 0, 0xC0, 1) + body
        self.device = struct.pack("<BBHBBBBHHHBBBB", 18, 1, 0x200, 0, 0, 0, 64, vendor, product, 0x100, 1, 2, 3, 1)

    def control(self, setup):
        """Answer a request, or return None to refuse it."""
        kind, request, value, _index, size = struct.unpack("<BBHHH", setup)
        if (kind, request) == (0x80, 6):
            what = {1: self.device, 2: self.config}.get(value >> 8)
            if value >> 8 == 3:
                words = self.words[value & 0xFF].encode("utf-16-le") if value & 0xFF else b"\x09\x04"
                what = bytes([2 + len(words), 3]) + words
            return what and what[:size]
        if kind == 0xA1:
            return {0: self.says, 1: b"\x18"}.get(request, b"")[:size]
        return b"" if not kind & 0x80 else None

    def serve(self, line):
        waiting = set()
        with OUT.open("wb") as printed:
            while head := line.recv(48, socket.MSG_WAITALL):
                command, number, _device, inward, end = struct.unpack(">5I", head[:20])
                if command == 2:                      # the kernel doesn't wait any more
                    old = struct.unpack(">I", head[20:24])[0]
                    line.sendall(struct.pack(">5Ii24x", 4, number, 0, 0, 0, -104 if old in waiting else 0))
                    waiting.discard(old)
                    continue
                size = struct.unpack(">I", head[24:28])[0]
                data = line.recv(size, socket.MSG_WAITALL) if size and not inward else b""
                if end and inward:
                    waiting.add(number)               # this printer has nothing to say
                    continue
                printed.write(data if end else b"")
                printed.flush()
                answer = b"" if end else self.control(head[40:48])
                line.sendall(struct.pack(">5IiI20x", 3, number, 0, 0, 0, -32 if answer is None else 0, len(answer or b"") if inward else size)
                             + (answer or b"" if inward else b""))


def main():
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    subprocess.run(["modprobe", "vhci-hcd"], check=True)
    ours, theirs = socket.socketpair()
    ATTACH.write_text(f"0 {theirs.fileno()} 65538 3")
    theirs.close()
    Printer(*sys.argv[1:]).serve(ours)


if __name__ == "__main__":
    main()
