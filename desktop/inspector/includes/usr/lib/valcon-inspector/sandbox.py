"""Take a private copy of a file and analyze it in an isolated process.

This side is trusted: it copies bytes and compares them, but never interprets the file's
contents. Interpretation happens in worker.py, inside a bubblewrap sandbox with no
network, no user files, nothing writable and no other programs.
"""
import fcntl
import hashlib
import json
import os
import selectors
import signal
import stat
import subprocess
import time

import catalogue

HERE = os.path.dirname(os.path.realpath(__file__))
ANALYZED = 128 << 20        # bytes of the file that are analyzed
OUTPUT = 4 << 20            # most a step may print
STEP_SECONDS = 40           # longest a step may take
CHUNK = 1 << 20

# Fixed in Linux; Python 3.13's os module does not name the first one.
MFD_NOEXEC_SEAL = 0x0008
SEALS = fcntl.F_SEAL_SEAL | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_WRITE


class InspectorError(Exception):
    """A reason that no report could be made, as a sentence for the user."""


class Snapshot:
    """A sealed copy in memory, so the original can be neither changed nor swapped."""

    def __init__(self, path, progress=lambda done, size: None):
        self.path = os.path.abspath(path)
        real = os.path.realpath(path)
        self.link_target = real if os.path.islink(path) else None
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        try:
            try:        # leaves the last-read time alone, but only the owner may ask for that
                source = os.open(real, flags | os.O_NOATIME)
            except PermissionError:
                source = os.open(real, flags)
        except OSError as e:
            raise InspectorError(f"The file could not be read: {e.strerror}.") from None
        try:
            before = os.fstat(source)
            if not stat.S_ISREG(before.st_mode):
                raise InspectorError("This is not an ordinary file, so there is nothing to analyze.")
            if before.st_size == 0:
                raise InspectorError("The file is empty.")
            self.fd = -1
            try:
                self._copy(source, before.st_size, progress)
                after = os.fstat(source)
            except BaseException:
                if self.fd >= 0:
                    self.close()
                raise
        except OSError as e:
            raise InspectorError(f"The file could not be read: {e.strerror}.") from None
        finally:
            os.close(source)
        self.modified, self.mode = before.st_mtime, before.st_mode
        self.changed = (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size)

    def _copy(self, source, expected, progress):
        flags = os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING
        try:
            self.fd = os.memfd_create("inspected-file", flags | MFD_NOEXEC_SEAL)
        except OSError:     # before Linux 6.3
            self.fd = os.memfd_create("inspected-file", flags)
        hashes = {n: hashlib.new(n, usedforsecurity=False) for n in ("sha256", "sha1", "md5")}
        self.size = self.analyzed = 0
        while chunk := os.read(source, CHUNK):
            for h in hashes.values():
                h.update(chunk)
            self.size += len(chunk)
            part = memoryview(chunk)[:ANALYZED - self.analyzed]
            while part:
                n = os.write(self.fd, part)
                self.analyzed += n
                part = part[n:]
            progress(self.size, max(expected, self.size))
        if not self.size:
            raise InspectorError("The file is empty.")
        self.hashes = {n: h.hexdigest() for n, h in hashes.items()}
        fcntl.fcntl(self.fd, fcntl.F_ADD_SEALS, SEALS)

    def read(self, offset, length):
        return os.pread(self.fd, length, offset)

    def close(self):
        os.close(self.fd)


# Libraries, all read-only. No /proc, /dev, /etc, /home or shell. Callers add the one
# program they need and end with "--remount-ro /".
BASE = [
    "/usr/bin/bwrap",
    "--unshare-all", "--unshare-user", "--disable-userns",
    "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--hostname", "inspector",
    "--clearenv", "--setenv", "LC_ALL", "C.UTF-8",
    "--ro-bind", "/usr/lib", "/usr/lib",
    "--ro-bind", "/usr/lib64", "/usr/lib64",
    "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
]
PYTHON = [
    "--uid", "65534", "--gid", "65534",
    "--ro-bind", "/usr/bin/python3", "/usr/bin/python3",
    "--ro-bind-try", "/usr/share/misc", "/usr/share/misc",
    "--ro-bind", HERE, "/inspector",
]


def command(step, argument=""):
    return [*BASE, *PYTHON, "--remount-ro", "/", "--chdir", "/",
            "/usr/bin/python3", "-I", "-B", "/inspector/worker.py", step, argument]


