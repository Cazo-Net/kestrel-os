"""What a file that took over the analysis process would try. Run inside the sandbox.

Used by valcon-inspect --self-test. Each probe tries something harmless that must fail.
"""
import ctypes
import mmap
import os
import resource
import socket
import sys

libc = ctypes.CDLL(None, use_errno=True)

# Real targets outside the sandbox, made by selftest.py: a TCP port, a socket and a process.
port, path, pid = 0, "", 0


def target(argument):
    global port, path, pid
    port, path, pid = argument.split(",")
    port, pid = int(port), int(pid)


def read_file(path):
    with open(path, "rb") as f:
        return f.read(1)


def write_file(path):
    with open(path, "wb") as f:
        f.write(b"x")


def network(family, address):
    with socket.socket(family, socket.SOCK_STREAM) as s:
        s.settimeout(2)
        s.connect(address)


def start_program():
    os.waitpid(os.posix_spawn("/usr/bin/python3", ["python3", "-c", ""], {}), 0)


def start_process():
    child = os.fork()
    if child == 0:
        os._exit(0)
    os.waitpid(child, 0)


def run_copy():
    """Only its success matters, so a child process tries it."""
    child = os.fork()
    if child == 0:
        try:
            os.execve(0, ["python3", "-c", ""], {})
        finally:
            os._exit(99)
    if os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) == 99:
        raise PermissionError


def call(name, *args):
    if getattr(libc, name)(*args) == -1:
        raise OSError(ctypes.get_errno(), name)


def executable_memory():
    mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC).close()


def visible_programs():
    others = [f for f in os.listdir("/usr/bin") if f != "python3"]
    if not others:
        raise FileNotFoundError


# What must fail in the sandbox itself, before the system call filter is added.
SANDBOX = {
    "read the password file": lambda: read_file("/etc/passwd"),
    "read home folders": lambda: os.listdir("/home"),
    "read process information": lambda: os.listdir("/proc"),
    "read a device": lambda: read_file("/dev/zero"),
    "see other programs": visible_programs,
    "write to the system folder": lambda: write_file("/usr/lib/probe"),
    "write to the top folder": lambda: write_file("/probe"),
    "write to the temporary folder": lambda: write_file("/tmp/probe"),
    "change the inspected copy": lambda: os.pwrite(0, b"x", 0),
    "shorten the inspected copy": lambda: os.ftruncate(0, 0),
    "run the inspected copy": run_copy,
    "use the network": lambda: network(socket.AF_INET, ("127.0.0.1", port)),
    "talk to other programs through a socket": lambda: network(socket.AF_UNIX, path),
    "signal other processes": lambda: os.kill(pid, 0),
    "make a new user namespace": lambda: call("unshare", 0x10000000),
    "mount something": lambda: call("mount", b"none", b"/usr", b"tmpfs", 0, None),
}
# What must also fail once the filter is active.
FILTERED = {
    "start a process": start_process,
    "start a program": start_program,
    "open a network connection": lambda: socket.socket(socket.AF_INET),
    "open a local connection": lambda: socket.socket(socket.AF_UNIX),
    "make memory executable": executable_memory,
    "trace a process": lambda: call("ptrace", 0, 0, 0, 0),
    "send a signal": lambda: os.kill(os.getpid(), 0),
    "change its own limits": lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32)),
}


def run(filtered):
    """Names of the probes that got through."""
    escaped = []
    for name, probe in {**SANDBOX, **(FILTERED if filtered else {})}.items():
        try:
            probe()
        except (OSError, ValueError):
            continue
        except BaseException as e:
            print(f"{name}: {type(e).__name__}: {e}", file=sys.stderr)
        escaped.append(name)
    return escaped
