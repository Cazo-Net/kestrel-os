"""A made-up network for the scanner's tests: a few devices in network namespaces, no way out.

    with Lab() as lab: ...

needs its own user and network namespace; enter() starts the program again inside one.
"""
import json
import os
import signal
import subprocess
import sys
import time

DEVICE = r"""
import socket, struct, sys, threading, time
address, *services = sys.argv[1:]
def tcp(port, text):
    s = socket.create_server(("0.0.0.0", port))
    def serve():
        while True:
            c, _ = s.accept()
            with c:
                c.settimeout(2)
                try:
                    if text.startswith("HTTP/"): c.recv(4096)
                    c.sendall(text.encode())
                except OSError: pass
    threading.Thread(target=serve, daemon=True).start()
def mdns(name):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("0.0.0.0", 5353))
    label = lambda n: b"".join(bytes([len(p)]) + p.encode() for p in n.split(".")) + b"\0"
    while True:
        q, who = s.recvfrom(4096)
        value = label(name)
        s.sendto(q[:2] + struct.pack("!5H", 0x8400, 1, 1, 0, 0) + q[12:] + b"\xc0\x0c" + struct.pack("!HHIH", 12, 1, 60, len(value)) + value, who)
for service in services:
    kind, _, value = service.partition("=")
    if kind == "mdns": threading.Thread(target=mdns, args=(value,), daemon=True).start()
    else: tcp(int(kind), value.encode().decode("unicode_escape"))
print("ready", flush=True)
time.sleep(1000)
"""


def enter():
    if os.environ.get("VALCON_LAB") != "1":
        os.execvpe("unshare", ["unshare", "--user", "--map-root-user", "--net", "--pid", "--fork", "--kill-child", "--mount-proc",
                               sys.executable, "-B", *sys.argv], os.environ | {"VALCON_LAB": "1"})


def ip(*args, inside=None):
    subprocess.run([*(["nsenter", "-t", str(inside), "-n"] if inside else []), "ip", *args], check=True)


class Lab:
    network = "10.9.0.0/24"
    own = "10.9.0.1"

    def __enter__(self):
        self.running = {}
        ip("link", "set", "lo", "up")
        # With an address of its own. Otherwise it takes that of a device, and forgets all devices when that one leaves.
        ip("link", "add", "br0", "address", "02:00:00:00:00:01", "type", "bridge")
        ip("addr", "add", f"{self.own}/24", "dev", "br0")
        ip("link", "set", "br0", "up")
        return self

    def add(self, last, mac, *services, silent=False):
        """Start a device at 10.9.0.last. A silent one answers for its address and to nothing else."""
        p = subprocess.Popen(["unshare", "-n", sys.executable, "-c", "import os, sys; sys.stdin.readline(); os.execv(sys.executable, sys.argv)",
                              "-c", DEVICE, f"10.9.0.{last}", *services], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        end = time.time() + 20
        while os.readlink(f"/proc/{p.pid}/ns/net") == os.readlink("/proc/self/ns/net") and time.time() < end:
            time.sleep(.01)
        ip("link", "add", f"v{last}", "type", "veth", "peer", "name", "eth0", "netns", str(p.pid))
        ip("link", "set", f"v{last}", "master", "br0", "up")
        ip("link", "set", "eth0", "address", mac, "up", inside=p.pid)
        ip("addr", "add", f"10.9.0.{last}/24", "dev", "eth0", inside=p.pid)
        if silent:
            # Debian's default would also drop questions for the address when no route leads back
            subprocess.run(["nsenter", "-t", str(p.pid), "-n", "sh", "-c", "for c in all eth0; do echo 0 > /proc/sys/net/ipv4/conf/$c/rp_filter; done"], check=True)
            ip("route", "add", "blackhole", f"{self.own}/32", inside=p.pid)
        p.stdin.write("\n")
        p.stdin.flush()
        p.stdout.readline()
        self.running[last] = p

    def remove(self, last, forget=False):
        """Unplug a device. The kernel goes on knowing it, unless it has to forget it, for another one at this address."""
        p = self.running.pop(last)
        p.send_signal(signal.SIGKILL)
        p.communicate()
        subprocess.run(["ip", "link", "del", f"v{last}"], stderr=subprocess.DEVNULL)
        if forget:
            subprocess.run(["ip", "neigh", "flush", "to", f"10.9.0.{last}"])

    def pause(self):
        """What the kernel knows of the devices is old now, as it is after a minute."""
        for n in json.loads(subprocess.run(["ip", "-j", "neigh"], capture_output=True, check=True).stdout):
            if "lladdr" in n:
                ip("neigh", "change", n["dst"], "lladdr", n["lladdr"], "dev", n["dev"], "nud", "stale")

    def __exit__(self, *_):
        for last in list(self.running):
            self.remove(last)
        ip("link", "del", "br0")
