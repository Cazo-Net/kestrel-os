"""Finds devices and open ports. Runs in the sandbox, as root of nothing.

It reads one JSON object with "addresses" and "ports" from standard input, contacts those
addresses and no others, and prints one JSON object for each result. Which addresses are
approved was decided before; the engine cannot see the scope and never adds a target. It
opens ordinary connections, sends no exploits and logs in nowhere.
"""
import asyncio
import contextlib
import errno
import fcntl
import ipaddress
import json
import os
import re
import resource
import socket
import ssl
import struct
import sys
import time

from valcon_apps.wire import read_name

from .ports import FIND, TLS, WEB

WAIT = 1.0          # seconds for an answer
AT_ONCE = 200       # connections in progress; more can overload a home router
BATCH = 256         # addresses in one round, because the kernel remembers about a thousand neighbours
ASKING = 0x08 | 0x10   # NUD_DELAY, NUD_PROBE: the kernel knew this address before, and is not sure of it now
DOWN = {errno.EHOSTUNREACH, errno.ENETUNREACH, errno.EHOSTDOWN, errno.ETIMEDOUT, errno.EACCES, errno.EPERM, errno.ENETDOWN}


def say(kind, **what):
    print(json.dumps({"kind": kind, **what}), flush=True)


async def connect(address, port, wait=WAIT):
    """Return "open", "closed", "silent" or "down", and the connection if it is open."""
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    s = socket.socket(family, socket.SOCK_STREAM | socket.SOCK_NONBLOCK)
    try:
        await asyncio.wait_for(asyncio.get_running_loop().sock_connect(s, (address, port)), wait)
        return "open", s
    except TimeoutError:
        state = "silent"
    except OSError as e:
        state = "closed" if e.errno in (errno.ECONNREFUSED, errno.ECONNRESET) else "down" if e.errno in DOWN else "silent"
    s.close()
    return state, None


def neighbours():
    """The kernel's list of the local network: {address: (hardware address, state)}. /proc/net/arp has no states."""
    found = {}
    with contextlib.suppress(OSError), socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, socket.NETLINK_ROUTE) as s:
        s.settimeout(2)
        s.send(struct.pack("=IHHIIB11x", 28, 30, 0x301, 1, 0, socket.AF_INET))   # RTM_GETNEIGH, all of them
        while True:
            data = s.recv(1 << 16)
            while data:
                size, kind = struct.unpack_from("=IH", data)
                if kind != 28:   # RTM_NEWNEIGH. Anything else is the end.
                    return found
                state, at, part = struct.unpack_from("=H", data, 24)[0], 28, {}
                while at < size:
                    length, name = struct.unpack_from("=HH", data, at)
                    part[name] = data[at + 4:at + length]
                    at += (length + 3) & ~3
                mac = part.get(2, b"")   # NDA_LLADDR. NDA_DST is 1.
                if not state & (0x01 | 0x20) and len(mac) == 6 and any(mac):   # neither incomplete nor failed
                    address = socket.inet_ntoa(part[1])
                    if found.get(address, ("", ASKING))[1] & ASKING:   # two network cards can both know it
                        found[address] = mac.hex(":"), state
                data = data[(size + 3) & ~3:]
    return found


def has_neighbours(card):
    """Whether a network card asks for hardware addresses. The end of a VPN does not, so only an answer from a port shows a device there."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        found = fcntl.ioctl(s, 0x8913, struct.pack("16sH14x", card.encode(), 0))   # SIOCGIFFLAGS
    return not struct.unpack_from("H", found, 16)[0] & 0x80   # IFF_NOARP


def local_networks(path="/proc/net/route"):
    """Networks that this computer reaches without a router, and where devices have hardware addresses."""
    found = []
    try:
        with open(path) as f:
            for row in list(f)[1:]:
                part = row.split()
                if part[1] != "00000000" and not int(part[3], 16) & 2 and has_neighbours(part[0]):
                    where, mask = (ipaddress.ip_address(struct.pack("=I", int(part[i], 16))) for i in (1, 7))
                    found.append(ipaddress.ip_network(f"{where}/{mask}"))
    except (OSError, ValueError, IndexError):
        pass
    return found


def makers(macs, folder="/usr/share/ieee-data"):
    """Who made each network card, from the IEEE's list."""
    wanted, found = {}, {}
    for mac in macs:
        digits = mac.replace(":", "").upper()
        if int(digits[1], 16) & 2:
            found[mac] = "Private address, so the maker is hidden"
        else:
            wanted.setdefault(digits[:6], []).append(mac)
    try:
        with open(f"{folder}/oui.txt", encoding="utf-8", errors="replace") as f:
            for row in f:
                if row[11:20] == "(base 16)":
                    for mac in wanted.get(row[:6], ()):
                        found[mac] = row[20:].strip()
    except OSError:
        pass
    return found


