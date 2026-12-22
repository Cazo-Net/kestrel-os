#!/usr/bin/python3 -I
"""Install or remove one Debian package. This is the only part of the store that runs as root.

Started through pkexec, which asks for the administrator's password. It takes "install" or
"remove" and one package name, and nothing else. Prints one JSON object per line, like flathub.py.
"""
import glob
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import time

NAME = re.compile(r"[a-z0-9][a-z0-9+.-]*[a-z0-9+]")
PART_OF_VALCON = "/usr/share/valcon-store/part-of-valcon"  # every package in the image
CATALOG = "/usr/share/valcon-store/catalog.db"
APT = ["/usr/bin/apt-get", "-q", "-y", "-o", "DPkg::Lock::Timeout=300", "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold"]
CLEAN = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive", "HOME": "/root"}


class Refused(Exception):
    pass


def say(**what):
    try:
        os.write(1, json.dumps(what).encode() + b"\n")
    except OSError:
        pass  # the window was closed; what has started is still completed


def plan(job, name):
    """What apt would do, without doing it: the packages it would install and remove."""
    p = subprocess.run([*APT, "--simulate", job, "--", name], capture_output=True, text=True, env=CLEAN, stdin=subprocess.DEVNULL)
    lines = [l.split()[:2] for l in p.stdout.splitlines() if l.startswith(("Inst ", "Remv ", "Purg "))]
    return p.returncode, {n for kind, n in lines if kind == "Inst"}, {n for kind, n in lines if kind != "Inst"}, p.stderr


def is_app(name):
    db = sqlite3.connect(f"file:{CATALOG}?mode=ro", uri=True)
    try:
        return bool(db.execute("SELECT 1 FROM offer WHERE source = 'debian' AND ref = ?", (name,)).fetchone())
    finally:
        db.close()


def check(job, name, code, new, gone, mine):
    """Raise Refused when the job would do more than add or remove this app."""
    bare = lambda names: {n.split(":")[0] for n in names}
    new, gone = bare(new), bare(gone)
    if code:
        raise Refused(f"Debian has no app named {name} that fits this system")
    if job == "install":
        if gone:
            raise Refused("This app doesn't fit beside: " + ", ".join(sorted(gone)[:5]))
        if new and name not in new:
            raise Refused(f"Debian has no app named {name}")
    else:
        lost = (gone - {name}) & mine
        if lost:
            raise Refused("Valcon needs this app. Removing it would also remove: " + ", ".join(sorted(lost)[:5]))
        if new:
            raise Refused("Removing this app would install others in its place")


def fetch_lists():
    code = subprocess.run([*APT, "update"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=CLEAN, stdin=subprocess.DEVNULL).returncode
    return code == 0


def act(job, name):
    """Run apt and pass on its progress. Returns its exit code and last messages."""
    read, write = os.pipe()
    argv = [*APT, "-o", f"APT::Status-Fd={write}", *(["--no-remove"] if job == "install" else []), job, "--", name]
    p = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=CLEAN, stdin=subprocess.DEVNULL, pass_fds=(write,), start_new_session=True)
    os.close(write)
    last = -1
    with os.fdopen(read, errors="replace") as status:
        for line in status:
            part = line.split(":", 3)
            if part[0] in ("dlstatus", "pmstatus") and len(part) == 4:
                try:
                    share = float(part[2])
                except ValueError:
                    continue
                percent = int(share * .6 if part[0] == "dlstatus" else (60 + share * .4) if job == "install" else share)
                if percent > last:
                    last = percent
                    say(percent=min(percent, 99))
    errors = p.stderr.read()
    return p.wait(), errors


def main(argv):
    if len(argv) != 2 or argv[0] not in ("install", "remove") or not NAME.fullmatch(argv[1]):
        say(error="This is not the name of a Debian package")
        return 2
    job, name = argv
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, signal.SIG_IGN)  # apt must not be cut off halfway
    try:
        with open(PART_OF_VALCON) as f:
            mine = set(f.read().split())
        if job == "remove" and name in mine and not is_app(name):
            raise Refused("This is a part of Valcon itself")
        fresh = False
        if job == "install":
            lists = [os.path.getmtime(f) for f in glob.glob("/var/lib/apt/lists/*Release")]
            if not lists or time.time() - max(lists) > 86400:
                say(percent=0)
                fresh = fetch_lists()
        code, new, gone, _ = plan(job, name)
        check(job, name, code, new, gone, mine)
        code, errors = act(job, name)
        if code and job == "install" and not fresh and fetch_lists():  # the list named files that Debian has since replaced
            code, new, gone, _ = plan(job, name)
            check(job, name, code, new, gone, mine)
            code, errors = act(job, name)
        if code:
            lines = [l.removeprefix("E: ") for l in errors.splitlines() if l.startswith("E: ")]
            raise Refused(lines[0] if lines else "Debian's package tool reported a problem")
    except (Refused, OSError, sqlite3.Error) as e:
        say(error=str(e))
        return 1
    say(done=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
