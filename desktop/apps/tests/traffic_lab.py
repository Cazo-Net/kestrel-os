#!/usr/bin/env python3
"""Tries the traffic counter with real connections: sudo python3 traffic_lab.py

It loads the counter into the kernel, puts servers into a network namespace of their own, talks to
them, and compares what the monitor would show. Needs root, Linux with control groups version 2,
the counter (make -C ../traffic), openssl, sshd, ssh, iproute2 and python3-psutil. Nothing of it
stays, and nothing leaves this computer.
"""
import os
import pathlib
import signal
import socket
import subprocess
import sys
import tempfile
import time
import types

HERE = pathlib.Path(__file__).resolve().parents[1]
LIB = HERE / "includes/usr/lib/valcon-apps"
sys.path[:0] = [str(LIB)]
sys.dont_write_bytecode = True
# The names and numbers need no windows. Only plain() comes from the module for them.
sys.modules["valcon_apps.ui"] = types.SimpleNamespace(plain=lambda text, limit=300: " ".join(str(text).split())[:limit])

from valcon_monitor import model, traffic  # noqa: E402

SPACE, HOST, FAR = "valcon-far", "10.99.0.1", "10.99.0.2"
GROUPS = next(p for p in ("/sys/fs/cgroup/unified", "/sys/fs/cgroup") if os.path.exists(f"{p}/cgroup.controllers"))
failed = []


def run(*words, **how):
    return subprocess.run(words, check=how.pop("check", True), **how)


def check(what, good, got=""):
    print("ok  " if good else "FAIL", what, "" if good else got, flush=True)
    if not good:
        failed.append(what)