def launch(argv, snapshot, seconds, pass_fds=()):
    """Run a sandboxed program on the copy. Returns (problem or None, output, exit status)."""
    os.lseek(snapshot.fd, 0, os.SEEK_SET)
    debug = os.environ.get("VALCON_INSPECTOR_DEBUG")
    try:
        p = subprocess.Popen(argv, stdin=snapshot.fd, stdout=subprocess.PIPE, pass_fds=pass_fds,
                             stderr=None if debug else subprocess.DEVNULL, env={}, cwd="/")
    except OSError as e:
        raise InspectorError(f"The isolated environment could not start ({e.strerror}), "
                             "so the file was not analyzed.") from None
    out, end, problem = bytearray(), time.monotonic() + seconds, None
    with p, selectors.DefaultSelector() as selector:
        selector.register(p.stdout, selectors.EVENT_READ)
        while problem is None:
            if not selector.select(max(0, end - time.monotonic())):
                problem = "time"
                break
            chunk = os.read(p.stdout.fileno(), 65536)
            if not chunk:
                break
            out += chunk
            if len(out) > OUTPUT:
                problem = "output"
        if problem is None:
            try:
                p.wait(max(0.1, end - time.monotonic()))
            except subprocess.TimeoutExpired:
                problem = "time"
        if problem:
            p.kill()        # --die-with-parent ends everything inside as well
    # bwrap reports a signal inside the sandbox as 128 + its number.
    if problem is None and p.returncode - 128 in (signal.SIGXCPU, signal.SIGKILL):
        problem = "time"
    return problem, b"" if problem else bytes(out), p.returncode


def execute(step, snapshot, seconds=STEP_SECONDS, argument=""):
    """Run one step. Returns (problem or None, what it printed, not yet checked)."""
    problem, out, code = launch(command(step, argument), snapshot, seconds)
    if problem or code:
        return problem or "crash", {}
    try:
        result = json.loads(out)
    except (ValueError, RecursionError):
        return "output", {}
    if not isinstance(result, dict):
        return "output", {}
    problem = result.get("problem")
    return problem if problem in (None, "memory", "time", "error") else "output", result


def run_step(step, snapshot):
    """Run one step and check its result. Returns (problem or None, result)."""
    problem, result = execute(step, snapshot)
    try:
        return problem, checked(result, snapshot)
    except (ValueError, AttributeError, TypeError, KeyError):
        return "output", checked({}, snapshot)


# ── Checking what the sandbox printed ────────────────────────────────────

def clean(value, limit=300):
    """Text that is safe to show: control and invisible characters become visible codes."""
    out = []
    for c in str(value)[:limit + 1]:
        if c.isprintable():
            out.append(c)
        elif c in "\r\n\t":
            out.append(" ")
        else:
            n = ord(c)
            out.append(f"\\x{n:02x}" if n < 256 else f"\\u{n:04x}" if n < 65536 else f"\\U{n:08x}")
    text = "".join(out)
    return text if len(str(value)) <= limit else text[:limit] + "…"


def excerpt(raw):
    """Bytes as readable text, with dots for the rest. Reads UTF-16 text as text."""
    if len(raw) >= 8 and not any(raw[1::2]) and all(32 <= b < 127 for b in raw[0::2]):
        raw = raw[0::2]
    return "".join(chr(b) if 32 <= b < 127 else "·" for b in raw)


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("number out of range")
    return value


def checked(result, snapshot):
    """Keep only what fits the catalogue, and read claimed bytes from our own copy."""
    findings = []
    for f in result.get("findings", [])[:len(catalogue.FINDINGS)]:
        level, title, meaning = catalogue.FINDINGS[f["id"]]
        evidence = []
        for e in f["evidence"][:8]:
            if "offset" in e:
                offset = integer(e["offset"], 0, snapshot.analyzed)
                raw = snapshot.read(offset, integer(e["length"], 0, 200))
                if not raw:
                    continue
                evidence.append({"kind": "bytes", "offset": offset, "length": len(raw), "hex": raw[:32].hex(" "),
                                 "text": excerpt(raw), "note": clean(e.get("note", ""), 200)})
            else:
                evidence.append({"kind": "decoded", "where": clean(e["where"], 200), "text": clean(e["text"])})
        if evidence:
            findings.append({"id": f["id"], "level": level, "title": title, "meaning": meaning,
                             "evidence": evidence,
                             "evidence_total": max(len(evidence), integer(f["total"], 1, 1 << 40))})
    facts = [{"id": k, "label": catalogue.FACTS[k], "value": clean(v, 600)}
             for k, v in result.get("facts", [])[:20]]
    gaps = []
    for code, count in list(result.get("gaps", {}).items())[:len(catalogue.GAPS)]:
        text = catalogue.GAPS[code]
        gaps.append(text % f"{integer(count, 1, 1 << 40):,}" if "%s" in text else text)
    return {"findings": findings, "facts": facts, "gaps": gaps}