async def ask(address, port, data, wait=WAIT):
    """Send one datagram to one device and return what that device answers."""
    loop = asyncio.get_running_loop()
    s = socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_DGRAM | socket.SOCK_NONBLOCK)
    try:
        s.connect((address, port))   # so that only this device can answer
        await loop.sock_sendall(s, data)
        return await asyncio.wait_for(loop.sock_recv(s, 4096), wait)
    except (OSError, TimeoutError):
        return b""
    finally:
        s.close()


async def mdns_name(address):
    """Ask the device itself for its name, as Apple, Linux and many smart devices give it."""
    where = ipaddress.ip_address(address).reverse_pointer
    question = b"".join(bytes([len(p)]) + p.encode() for p in where.split(".")) + b"\0" + struct.pack("!HH", 12, 1)
    data = await ask(address, 5353, struct.pack("!6H", 7, 0, 1, 0, 0, 0) + question)
    try:
        questions, answers = struct.unpack("!HH", data[4:8])
        at = 12
        for _ in range(min(questions, 5)):
            at = read_name(data, at)[1] + 4
        for _ in range(min(answers, 20)):
            _, at = read_name(data, at)
            kind, _, _, size = struct.unpack("!HHIH", data[at:at + 10])
            if kind == 12:
                return read_name(data, at + 10)[0].removesuffix(".local")
            at += 10 + size
    except (ValueError, IndexError, struct.error):
        pass
    return ""


async def windows_name(address):
    """Ask for the name that a Windows computer gives with NetBIOS."""
    data = await ask(address, 137, struct.pack("!6H", 7, 0, 1, 0, 0, 0) + b"\x20CK" + b"A" * 30 + b"\0" + struct.pack("!HH", 33, 1))
    try:
        for i in range(min(data[56], 20)):
            entry = data[57 + i * 18:75 + i * 18]
            if entry[15] == 0 and not entry[16] & 0x80:
                return entry[:15].decode("ascii", "replace").strip()
    except IndexError:
        pass
    return ""


async def dns_name(address):
    try:
        found = await asyncio.wait_for(asyncio.get_running_loop().getnameinfo((address, 0), socket.NI_NAMEREQD), 3)
        return found[0]
    except (OSError, TimeoutError):
        return ""


async def name(address):
    for name in await asyncio.gather(mdns_name(address), windows_name(address), dns_name(address)):
        if name:
            return name[:200]
    return ""


async def service(address, port, s):
    """What an open port says about itself. Closes s."""
    s.close()
    host = f"[{address}]" if ":" in address else address
    how = None
    if port in TLS:
        how = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        how.check_hostname, how.verify_mode = False, ssl.CERT_NONE   # it only looks, and sends nothing private
        how.minimum_version = ssl.TLSVersion.MINIMUM_SUPPORTED
        how.set_ciphers("ALL:@SECLEVEL=0")
    writer, data, tls = None, b"", ""
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(address, port, ssl=how, limit=1 << 16), 3)
        tls = writer.get_extra_info("ssl_object").version() if how else ""
        # Only web ports are spoken to. A printer would print whatever it is sent.
        if port in WEB or port in (443, 8443, 6443):
            writer.write(f"GET / HTTP/1.0\r\nHost: {host}\r\nUser-Agent: Valcon Network Scanner\r\nAccept: */*\r\n\r\n".encode())
        end = time.monotonic() + 3
        while len(data) < 30000 and time.monotonic() < end:
            more = await asyncio.wait_for(reader.read(8192), 2)
            if not more:
                break
            data += more
            if port not in WEB and port not in TLS:
                break
    except (OSError, TimeoutError, ValueError):
        pass   # what it said until then counts
    finally:
        if writer:
            writer.close()
    return describe(data.decode(errors="replace"), tls)


