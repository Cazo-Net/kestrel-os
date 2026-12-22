"""Send one UDP packet the way scanners do: as a raw IP packet, or written straight to the network card."""
import socket, struct, sys
kind = sys.argv[1]
def checksum(b):
    s = sum(struct.unpack(f"!{len(b) // 2}H", b)); s = (s >> 16) + (s & 0xffff); return ~(s + (s >> 16)) & 0xffff
body = struct.pack("!HHHH", 7777, 7778 if kind == "bypass" else 7777, 16, 0) + b"raw-leak"
if kind == "ip":
    s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_UDP)
    s.sendto(body, ("203.0.113.80", 0))
else:
    head = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 36, 1, 0, 64, 17, 0, socket.inet_aton("192.0.2.85"), socket.inet_aton("203.0.113.80"))
    head = head[:10] + struct.pack("!H", checksum(head)) + head[12:]
    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
    if kind == "bypass":
        s.setsockopt(263, 20, 1)  # PACKET_QDISC_BYPASS
    s.bind(("eth0", 0))
    s.send(bytes.fromhex("525400000002525400000001") + b"\x08\x00" + head + body)
