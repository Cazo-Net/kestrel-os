#!/usr/bin/env python3
"""Plug a pretended Razer mouse into this computer, to try Settings with it. For a test machine, as root.

    usb_mouse.py [NUMBER] [asleep]

NUMBER is its USB number, 007b without one. The kernel's vhci-hcd takes it for a real USB device, so all of it is
used: udev, hidraw, KWin, "razer" and the page. It says what it was told. Ctrl+C unplugs it.
"""
import pathlib
import socket
import struct
import subprocess
import sys

from test_razer import Fake, razer

ATTACH = pathlib.Path("/sys/devices/platform/vhci_hcd.0/attach")
# What the parts say about themselves: a mouse with a 90-byte message, and a keyboard.
MOUSE = bytes.fromhex("05010902a1010901a1000509190129051500250175019505810275039501810105010930093109381581257f75089503810606"
                      "00ff0902150025ff7508955ab102c0c0")
KEYS = bytes.fromhex("05010906a101050719e029e71500250175019508810219002965250081007508950681" "00c0")


def interface(number, protocol, report):
    return (struct.pack("<9B", 9, 4, number, 0, 1, 3, 1, protocol, 0) + struct.pack("<BBHBBBH", 9, 0x21, 0x111, 0, 1, 0x22, len(report))
            + struct.pack("<BBBBHB", 7, 5, 0x81 + number, 3, 8, 10))


class Usb:
    def __init__(self, product, asleep):
        self.fake = Fake(product, status=4 if asleep else 2)
        self.listens = razer.known()[product]["part"]
        self.reports = [MOUSE, KEYS, KEYS, MOUSE][:self.listens + 2]
        body = b"".join(interface(n, 2 if r is MOUSE else 1, r) for n, r in enumerate(self.reports))
        self.config = struct.pack("<BBHBBBBB", 9, 2, 9 + len(body), len(self.reports), 1, 0, 0xA0, 50) + body
        self.device = struct.pack("<BBHBBBBHHHBBBB", 18, 1, 0x200, 0, 0, 0, 64, 0x1532, int(product, 16), 0x200, 1, 2, 0, 1)

    def control(self, setup, data):
        """Answer a request, or return None to refuse it."""
        kind, request, value, index, size = struct.unpack("<BBHHH", setup)
        if request == 6 and kind == 0x80:
            what = {1: self.device, 2: self.config}.get(value >> 8)
            if value >> 8 == 3:
                words = ["", "Razer", "Pretended mouse"][value & 0xFF].encode("utf-16-le") if value & 0xFF else b"\x09\x04"
                what = bytes([2 + len(words), 3]) + words
            return what and what[:size]
        if request == 6 and kind == 0x81 and value >> 8 == 0x22:
            return self.reports[index][:size]
        if value == 0x300 and index == self.listens and kind == 0x21 and request == 9:
            print("told ", data[:16].hex(), flush=True)
            self.fake(None, razer.feature(3, 6), b"\0" + data)
            return b""
        if value == 0x300 and index == self.listens and kind == 0xA1 and request == 1:
            return self.fake(None, razer.feature(3, 7), bytes(91))[1:]
        return b"" if not kind & 0x80 else None

    def serve(self, line):
        waiting = set()
        while head := line.recv(48, socket.MSG_WAITALL):
            command, number, _device, inward, end = struct.unpack(">5I", head[:20])
            if command == 2:                      # the kernel doesn't wait any more
                old = struct.unpack(">I", head[20:24])[0]
                line.sendall(struct.pack(">5Ii24x", 4, number, 0, 0, 0, -104 if old in waiting else 0))
                waiting.discard(old)
                continue
            size = struct.unpack(">I", head[24:28])[0]
            data = line.recv(size, socket.MSG_WAITALL) if size and not inward else b""
            if end:
                waiting.add(number)               # nobody moves this mouse
                continue
            answer = self.control(head[40:48], data)
            line.sendall(struct.pack(">5IiI20x", 3, number, 0, 0, 0, -32 if answer is None else 0, len(answer or b"") if inward else size)
                         + (answer or b"" if inward else b""))


def main():
    product = next((a for a in sys.argv[1:] if a != "asleep"), "007b")
    subprocess.run(["modprobe", "vhci-hcd"], check=True)
    ours, theirs = socket.socketpair()
    ATTACH.write_text(f"0 {theirs.fileno()} 65538 3")
    theirs.close()
    Usb(product, "asleep" in sys.argv).serve(ours)


if __name__ == "__main__":
    main()
