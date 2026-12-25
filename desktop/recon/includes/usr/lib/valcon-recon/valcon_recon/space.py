"""A client's workspace: scans run in a sandbox that holds no other client's data."""
import fcntl
import ipaddress
import os
import re
import shlex
import shutil
from pathlib import Path

from valcon_ai.engagement import Engagement
from valcon_ai.sandbox import PATH
from valcon_ai.scope import Target

HOME = "/home/tester"           # the home folder that a tool sees
TARGETS = "/tmp/targets.txt"    # and where it finds its targets
PINNED = 4000                   # addresses in one hosts file. naabu, httpx and nuclei read 4096 lines of it, and ask DNS for the names after them
# What the form for a new client asks, with an example of each. The order is that of valcon_ai.cli.create.
FIELDS = (("Folder name", "northwind"), ("Client name", "Northwind Ltd"), ("Written permission", "Contract or letter, and its date"),
          ("Approved targets", "example.com *.example.com 203.0.113.0/24"), ("Excluded targets", "Optional"),
          ("First day", "2027-01-31, optional"), ("Last day", "2027-01-31, optional"))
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

    def parts(self, targets):
        """Split targets so that the addresses of each part fit in one hosts file. Yields (targets, their pins)."""
        part, pins, lines = [], {}, 0
        for text in targets if self.pins else ():
            host = Target(text).host
            found = self.pins.get(host, []) if isinstance(host, str) and host not in pins else []
            if lines + len(found) > PINNED and part:
                yield part, pins
                part, pins, lines = [], {}, 0
                found = self.pins.get(host, []) if isinstance(host, str) else []
            part.append(text)
            if found:
                pins[host] = found
                lines += len(found)
        yield part, pins

    def wrap(self, number, argv, pins=None, part=""):
        pins = self.pins if pins is None else pins
        bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
        if not bwrap:
            raise OSError("bubblewrap is not installed, so scans cannot be isolated")
        args = [bwrap, "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try",
                "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
                "--ro-bind", "/usr", "/usr", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp"]
        for link in ("bin", "sbin", "lib", "lib64"):
            args += ["--symlink", f"usr/{link}", f"/{link}"]
        for name in ("resolv.conf", "hosts", "nsswitch.conf", "ssl", "services", "protocols", "alternatives"):
            args += ["--ro-bind-try", os.path.realpath(f"/etc/{name}"), f"/etc/{name}"]
        if pins:
            args += ["--ro-bind", str(self.hosts_file(number, pins, part)), "/etc/hosts"]
        key = {"subfinder": KEYS, "valcon": API_KEY}.get(argv[0])
        # A command that gets a key starts with an empty home, so nothing that an earlier tool left there can reach the key.
        args += ["--tmpfs", HOME] if key else ["--bind", str(self.tool_home), HOME]
        args += ["--ro-bind", str(self.list_file(number, part)), TARGETS]
        if key and (Path.home() / key).is_file():
            args += ["--ro-bind", str(Path.home() / key), f"{HOME}/{key}"]
        for name, value in (("PATH", PATH), ("HOME", HOME), ("TERM", "dumb"), ("LC_ALL", "C.UTF-8")):
            args += ["--setenv", name, value]
        return [*args, "--chdir", "/tmp", "--", *argv]

    def run(self, number, argv, targets, timeout):
        """Run an approved scan in the sandbox. The record shows the command without the sandbox."""
        self.list_file(number).write_text("\n".join(targets) + "\n")
        quiet = shutil.which("valcon-quiet", path=PATH)  # pauses background work during the scan
        if sum(map(len, self.pins.values())) <= PINNED:
            command = self.wrap(number, argv)
        else:       # one part after the other. It fails if any of them does.
            script = "failed=0\n"
            for i, (part, pins) in enumerate(self.parts(targets), 1):
                self.list_file(number, f"-{i}").write_text("\n".join(part) + "\n")
                script += shlex.join(self.wrap(number, argv, pins, f"-{i}")) + " || failed=$?\n"
            command = ["/bin/sh", "-c", script + "exit $failed"]
        return self._run(number, [*([quiet] if quiet else []), *command], argv, targets, timeout)
