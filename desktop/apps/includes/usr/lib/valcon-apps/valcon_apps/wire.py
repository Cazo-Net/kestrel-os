"""Finds names in network messages: in the answers of name servers and at the start of TLS connections.

The messages come from other computers and can say anything. So a name only counts if it looks
like one, and a message that is cut off or makes no sense gives what was readable.
"""
import re
import socket
import struct

GOOD = re.compile(r"[a-z0-9_](?:[a-z0-9._-]{0,251}[a-z0-9_])?").fullmatch


def read_name(data, at, depth=0):
    """A DNS name, and where it ends."""
    parts = []
    while True:
        n = data[at]
        if n == 0:
            return ".".join(parts), at + 1
        if n & 0xC0 == 0xC0:
            if depth > 5:
                raise ValueError
            rest, _ = read_name(data, (n & 0x3F) << 8 | data[at + 1], depth + 1)
            return ".".join([*parts, rest]), at + 2
        parts.append(data[at + 1:at + 1 + n].decode(errors="replace"))
        at += 1 + n
        if len(parts) > 40:
            raise ValueError


def dns_answer(data):
    """The name that a program asked for, and the addresses that came back."""
    name, found = "", []
    try:
        flags, questions, answers = struct.unpack("!2xHHH", data[:8])
        if not flags & 0x8000 or questions != 1:
            return "", []
        name, at = read_name(data, 12)
        at += 4
        for _ in range(min(answers, 60)):
            _, at = read_name(data, at)
            kind, size = struct.unpack("!H6xH", data[at:at + 10])
            value = data[at + 10:at + 10 + size]
            if (kind, len(value)) in ((1, 4), (28, 16)):
                found.append(socket.inet_ntop(socket.AF_INET if kind == 1 else socket.AF_INET6, value))
            at += 10 + size
    except (ValueError, IndexError, struct.error):
        pass
    name = name.lower()
    return (name, found) if GOOD(name) else ("", [])


def tls_name(data):
    """The server that a program wants, from the first message of a TLS connection. Empty if the program hides it."""
    try:
        at = 43                                                # after the headers, the version and 32 random bytes
        at += 1 + data[at]                                     # a session to resume
        at += 2 + struct.unpack("!H", data[at:at + 2])[0]      # ciphers
        at += 1 + data[at] + 2                                 # compression, and the length of what follows
        while True:
            kind, size = struct.unpack("!HH", data[at:at + 4])
            if kind == 0:
                name = data[at + 9:at + 4 + size].decode(errors="replace").lower()
                return name if len(data) >= at + 4 + size and GOOD(name) else ""
            at += 4 + size
    except (IndexError, struct.error):
        return ""
