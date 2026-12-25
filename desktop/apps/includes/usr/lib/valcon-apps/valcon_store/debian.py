#!/usr/bin/python3 -I
"""Install or remove one Debian package. This is the only part of the store that runs as root.

Started through pkexec, which asks for the administrator's password. It takes "install" or
"remove" and one package name, and nothing else. Prints one JSON object per line, like flathub.py.
"wants" and a name only says what would come along, and needs no rights.
"""
import glob
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

NAME = re.compile(r"[a-z0-9][a-z0-9+.-]*[a-z0-9+]")
PART_OF_VALCON = "/usr/share/valcon-store/part-of-valcon"  # every package in the image
# Apps of the image that Debian could do without, but other parts of Valcon open them or build on them.
KEEP = {"ark", "firefox-esr", "fwupd", "kde-spectacle", "kdeconnect", "kdialog", "kinfocenter", "kmenuedit", "konsole", "partitionmanager", "system-config-printer"}
# Never brought along: servers that others in the network could reach, what works on the system by itself, and second ones of what Valcon has.
UNWANTED = {"apache2", "avahi-daemon", "default-mta", "gpsd", "httpd", "mail-transport-agent", "monopd", "rygel", "btrfsmaintenance", "packagekit", "pulseaudio", "wine"}
CATALOG = "/usr/share/valcon-store/catalog.db"
APT = ["/usr/bin/apt-get", "-q", "-y", "-o", "DPkg::Lock::Timeout=300", "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold"]
CLEAN = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive", "HOME": "/root"}

BROKEN = re.compile(r"dpkg --configure -a|--fix-broken")  # what apt advises when something was cut off halfway


class Refused(Exception):
    """The store won't do this, and trying again won't help."""


class Failed(Exception):
    """It didn't work this time."""


def say(**what):
    try:
        os.write(1, json.dumps(what).encode() + b"\n")
    except OSError:
        pass  # the window was closed; what has started is still completed


def ask(*command):
    return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace", env=CLEAN, stdin=subprocess.DEVNULL).stdout


def bare(names):
    return {n.split(":")[0] for n in names}


def wants(name):
    """What Debian recommends beside this app. Valcon's apt leaves that out everywhere, but Code::Blocks builds nothing without a compiler."""
    groups = re.search("^Recommends: (.*)$", ask("/usr/bin/apt-cache", "show", "--no-all-versions", "--", name), re.M)
    groups = [[re.split("[ :(]", n.strip())[0] for n in group.split("|")] for group in groups[1].split(",")] if groups else []
    rows = [row.split("\t") for row in ask("/usr/bin/dpkg-query", "--show", "--showformat=${db:Status-Status}\t${Package}\t${Provides}\n").splitlines()]
    here = {re.split("[ :(]", n.strip())[0] for state, package, provides in rows if state == "installed" for n in (package, *provides.split(","))}
    groups = [g for g in groups if all(map(NAME.fullmatch, g)) and not (here | UNWANTED) & set(g)]
    if not groups:
        return []
    offered = set(re.findall(r"^(\S+):\n  Installed: .*\n  Candidate: (?!\(none\))", ask("/usr/bin/apt-cache", "policy", "--", *(n for g in groups for n in g)), re.M))
    return list(dict.fromkeys(n for g in groups if (n := next((n for n in g if n in offered), ""))))


def leftovers(name, mine):
    """What came along with this app, and what nothing else uses. What was unused before stays, because that isn't about this app."""
    loose = "-oAPT::AutoRemove::SuggestsImportant=false"  # else a compiler would stay because some other package once mentions it
    return sorted(bare(plan("remove", "--auto-remove", loose, name)[2]) - bare(plan("autoremove", loose)[2]) - mine - {name})


