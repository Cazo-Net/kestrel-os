"""A client's workspace: scans run in a sandbox that holds no other client's data."""
import fcntl
import ipaddress
import os
import re
import shutil
import socket
from pathlib import Path

from valcon_ai.engagement import Engagement
from valcon_ai.program import TEMPLATES
from valcon_ai.sandbox import PATH

HOME = "/home/tester"           # the home folder that a tool sees
TARGETS = "/tmp/targets.txt"    # and where it finds its targets
BLOCKED = "/tmp/blocked.yaml"   # what nuclei knows a server by that slowed or blocked it
# What the form for a new client asks, with an example of each. The order is that of valcon_ai.engagement.create.
FIELDS = (("Folder name", "northwind"), ("Client name", "Northwind Ltd"), ("Written permission", "Contract or letter, and its date"),
          ("Approved targets", "example.com *.example.com 203.0.113.0/24"), ("Excluded targets", "Optional"),
          ("First day", "2027-01-31, optional"), ("Last day", "2027-01-31, optional"))
# fingerprintx waits for ever for a server that breaks off in the middle of an answer. So it runs once for each port, which ends in time.
# A port that never answers takes it 65 seconds.
LONGEST = 120
EACH = f"""failed=0
while read -r target; do
    timeout -k 5 "$LONGEST" "$@" -t "$target" </dev/null; code=$?
    [ $code != 124 ] && [ $code != 137 ] || echo "gave up on $target"
    [ $code = 0 ] || [ $code = 124 ] || [ $code = 137 ] || failed=$code
done <{TARGETS}
exit $failed"""
API_KEY = ".config/valcon/api-key"   # for the CAZO server, and only the valcon command gets it
KEYS = ".config/subfinder/provider-config.yaml"  # the user's own keys for public sources


class Busy(Exception):
    """This client is already open in another window."""


def nameservers(path="/etc/resolv.conf"):
    """The system's DNS servers. Some tools would otherwise ask public ones about a client's names."""
    try:
        found = re.findall(r"^\s*nameserver\s+(\S+)", Path(path).read_text(), re.M)
    except OSError:
        return []
    servers = []
    for text in found:
        try:
            address = ipaddress.ip_address(text)
        except ValueError:
            continue
        if "%" not in text:  # the tools cannot use fe80::1%eth0
            servers.append(str(address))
    return servers


def ways(addresses):
    """This computer's own address on the way to each of these, or None where there is no way. To ask sends nothing."""
    found = {}
    for a in addresses:
        try:
            with socket.socket(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((a, 9))
                found[a] = "yes" if ":" in a else s.getsockname()[0]      # an IPv6 address of one's own changes by itself
        except OSError:
            found[a] = None
    return found


def hold(path, message):
    """Take the lock file at path for as long as this program runs, or raise Busy."""
    lock = open(path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        raise Busy(message) from None
    return lock


class Space(Engagement):
    """An engagement whose scans see the network, the programs and their own targets, and nothing else.

    A tool gets a home folder that belongs to this client, so caches and settings do not
    carry over from one client to the next. A tool that gets a key has an empty one. It cannot see the scope, the findings, other
    clients or the user's files.
    """

    def __init__(self, folder):
        super().__init__(folder)
        self.pins = {}      # name -> the addresses that a scan may find it at
        self.tool_home = self.folder / "tool-home"
        self.tool_home.mkdir(mode=0o700, exist_ok=True)
        self.lock = hold(self.folder / ".lock", f"{self.scope.client} is already open in another window")

    def close(self):
        self.lock.close()

    def wrap(self, number, argv):
        bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
        if not bwrap:
            raise OSError("bubblewrap is not installed, so scans cannot be isolated")
        # bubblewrap stays visible inside as process 1, so it starts without the user's environment too.
        args = ["/usr/bin/env", "-i", bwrap, "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try",
                "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
                "--ro-bind", "/usr", "/usr", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp"]
        for link in ("bin", "sbin", "lib", "lib64"):
            args += ["--symlink", f"usr/{link}", f"/{link}"]
        for name in ("resolv.conf", "hosts", "nsswitch.conf", "ssl", "services", "protocols", "alternatives"):
            args += ["--ro-bind-try", os.path.realpath(f"/etc/{name}"), f"/etc/{name}"]
        if self.pins:
            args += ["--ro-bind", str(self.hosts_file(number, self.pins)), "/etc/hosts"]
        key = {"subfinder": KEYS, "valcon": API_KEY}.get(argv[0])
        # A command that gets a key starts with an empty home, so nothing that an earlier tool left there can reach the key.
        args += ["--tmpfs", HOME] if key else ["--bind", str(self.tool_home), HOME]
        args += ["--ro-bind", str(self.list_file(number)), TARGETS]
        if argv[0] == "nuclei":
            args += ["--ro-bind", str(Path(__file__).with_name("blocked.yaml")), BLOCKED]
            # Its own checks of that kind would end others early, and no option leaves them out. An empty folder covers them.
            others = Path(TEMPLATES, "http/global-matchers")
            args += ["--tmpfs", str(others)] if others.is_dir() else []
        if key and (Path.home() / key).is_file():
            args += ["--ro-bind", str(Path.home() / key), f"{HOME}/{key}"]
        for name, value in (("PATH", PATH), ("HOME", HOME), ("TERM", "dumb"), ("LC_ALL", "C.UTF-8"),
                            ("HF_MAX_HOSTS", "10000000")):    # or the scanners read only 4096 names of the hosts file, and ask DNS for the rest. HF_LOAD_ALL would let the names expire after 5 minutes:
            args += ["--setenv", name, value]
        if argv[0] == "fingerprintx":
            args += ["--setenv", "LONGEST", str(LONGEST)]
            argv = ["sh", "-c", EACH, "sh", *(a for a in argv if a not in ("-l", TARGETS))]
        return [*args, "--chdir", "/tmp", "--", *argv]

    def run(self, number, argv, targets, timeout):
        """Run an approved scan in the sandbox. The record shows the command without the sandbox."""
        self.claim(number, targets)
        if self.pins and argv[0] == "naabu":
            self.address_list(number, targets, self.pins)
        quiet = shutil.which("valcon-quiet", path=PATH)  # pauses background work during the scan
        # bubblewrap ends with Recon, but it takes a while until it runs. Without setpriv, a crash before that would leave a scan that nobody can stop.
        return self._run(number, ["/usr/bin/setpriv", "--pdeathsig", "KILL", *([quiet] if quiet else []), *self.wrap(number, argv)], argv, targets, timeout)
