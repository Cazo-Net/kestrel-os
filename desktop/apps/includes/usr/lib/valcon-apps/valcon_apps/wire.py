"""Reads the beginnings of network messages: names in the answers of name servers and in the greetings
of TLS connections, and which encryption the two sides agree on.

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


def tls_answer(data):
    """What a server chose in its first message: the version, the cipher and the key exchange, as numbers. None if that can't be read."""
    group = 0
    try:
        version = struct.unpack("!H", data[9:11])[0]
        at = 43
        at += 1 + data[at]                                     # the session
        cipher = struct.unpack("!H", data[at:at + 2])[0]
        at += 5                                                # the cipher, compression, and the length of what follows
    except (IndexError, struct.error):
        return None
    try:
        end = 9 + int.from_bytes(data[6:9])                    # another message can follow
        while at < end:
            kind, size = struct.unpack("!HH", data[at:at + 4])
            if kind in (43, 51) and size >= 2:
                value = struct.unpack("!H", data[at + 4:at + 6])[0]
                version, group = (value, group) if kind == 43 else (version, value)
            at += 4 + size
    except struct.error:
        pass                                                   # it was cut off, and what came before still counts
    return version, cipher, group


def ssh_line(data):
    """The version of SSH and the software, from the line that a connection begins with. Empty if there is none."""
    found = re.match(rb"SSH-([\d.]{1,8})-([!-~]{1,60})", data)
    return (found[1].decode(), found[2].decode()) if found else ("", "")