def plan(job, *names):
    """What apt would do, without doing it: the packages it would install and remove."""
    p = subprocess.run([*APT, "--simulate", job, *(n for n in names if n[:1] == "-"), "--", *(n for n in names if n[:1] != "-")], capture_output=True, text=True, errors="replace", env=CLEAN, stdin=subprocess.DEVNULL)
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
    """Get Debian's present lists. Returns what went wrong, or nothing. The first line says it best."""
    p = subprocess.run([*APT, "update"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", env=CLEAN, stdin=subprocess.DEVNULL)
    return "" if not p.returncode and not re.search("^[EW]: Failed to fetch", p.stderr, re.M) else reason(p.stderr)


def reason(errors):
    """The line that says best what went wrong: a file that didn't come, then an error, then a warning."""
    lines = [l for l in errors.splitlines() if l.startswith(("E: ", "W: "))]
    lines.sort(key=lambda l: (not l[3:].startswith("Failed to fetch"), l[0]))
    return lines[0][3:] if lines else "Debian's package tool reported a problem"


def broken():
    """Whether dpkg has packages that are only half installed."""
    return bool(subprocess.run(["/usr/bin/dpkg", "--audit"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=CLEAN, stdin=subprocess.DEVNULL).stdout.strip())


def mend():
    """Complete what a power cut or a crash left half installed. Until then apt refuses everything."""
    subprocess.run(["/usr/bin/dpkg", "--force-confdef", "--force-confold", "--configure", "-a"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=CLEAN, stdin=subprocess.DEVNULL, start_new_session=True)
    subprocess.run([*APT, "--fix-broken", "--no-remove", "install"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=CLEAN,
                   stdin=subprocess.DEVNULL, start_new_session=True)


def act(job, *names):
    """Run apt and pass on its progress. Returns its exit code and last messages."""
    read, write = os.pipe()
    argv = [*APT, "-o", f"APT::Status-Fd={write}", "-o", "APT::Keep-Downloaded-Packages=false", *(["--no-remove"] if job == "install" else []), job, "--", *names]
    told = tempfile.TemporaryFile()  # not a pipe: apt would stand still once it is full
    p = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=told, env=CLEAN, stdin=subprocess.DEVNULL, pass_fds=(write,), start_new_session=True)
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
    code = p.wait()
    with told:
        told.seek(0)
        return code, told.read().decode(errors="replace")


def attempt(job, name, mine, missing=None):
    """Look at what apt would do, and let it. missing: why Debian's lists couldn't be fetched, None if nobody tried."""
    code, new, gone, errors = plan(job, name)
    if code and BROKEN.search(errors):
        return code, errors
    if code and missing:
        raise Failed(missing)
    check(job, name, code, new, gone, mine)
    more = wants(name) if job == "install" and name in bare(new) else leftovers(name, mine) if job == "remove" else []
    if more:
        code, new, gone, _ = plan(job, name, *more)
        if code or name not in bare(new or gone) or gone and (job == "install" or bare(gone) != {name, *more}):
            more = []  # it goes without, as before
    code, errors = act(job, name, *more)
    if more and job == "install" and not code:
        ask("/usr/bin/apt-mark", "auto", "--", *more)  # so that they go when the app goes
    return code, errors


def main(argv):
    if len(argv) != 2 or argv[0] not in ("install", "remove", "wants") or not NAME.fullmatch(argv[1]):
        say(error="This is not the name of a Debian package")
        return 2
    job, name = argv
    if job == "wants":
        say(wants=wants(name))
        return 0
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, signal.SIG_IGN)  # apt must not be cut off halfway
    try:
        with open(PART_OF_VALCON) as f:
            mine = set(f.read().split())
        if job == "remove" and name in mine and (name in KEEP or not is_app(name)):
            raise Refused("This is a part of Valcon itself")
        missing = None
        if job == "install":
            lists = [os.path.getmtime(f) for f in glob.glob("/var/lib/apt/lists/*Release")]
            if not lists or time.time() - max(lists) > 86400:
                say(percent=0)
                missing = fetch_lists()
        code, errors = attempt(job, name, mine, missing)
        if code and BROKEN.search(errors):
            mend()
            code, errors = attempt(job, name, mine, missing)
        if code and job == "install" and missing is None:  # the list may have named files that Debian has since replaced
            code, errors = attempt(job, name, mine, fetch_lists())
        if code:
            raise Failed(reason(errors))
    except Refused as e:
        say(error=str(e), final=True)
        return 1
    except (Failed, OSError, sqlite3.Error) as e:
        say(error=str(e))
        return 1
    say(done=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
