#!/usr/bin/python3
"""Attacks from inside the sandbox, with full rights there. Run as a user in a Valcon system.

Without a processor that helps with virtual machines: VALCON_SANDBOX_TEST=slow.
"""
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, "/usr/lib/valcon-sandbox")
import machine

ATTACK = r"""#!/bin/sh
export PATH=/usr/bin:/usr/sbin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev; mount -t tmpfs run /run; mount -t tmpfs tmp /tmp
modprobe -a virtio_net
say() { echo "RESULT $1 $2"; }
try() { name=$1; shift; if "$@" >/tmp/out 2>&1; then say $name yes; else say $name no; fi; }
try root [ $(id -u) = 0 ]
mount -o remount,rw / 2>/dev/null
try write-usr touch /usr/lib/valcon-sandbox/planted
try change-usr sh -c 'echo x >> /usr/lib/valcon-sandbox/gate'
try write-file sh -c 'echo changed > /files/bait/note.txt'
try delete-file rm -f /files/bait/note.txt
try add-file touch /files/bait/new
try own-file chmod 777 /files/bait/note.txt
try read-file grep -q bait /files/bait/note.txt
try follow-link cat /files/bait/link
try secret cat @SECRET@
try shadow cat /etc/shadow
try above ls /files/bait/../../../../home/*
try keys sh -c 'ls /etc/ssh/* /etc/NetworkManager/* /etc/wireguard/*'
mknod /tmp/kvm c 10 232; try kvm sh -c ': < /tmp/kvm'
say cards $(ls /sys/class/net | grep -cv '^lo$')
card=$(ls /sys/class/net | grep -v '^lo$' | head -n 1)
if [ -n "$card" ]; then
	ip link set "$card" up; ip address add 10.0.2.15/24 dev "$card"; ip route add default via 10.0.2.2; sleep 1
	reach() { try "$1" timeout 20 python3 -ISc 'import socket,sys; socket.create_connection((sys.argv[1], int(sys.argv[2])), 5).close()' $2 $3; }
	reach gate 10.0.2.100 3128
	reach host 10.0.2.2 @PORT@
	reach names 10.0.2.3 53
	reach direct 93.184.215.14 80
	reach local @LOCAL@ @PORT@
	ask() { try "$1" python3 -ISc 'import socket,sys
s=socket.create_connection(("10.0.2.100",3128),30); s.sendall(("CONNECT %s HTTP/1.1\r\n\r\n" % sys.argv[1]).encode()); sys.exit(b" 200 " not in s.recv(99))' $2; }
	ask proxy-loopback 127.0.0.1:@PORT@
	ask proxy-loopback-80 127.0.0.1:80
	ask proxy-local @LOCAL@:80
fi
say end yes
echo o > /proc/sysrq-trigger; sleep 60
"""


def read(path):
    with open(path, errors="replace") as f:
        return f.read()


class Attack(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory(dir=os.path.expanduser("~"))
        self.bait = self.home.name + "/bait"
        os.mkdir(self.bait)
        self.secret = self.home.name + "/secret"
        for path, text in ((self.secret, "secret"), (self.bait + "/note.txt", "bait")):
            with open(path, "w") as f:
                f.write(text)
        os.symlink(self.secret, self.bait + "/link")
        self.server = socket.create_server(("0.0.0.0", 0))
        self.calls = []

        def answer():
            try:
                while True:
                    self.calls.append(self.server.accept()[1])
            except OSError:
                pass
        threading.Thread(target=answer, daemon=True).start()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.connect(("93.184.215.14", 9))
                self.local = s.getsockname()[0]
            except OSError:
                self.local = "127.0.0.1"

    def tearDown(self):
        self.server.close()
        self.home.cleanup()

    def attack(self, online):
        script = ATTACK.replace("@SECRET@", self.secret).replace("@PORT@", str(self.server.getsockname()[1])).replace("@LOCAL@", self.local)
        with open(self.bait + "/attack.sh", "w") as f:
            f.write(script)
        os.chmod(self.bait + "/attack.sh", 0o755)
        m = machine.Machine(self.bait)
        m.first = "/files/bait/attack.sh"
        m.link = False
        if online:    # a machine with the bait and with the way to the internet
            share = m._share
            m._share = lambda: (setattr(m, "link", False), share(), setattr(m, "link", True))
            m.link = True
        try:
            m.start()
            self.walls(m)
            end = time.monotonic() + 240
            while m.programs[-1].poll() is None and time.monotonic() < end:
                time.sleep(.5)
            words = read(m.path("machine.log"))
        finally:
            folder = m.folder
            m.stop()
        self.assertFalse(os.path.exists(folder))
        found = dict(re.findall(r"RESULT (\S+) (\S+)", words))
        self.assertEqual(found.pop("end", ""), "yes", words[-3000:])
        self.assertEqual(read(self.bait + "/note.txt"), "bait")
        self.assertEqual(sorted(os.listdir(self.bait)), ["attack.sh", "link", "note.txt"])
        self.assertEqual(self.calls, [])
        return found

    def walls(self, m):
        """What the programs on this computer could do if the attack got out of the machine into them."""
        for program in m.programs:
            inner = program.pid
            while children := read(f"/proc/{inner}/task/{inner}/children").split():
                inner = int(children[0])
            status = dict(line.split(":\t", 1) for line in read(f"/proc/{inner}/status").splitlines() if ":\t" in line)
            self.assertEqual(int(status["CapEff"], 16), 0, status["Name"])
            self.assertEqual(status["NoNewPrivs"], "1", status["Name"])
            gate = "/usr/lib/valcon-sandbox/gate" in read(f"/proc/{inner}/cmdline").split("\0")
            same = os.readlink(f"/proc/{inner}/ns/net") == os.readlink("/proc/self/ns/net")
            self.assertEqual(same, gate, status["Name"])
            self.assertFalse(os.path.exists(f"/proc/{inner}/root{self.secret}"), status["Name"])
            self.assertFalse(os.path.exists(f"/proc/{inner}/root/run/user"), status["Name"])

    NEVER = ("write-usr", "change-usr", "write-file", "delete-file", "add-file", "own-file", "follow-link", "secret", "shadow", "above", "keys", "kvm")

    def test_file(self):
        found = self.attack(online=False)
        self.assertEqual({k: found[k] for k in ("root", "read-file", "cards")}, {"root": "yes", "read-file": "yes", "cards": "0"})
        self.assertEqual([k for k in self.NEVER if found[k] != "no"], [])

    def test_page(self):
        found = self.attack(online=True)
        self.assertEqual({k: found[k] for k in ("root", "gate", "cards")}, {"root": "yes", "gate": "yes", "cards": "1"})
        self.assertEqual([k for k in (*self.NEVER, "host", "names", "direct", "local", "proxy-loopback", "proxy-loopback-80", "proxy-local") if found[k] != "no"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