def describe(text, tls=""):
    parts = []
    if text.startswith("HTTP/"):
        head, _, body = text.replace("\r\n", "\n").partition("\n\n")
        server = re.search(r"^server:[ \t]*(.+)$", head, re.I | re.M)
        title = re.search(r"<title[^>]{0,200}>([^<]{1,200})", body, re.I)
        parts += [title[1]] if title else []
        parts += [server[1]] if server else []
        parts = parts or [head.split("\n")[0]]
    elif text:
        parts.append(re.split(r"[\r\n]", text.lstrip())[0] if text.strip() else "")
    if tls:
        parts.append(tls)
    return "  ·  ".join(" ".join(p.split())[:150] for p in parts if p.strip())


async def pool(jobs, size=AT_ONCE):
    """Run coroutines from an iterator, a limited number at a time."""
    jobs = iter(jobs)

    async def worker():
        for job in jobs:
            await job
    await asyncio.gather(*(worker() for _ in range(size)))


async def find(addresses):
    """Report the devices among the addresses. Returns them."""
    up, macs = set(), {}
    local = local_networks()

    async def knock(address, port):
        if address in up:
            return
        state, s = await connect(address, port)
        if s:
            s.close()
        if state in ("open", "closed"):
            up.add(address)

    for start in range(0, len(addresses), BATCH):
        batch = addresses[start:start + BATCH]
        # A device on the local network has to give its hardware address before anything else, so
        # two tries are enough there. Behind a router, only an answer from a port shows a device.
        near = {a for a in batch if any(ipaddress.ip_address(a) in n for n in local)}
        # The first try goes to every address, also to those that the kernel knows. It may forget
        # one of them during the search, and one of them may have left.
        began, known = time.monotonic(), set()
        for port in FIND[:2]:
            await pool(knock(a, port) for a in batch if a not in up and a not in known)
            known = {a for a, (_, state) in neighbours().items() if not state & ASKING}
        await pool(knock(a, p) for a in batch for p in FIND[2:] if a not in up and a not in near)
        # The kernel asks again for an address that it knew after five seconds, and gives up after three more.
        while time.monotonic() - began < 9 and any(state & ASKING and a in near and a not in up for a, (_, state) in neighbours().items()):
            await asyncio.sleep(.2)
        seen = {a: mac for a, (mac, state) in neighbours().items() if a in batch and (a in up or not state & ASKING)}
        owners = list(seen.values())
        for a, mac in seen.items():
            macs[a] = mac
            if owners.count(mac) <= 8:   # one card that answers for a whole network proves nothing
                up.add(a)
        makes = makers({macs[a] for a in batch if a in up and a in macs})
        for a in batch:
            if a in up:
                say("device", address=a, mac=macs.get(a, ""), maker=makes.get(macs.get(a), ""))
        say("progress", stage="find", done=min(start + BATCH, len(addresses)), of=len(addresses))
    return [a for a in addresses if a in up]


async def scan(devices, ports):
    async def ask_name(address):
        if found := await name(address):
            say("name", address=address, name=found)

    done, total, told = 0, len(devices) * len(ports), time.monotonic()
    tls_wait = asyncio.Semaphore(20)

    async def look(address, port):
        nonlocal done, told
        state, s = await connect(address, port)
        if state == "open":
            say("port", address=address, port=port, text="")
            async with tls_wait:
                if text := await service(address, port, s):
                    say("port", address=address, port=port, text=text)
        done += 1
        if time.monotonic() - told > .25:
            told = time.monotonic()
            say("progress", stage="ports", done=done, of=total)

    # Port by port and not device by device, so that no device gets everything at once.
    await asyncio.gather(pool((ask_name(a) for a in devices), 50), pool(look(a, p) for p in ports for a in devices))


async def main():
    job = json.load(sys.stdin)
    addresses = [str(ipaddress.ip_address(a)) for a in job["addresses"]]
    ports = [p for p in job["ports"] if type(p) is int and 0 < p < 65536]
    _, most = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(most, 4096), most))
    await scan(await find(addresses), ports)
    say("done")
    os._exit(0)   # a name server that does not answer would hold up a normal exit for many seconds


if __name__ == "__main__":
    asyncio.run(main())