def main():
    children, tmp = [], tempfile.TemporaryDirectory()
    top = pathlib.Path(tmp.name)
    os.chmod(top, 0o755)

    def far(*words, **how):
        """A server on the other side."""
        children.append(subprocess.Popen(["ip", "netns", "exec", SPACE, *words], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **how))
    try:
        run("ip", "netns", "add", SPACE)
        run("ip", "link", "add", "valcon-a", "type", "veth", "peer", "name", "valcon-b", "netns", SPACE)
        for words in (("addr", "add", f"{HOST}/24", "dev", "valcon-a"), ("link", "set", "valcon-a", "up")):
            run("ip", *words)
        for words in (("addr", "add", f"{FAR}/24", "dev", "valcon-b"), ("link", "set", "valcon-b", "up"), ("link", "set", "lo", "up")):
            run("ip", "-n", SPACE, *words)
        run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=x", "-keyout", top / "k", "-out", top / "c", capture_output=True)
        run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", top / "host")
        for port, how in ((1443, ()), (1444, ("-tls1", "-cipher", "DEFAULT@SECLEVEL=0")), (1445, ("-tls1_2", "-cipher", "AES256-GCM-SHA384"))):
            far("openssl", "s_server", "-accept", str(port), "-key", top / "k", "-cert", top / "c", "-www", *how)
        far(sys.executable, "-m", "http.server", "8000", "-d", str(top / "nothing"), "-b", FAR)
        os.makedirs("/run/sshd", exist_ok=True)
        far("/usr/sbin/sshd", "-D", "-e", "-f", "/dev/null", "-h", top / "host", "-p", "2222")
        far(sys.executable, "-c", "import socket\ns = socket.create_server(('', 4444))\nwhile True: s.accept()[0].recv(99)")

        door = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        door.bind(str(top / "door"))
        door.listen()
        os.dup2(door.fileno(), 3, inheritable=True)
        # With no more rights than the service has
        counter = subprocess.Popen(["setpriv", "--reuid", "65534", "--regid", "65534", "--clear-groups", "--inh-caps", "-all,+bpf,+net_admin",
                                    "--ambient-caps", "+bpf,+net_admin", "--bounding-set", "-all,+bpf,+net_admin", HERE / "traffic/valcon-traffic",
                                    HERE / "traffic/traffic.bpf.o", GROUPS], pass_fds=[3], env=os.environ | {"LISTEN_FDS": "1"})
        children.append(counter)
        there = traffic.Counter(str(top / "door"))
        seen = traffic.Traffic(model.Programs(), model.Apps(), model.Load())

        def watch(seconds, until=lambda: False):
            end = time.monotonic() + seconds
            while time.monotonic() < end and not until():
                for message in there.read():
                    seen.take(message)
                time.sleep(.005)
        watch(20, lambda: seen.beat >= 2)
        check("The counter counts", seen.beat >= 2)

        def link(port):
            return next((x for x in seen.log if x.port == port and x.address == FAR), None)

        def talk(port, *words):
            before = time.monotonic()
            process = subprocess.Popen(words, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            watch(5, lambda: link(port))
            wait = time.monotonic() - before
            watch(3, lambda: link(port) and link(port).ended)
            process.kill()
            process.wait()
            return link(port), wait

        client = ("openssl", "s_client", "-servername", "shop.example", "-connect")
        new, wait = talk(1443, *client, f"{FAR}:1443")
        check("A new connection shows within half a second", wait < .5, wait)
        check("TLS 1.3 is recognized, with its cipher and key exchange", new.seal and new.seal.name == "TLS 1.3" and "AES-256-GCM  ·  X25519" in new.seal.about, new.seal)
        check("The name from the greeting is shown", new.place == "shop.example", new.place)
        check("Its end is known", new.ended and 0 < new.ended - new.began < 2, (new.began, new.ended))
        old, _ = talk(1444, *client, f"{FAR}:1444", "-tls1", "-cipher", "DEFAULT@SECLEVEL=0")
        check("TLS 1.0 is recognized as unsafe", old.seal and (old.seal.name, old.seal.safe) == ("TLS 1.0", False), old.seal)
        plain, _ = talk(1445, *client, f"{FAR}:1445", "-cipher", "AES256-GCM-SHA384")
        check("A connection without forward secrecy says so", plain.seal and "forward secrecy" in plain.seal.note, plain.seal)
        web, _ = talk(8000, "curl", "-s", f"http://{FAR}:8000/")
        check("HTTP at an unusual port is recognized as open", web.encryption() == "None", web.seal)
        check("The program that has ended by now has its name", web.app.title == "curl", web.app.title)
        shell, _ = talk(2222, "ssh", "-F", "none", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-p", "2222", f"x@{FAR}")
        check("SSH is recognized, with the software of the server", shell.seal and shell.seal.name == "SSH 2" and "OpenSSH" in shell.seal.about, shell.seal)
        raw, _ = talk(4444, "bash", "-c", f"exec 3<>/dev/tcp/{FAR}/4444; echo x >&3; sleep .3")
        check("A few bytes of something unknown are noticed", raw.encryption() == "Not known", raw.encryption())
        shut, _ = talk(9, "bash", "-c", f"exec 3<>/dev/tcp/{FAR}/9")
        check("A refused connection is shown as refused", shut.fate() == "Refused", (shut.fate(), shut.bytes, shut.packets))
        check("One that lasted less than 50 ms has its length", shut.ended and 0 < shut.ended - shut.began < .05, shut.ended)

        ours = subprocess.Popen(["openssl", "s_server", "-accept", "51443", "-key", top / "k", "-cert", top / "c", "-www"], stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        children.append(ours)
        watch(1)
        caller = subprocess.Popen(["ip", "netns", "exec", SPACE, *client, f"{HOST}:51443"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        children.append(caller)
        watch(3, lambda: caller.poll() is not None)
        watch(1)
        calls = [x for x in seen.log if x.port == 51443 and x.incoming]
        check("Someone who connects to this computer is one connection, with its end and encryption",
              len(calls) == 1 and calls[0].ended and calls[0].encryption() == "TLS 1.3" and calls[0].app.title == "openssl",
              [(x.app.title, x.ended, x.encryption(), x.bytes) for x in calls])

        count = 300
        many = f"import socket\nfor _ in range({count}): socket.create_connection(('%s', %d)).close()"
        answer = "import socket\ns = socket.create_server(('', 44555), backlog=500)\nwhile True: s.accept()[0].recv(99)"
        children.append(subprocess.Popen([sys.executable, "-c", answer], stdin=subprocess.DEVNULL))
        watch(1)
        for what, port, incoming, words in (("made", 4444, False, []), ("accepted", 44555, True, ["ip", "netns", "exec", SPACE])):
            caller = subprocess.Popen([*words, sys.executable, "-c", many % (HOST if incoming else FAR, port)])
            children.append(caller)
            before = len(seen.log)
            watch(10, lambda: caller.poll() is not None)
            watch(1.5)
            found = [x for x in list(seen.log)[before:] if x.port == port and x.incoming == incoming]
            check(f"{count} connections {what} in a moment are all there, each with its end", len(found) == count and all(x.ended for x in found),
                  (len(found), sum(1 for x in found if x.ended)))
    finally:
        for child in reversed(children):
            child.send_signal(signal.SIGTERM)
        for child in children:
            child.wait()
        run("ip", "netns", "del", SPACE, check=False)
        run("ip", "link", "del", "valcon-a", check=False, stderr=subprocess.DEVNULL)
        tmp.cleanup()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
