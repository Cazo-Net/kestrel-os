"""Send one UDP packet the way scanners do: as a raw IP packet, or written straight to the network card.

"route ADDRESS" is the lab's router instead: it announces a route for one IPv6 address, as a hostile network can.
"""
import socket, struct, sys
kind = sys.argv[1]
if kind == "route":
    # A router advertisement that offers no default route, only the route information option.
    option = struct.pack("!BBBBI16s", 24, 3, 128, 0x08, 1800, socket.inet_pton(socket.AF_INET6, sys.argv[2]))
    s = socket.socket(socket.AF_INET6, socket.SOCK_RAW, socket.IPPROTO_ICMPV6)
    s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_HOPS, 255)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, b"eth1")
    s.sendto(struct.pack("!BBHBBHII", 134, 0, 0, 64, 0, 0, 0, 0) + option, ("ff02::1", 0, 0, socket.if_nametoindex("eth1")))
    sys.exit()
def checksum(b):
    s = sum(struct.unpack(f"!{len(b) // 2}H", b)); s = (s >> 16) + (s & 0xffff); return ~(s + (s >> 16)) & 0xffff
body = struct.pack("!HHHH", 7777, 7778 if kind == "bypass" else 7777, 16, 0) + b"raw-leak"
if kind == "ip":
    s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_UDP)
    s.sendto(body, ("203.0.113.80", 0))
else:
    head = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 36, 1, 0, 64, 17, 0, socket.inet_aton("10.44.0.85"), socket.inet_aton("203.0.113.80"))
    head = head[:10] + struct.pack("!H", checksum(head)) + head[12:]
    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
    if kind == "bypass":
        s.setsockopt(263, 20, 1)  # PACKET_QDISC_BYPASS
    s.bind(("eth0", 0))
    s.send(bytes.fromhex("525400000002525400000001") + b"\x08\x00" + head + body)
