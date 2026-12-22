"""Compare two recordings of a startup: with the block off, where the probes must show, and with it on."""
import pathlib
import struct
import sys


def packets(path):
    """What left the machine, except what it takes to join a network: ARP, DHCP and IPv6 neighbour discovery."""
    data, found = open(path, "rb").read(), []
    at = 24
    while at + 16 <= len(data):
        size = struct.unpack("<I", data[at + 8:at + 12])[0]
        frame, at = data[at + 16:at + 16 + size], at + 16 + size
        if frame[6:9] != b"\x52\x54\x00" or frame[6:12] == b"\x52\x55\x0a\x00\x02\x02":  # sent by QEMU's side
            continue
        kind, body = frame[12:14], frame[14:]
        if kind == b"\x08\x06":
            continue
        if kind == b"\x08\x00":
            protocol, rest, to = body[9], body[(body[0] & 15) * 4:], ".".join(map(str, body[16:20]))
        else:
            protocol, rest, to = body[6], body[40:], body[24:40].hex()
            if protocol == 0:  # hop-by-hop header, used by multicast listener reports
                protocol, rest = rest[0], rest[8:]
            if protocol == 58 and rest[0] in range(131, 137) or protocol == 58 and rest[0] == 143:
                continue
        port = struct.unpack("!H", rest[2:4])[0]
        if protocol == 17 and port in (67, 547):
            continue
        found.append(f"protocol {protocol} to {to} port {port}")
    return found


work = pathlib.Path(sys.argv[1])
off, on = packets(work / "restart-off.pcap"), packets(work / "restart-on.pcap")
log = (work / "restart-on.log").read_text(errors="replace")
results = (("With the block off, a startup sends traffic", len(off) > 5, f"{len(off)} packets"),
           ("Restart with the block on: the network card is connected and the block is loaded",
            "eth0:connected" in log and "netdev valcon_privacy" in log, ""),
           ("Restart with the block on: nothing leaks", not on, "; ".join(on[:6]) or "no packets"))
for name, ok, detail in results:
    print("PASS" if ok else "FAIL", name + (f": {detail}" if detail else ""))
sys.exit(not all(ok for _, ok, _ in results))
