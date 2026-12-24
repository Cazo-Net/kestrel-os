"""How a connection is encrypted, in words. What the two sides agree on passes in the open, before the encryption begins."""
import re
from typing import NamedTuple

from valcon_apps.wire import ssh_line, tls_answer

VERSIONS = {0x0300: "SSL 3.0", 0x0301: "TLS 1.0", 0x0302: "TLS 1.1", 0x0303: "TLS 1.2", 0x0304: "TLS 1.3"}
GROUPS = {0x17: "P-256", 0x18: "P-384", 0x19: "P-521", 0x1D: "X25519", 0x1E: "X448", 0x11EB: "P-256 + ML-KEM-768", 0x11EC: "X25519 + ML-KEM-768",
          0x11ED: "P-384 + ML-KEM-1024", 0x200: "ML-KEM-512", 0x201: "ML-KEM-768", 0x202: "ML-KEM-1024", 0x6399: "X25519 + Kyber-768"}
QUANTUM = {0x11EB, 0x11EC, 0x11ED, 0x200, 0x201, 0x202, 0x6399}
GCM, BIG_GCM, CHACHA, CBC, BIG_CBC = "AES-128-GCM", "AES-256-GCM", "ChaCha20-Poly1305", "AES-128-CBC", "AES-256-CBC"
CIPHERS = {   # the cipher, and how the key was agreed on. TLS 1.3 says the latter elsewhere
    0x1301: (GCM, ""), 0x1302: (BIG_GCM, ""), 0x1303: (CHACHA, ""), 0x1304: ("AES-128-CCM", ""), 0x1305: ("AES-128-CCM-8", ""),
    0xC02B: (GCM, "ECDHE"), 0xC02F: (GCM, "ECDHE"), 0xC02C: (BIG_GCM, "ECDHE"), 0xC030: (BIG_GCM, "ECDHE"),
    0xCCA8: (CHACHA, "ECDHE"), 0xCCA9: (CHACHA, "ECDHE"), 0xCCAA: (CHACHA, "DHE"),
    0xC009: (CBC, "ECDHE"), 0xC013: (CBC, "ECDHE"), 0xC023: (CBC, "ECDHE"), 0xC027: (CBC, "ECDHE"),
    0xC00A: (BIG_CBC, "ECDHE"), 0xC014: (BIG_CBC, "ECDHE"), 0xC024: (BIG_CBC, "ECDHE"), 0xC028: (BIG_CBC, "ECDHE"),
    0x009E: (GCM, "DHE"), 0x009F: (BIG_GCM, "DHE"), 0x0033: (CBC, "DHE"), 0x0067: (CBC, "DHE"), 0x0039: (BIG_CBC, "DHE"), 0x006B: (BIG_CBC, "DHE"),
    0x009C: (GCM, "RSA"), 0x009D: (BIG_GCM, "RSA"), 0x002F: (CBC, "RSA"), 0x003C: (CBC, "RSA"), 0x0035: (BIG_CBC, "RSA"), 0x003D: (BIG_CBC, "RSA"),
    0x000A: ("3DES", "RSA"), 0x0016: ("3DES", "DHE"), 0xC008: ("3DES", "ECDHE"), 0xC012: ("3DES", "ECDHE"),
    0x0004: ("RC4", "RSA"), 0x0005: ("RC4", "RSA"), 0xC007: ("RC4", "ECDHE"), 0xC011: ("RC4", "ECDHE"),
    0x0001: ("none", "RSA"), 0x0002: ("none", "RSA"), 0x003B: ("none", "RSA"), 0xC006: ("none", "ECDHE"), 0xC010: ("none", "ECDHE")}


class Seal(NamedTuple):
    """What protects a connection."""
    name: str           # in short, such as "TLS 1.3"
    about: str = ""     # the cipher, and how the key was agreed on
    note: str = ""      # what that means, where it is not what one expects today
    safe: bool = True   # whether it is still considered safe

    @property
    def words(self):
        return "\n".join(filter(None, ("  ·  ".join(filter(None, (self.name, self.about))), self.note)))


GREETED = Seal("TLS", note="The server has not answered yet.")
QUIC = Seal("QUIC", "TLS 1.3")
OPEN = Seal("None", "HTTP", "Others on the way can read it.", False)


def from_tls(data):
    answer = tls_answer(data)
    if not answer:
        return Seal("TLS")
    version, number, group = answer
    cipher, agreed = CIPHERS.get(number, (f"cipher {number:04X}", ""))
    how = GROUPS.get(group) or (f"key exchange {group:04X}" if group else agreed)
    notes, safe = [], True
    if version < 0x0303:
        notes, safe = ["This version is old and no longer considered safe."], False
    if cipher in ("RC4", "3DES", "none"):
        notes, safe = [*notes, "This cipher protects nothing." if cipher == "none" else "This cipher is old and can be broken."], False
    if agreed == "RSA":
        notes.append("No forward secrecy: whoever gets the server's key later can read what was recorded today.")
    if group in QUANTUM:
        notes.append("The key exchange also resists quantum computers.")
    return Seal(VERSIONS.get(version, f"TLS {version:04X}"), "  ·  ".join(filter(None, (cipher, how))), " ".join(notes), safe)


def from_ssh(data):
    """The software is the other side's, when the line came from there."""
    version, software = ssh_line(data)
    old = bool(re.match(r"1\.(?!99)", version))
    return Seal(f"SSH {version[:1]}".strip(), software, "This version is old and no longer considered safe." if old else "", not old)
