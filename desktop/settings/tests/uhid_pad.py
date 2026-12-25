#!/usr/bin/env python3
"""Connect a pretended game controller, to try Settings with it. For a test machine, as root.

    uhid_pad.py xbox | dualsense | stick | 8bitdo | steam

The kernel's uhid takes it for a real one, so its own drivers for controllers are used. The signal USR1 presses
some buttons and moves the sticks, and the next one lets go. The Steam Controller only starts after its Start
button was held, so it holds that too. It says when it is told to vibrate.
"""
import os
import signal
import struct
import sys
import time

CREATE, INPUT, OUTPUT, ASKED, ANSWER, TOLD, HEARD = 11, 12, 6, 9, 10, 13, 14
# An Xbox controller over Bluetooth: four 16-bit axes, two 10-bit triggers, the cross, 15 buttons, and vibration.
XBOX = bytes.fromhex(
    "05010905a1018501090109300931150027ffff00009502751081020932093595028102050209c5150026ff0395017510810209c48102050109391501"
    "25083500463b016614007504950181427504950115002500350045006500810305091901290f150025017501950f810215002500750195018103050f"
    "092185030997a1020997150025017504950191021500250091030970150025647508950491020950660110550e150026ff009501910209a791026500"
    "5500097c9102c0c0")
DUALSENSE = bytes.fromhex(
    "0600ff0901a1018501150026ff007508953f0921810285020922952f9102c0")
STICK = bytes.fromhex(
    "05010904a1010901a1000930093109350936150026ff03751095048102c005091901290c150025017501950c81029501810375038103c0")


# Valve's of 2026: only the reports that Linux' own driver looks at, one for settings and one for everything that is pressed.
STEAM = bytes.fromhex("0600ff0901a101150026ff0075088501953f0901b1028542953509028102c0")


def xbox(on):
    middle = 0x8000
    axes = (0xF000, 0x2000, middle, 0xE000) if on else (middle,) * 4
    return struct.pack("<B4HHHBHB", 1, *axes, 700 if on else 0, 0, 2 if on else 0, 0b1001 | 1 << 7 if on else 0, 0)[:17]


def dualsense(on):
    report = bytearray(64)
    report[:8] = bytes([1, 240, 30, 128, 220, 180, 0, 0] if on else [1, 128, 128, 128, 128, 0, 0, 0])
    report[8:10] = bytes([0x20 | 0x80 | 2, 0x02]) if on else bytes([8, 0])
    report[53] = 7   # the battery, in tenths
    return bytes(report)


def stick(on):
    return struct.pack("<4HH", *((900, 100, 512, 700) if on else (512,) * 4), 0b100101 if on else 0)


def steam(on):
    """X and Start, the left trigger half pulled, the left stick to the left, a finger on the left touchpad."""
    report = bytearray(54)
    report[0] = 0x42
    if on:
        report[2:6] = 0x40 | 0x04, 0, 0, 0x02
        struct.pack_into("<HHhh", report, 6, 16384, 0, -32767, 0)
        struct.pack_into("<hh", report, 18, 9000, 9000)
    return bytes(report)


KINDS = {"xbox": (5, 0x045E, 0x0B13, "Xbox Wireless Controller", XBOX, xbox),
         "dualsense": (3, 0x054C, 0x0CE6, "Sony Interactive Entertainment DualSense Wireless Controller", DUALSENSE, dualsense),
         "stick": (3, 0x1234, 0x0001, "Pretended flight stick", STICK, stick),
         "8bitdo": (5, 0x2DC8, 0x3012, "8BitDo Ultimate Wireless", XBOX, xbox),     # the same buttons as Xbox, but Linux' general driver
         "steam": (3, 0x28DE, 0x1302, "Valve Software Steam Controller", STEAM, steam)}


def main(kind):
    bus, vendor, product, name, about, report = KINDS[kind]
    file = os.open("/dev/uhid", os.O_RDWR)
    os.write(file, struct.pack("<I128s64s64sHHIIII4096s", CREATE, name.encode(), b"", b"aa:bb:cc:dd:ee:ff", len(about), bus, vendor, product,
                               0x0517, 0, about))
    state = {"on": False}

    def send():
        data = report(state["on"])
        os.write(file, struct.pack("<IH", INPUT, len(data)) + data)

    def turn(*_):
        state["on"] = not state["on"]
        send()
        if kind == "steam":
            time.sleep(0.6)
            send()
    signal.signal(signal.SIGUSR1, turn)
    started = False
    while True:
        event = os.read(file, 4380)
        what = struct.unpack_from("<I", event)[0]
        if what == ASKED:
            number, which = struct.unpack_from("<IB", event, 4)
            size = {5: 41, 9: 20, 0x20: 64}.get(which, 0)
            answer = bytes([which]) + bytes.fromhex("ffeeddccbbaa") + bytes(max(size - 7, 0))
            os.write(file, struct.pack("<IIHH", ANSWER, number, 0 if size else 5, size) + answer[:size])
        elif what == TOLD:
            os.write(file, struct.pack("<IIH", HEARD, struct.unpack_from("<I", event, 4)[0], 0))
        elif what == OUTPUT:
            print("told", event[4:16].hex(), flush=True)
        if what in (2, 4) and not started:   # started, or opened by someone
            started = True
        if started:
            send()


if __name__ == "__main__":
    main(sys.argv[1] if sys.argv[1:] else sys.exit(__doc__))
