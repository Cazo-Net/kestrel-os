"""Add optional software to this computer, and take it away again.

An add-on writes down what it is about to change before it changes it. So removing it works
after a finished install, and also after an install or a removal that was cut short.
"""
import contextlib
import json
import os
import pathlib
import re
import select
import subprocess
import threading

RECORDS = pathlib.Path("/var/lib/valcon-gaming"), pathlib.Path("/var/lib/valcon-graphics"), pathlib.Path("/var/lib/valcon-engines")  # one file for each add-on


class Problem(Exception):
    """Something the user should read, without a traceback."""


class Record(dict):
    """What an add-on changed. It is empty while the add-on is not installed."""

    def __init__(self, path):
        super().__init__()
        self.path = pathlib.Path(path)
        if self.path.exists():
            self.update(json.loads(self.path.read_text()))

    def save(self, **changes):
        """Change the record, and have it on the disk before anything else is changed."""
        self.update(changes)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        with new.open("w") as file:
            file.write(json.dumps(self, indent=2) + "\n")
            file.flush()
            os.fsync(file.fileno())
        new.replace(self.path)
        folder = os.open(self.path.parent, os.O_RDONLY)
        os.fsync(folder)
        os.close(folder)

    def delete(self):
        self.clear()
        self.path.unlink(missing_ok=True)

    def status(self):
        return "not installed" if not self else "installed" if self["finished"] else "incomplete"


def say(text):
    print(text, flush=True)


# For a window, that shows how far the work is. A line "== title" starts a step, and with show_progress()
# lines like "%% 0.42 Downloading" say how much of the step is done. A program that shows it in its own way hears it with telling().
_told, _range, _heard = None, (0, 1), None


def show_progress():
    global _told
    _told = ()


def tell(share, text):
    """Say how much of this step, or of this span() of it, is done."""
    global _told
    start, end = _range
    now = round(start + (end - start) * share, 3), text
    if _heard:
        _heard(now[0])
    if _told is not None and now != _told:
        _told = now
        say(f"%% {now[0]} {text}")


@contextlib.contextmanager
def span(start, end):
    """What happens here is the part of the step from start to end, where the whole step is from 0 to 1."""
    global _range
    before = low, high = _range
    _range = low + (high - low) * start, low + (high - low) * end
    try:
        yield
    finally:
        _range = before


@contextlib.contextmanager
def telling(listener):
    """While this runs, listener(share) is called with how much is done, each time tell() is."""
    global _heard
    before, _heard = _heard, listener
    try:
        yield
    finally:
        _heard = before


def run(*command, **options):
    say("$ " + " ".join(command))
    if subprocess.run(command, **options).returncode:
        raise Problem(f"This step failed: {' '.join(command[:3])}")


def output(*command):
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise Problem(result.stderr.strip() or f"This step failed: {' '.join(command[:3])}")
    return result.stdout


def prepare_root():
    """Set up for changing the system. pkexec gives a bare environment, and apt's output is read here."""
    os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", LC_ALL="C.UTF-8")
    os.umask(0o022)


def is_live():
    return "boot=live" in pathlib.Path("/proc/cmdline").read_text().split()


def put(source, target):
    """Install a file that everyone may read."""
    target = pathlib.Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source if isinstance(source, str) else source.read_text())
    target.chmod(0o644)


def download(url, checksum, target):
    """Get a file and make sure that it is the one with this SHA-256 checksum. That is None if its maker changes it at any time."""
    import hashlib   # here with the next one, because they take 4 and 10 ms, and most programs that use this module never download
    import urllib.request
    digest, done, told = hashlib.sha256(), 0, 0
    try:
        with urllib.request.urlopen(url, timeout=60) as source, open(target, "wb") as file:
            size = int(source.headers["Content-Length"])
            while piece := source.read(1 << 20):
                file.write(piece)
                digest.update(piece)
                done += len(piece)
                tell(done / size, f"Downloading, {done // 10**6} of {size // 10**6} MB" if size > 10**8 else "Downloading")
                if size > 10**8 and done * 10 // size > told:
                    told = done * 10 // size
                    say(f"{told * 10}% of {size // 10**6} MB")
    except (OSError, ValueError, TypeError) as error:
        raise Problem(f"The download was cut off: {error}") from None
    if done != size:
        raise Problem("The download was cut off. Check your connection and try again.")
    if checksum and digest.hexdigest() != checksum:
        raise Problem(f"The download does not match its checksum: {url}")


def apt(*args, builds=False):
    """Run apt-get. builds is True if it also builds a driver, which takes about as long as the rest."""
    command = ["apt-get", "-q", "-o", "DPkg::Lock::Timeout=300", "-o", "Dpkg::Use-Pty=0", *args]
    options = {"env": {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}, "stdin": subprocess.DEVNULL}
    if _told is None or args[0] == "update":  # the lists of packages would count as the whole download
        return run(*command, **options)
    status, end = os.pipe()
    reader = threading.Thread(target=follow, args=(status, builds))
    reader.start()
    try:
        run(*command, "-o", f"APT::Status-Fd={end}", pass_fds=[end], **options)
    finally:
        os.close(end)
        reader.join()


def follow(status, builds):
    """Turn what apt writes to its status pipe into progress."""
    got = built = share = 0  # what downloading and building add to the step, and how far the rest of it is
    most = .35 if builds else 0  # what building adds in the end
    text, building, unread = "", False, b""
    while True:
        if select.select([status], [], [], 1)[0]:
            if not (new := os.read(status, 1 << 16)):
                return
            *lines, unread = (unread + new).split(b"\n")
            for line in lines:
                found = re.match(r"(dl|pm)status:(.*?):([\d.]+):(.*)", line.decode(errors="replace"))
                if found and found[1] == "dl":
                    got = .4
                    left = re.search(r"\((.+) remaining\)", found[4])
                    tell(got * float(found[3]) / 100, f"Downloading, {left[1]} left" if left else "Downloading")
                elif found:
                    share, text = float(found[3]) / 100, found[4].split(" (")[0].replace("Running dpkg", "Working")
                    now = "-dkms" in found[2] and text.startswith("Configuring")
                    built, building = most if building and not now else built, now
                    tell(got + (1 - got - most) * share + built, text)
        elif building:
            built = most * built_files()
            tell(got + (1 - got - most) * share + built, "Building it for this computer")


def built_files():
    """The share of a driver's files that dkms has built."""
    done = total = 0
    for _, _, names in os.walk("/var/lib/dkms"):
        done += sum(name.endswith(".o") for name in names)
        total += sum(name.endswith(".c") for name in names)
    return min(1, done / total) if total else 0


def debian_source(part):
    """The text of a source for another part of Debian, such as "contrib".

    The mirror and signing key are those that this system already uses for Debian, because apt refuses
    all sources when two entries for one archive name different keys. It is empty if the system has it already.
    """
    targets = [dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
               for block in output("apt-get", "indextargets", "Created-By: Packages").split("\n\n")]
    debian = {(t["Repo-URI"], t["Release"], t.get("Signed-By", ""), t["Component"])
              for t in targets if t.get("Origin") == "Debian"}
    entries = sorted((uri, release, key) for uri, release, key, component in debian if component == "main")
    if not entries:
        raise Problem("Cannot find Debian in this system's package sources.")
    suites = {release for _, release, _ in entries}
    if any(release in suites and component == part for _, release, _, component in debian):
        return ""
    return "".join(f"Types: deb\nURIs: {uri}\nSuites: {release}\nComponents: {part}\n"
                   + (f"Signed-By: {key}\n" if key else "") + "\n" for uri, release, key in entries)


def native():
    return ":" + output("dpkg", "--print-architecture").strip()


def installed(settings_only=False):
    """The packages on this computer, including any that an interruption left half installed.

    With settings_only, those that are gone except for their settings.
    """
    here = native()
    rows = output("dpkg-query", "-W", "-f", "${binary:Package}\t${db:Status-Abbrev}\n").splitlines()
    return {name.removesuffix(here) for name, status in (row.split("\t") for row in rows)
            if (status[1] == "c" if settings_only else status[1] not in "nc")}


def planned(action, *args):
    """The packages that apt would install (Inst) or remove (Remv, Purg). apt names the architecture if it is foreign."""
    here = native()
    plan = output("apt-get", "-s", *args)
    return {name.removesuffix(here) for name in re.findall(rf"^(?:{action}) (\S+)", plan, re.M)}


def came_along(packages):
    """Which of these are here only because others need them. Naming one for apt would change that note."""
    return installed() & set(packages) & set(output("apt-mark", "showauto").split())


def mark_auto(packages):
    if packages:
        run("apt-mark", "auto", *sorted(packages), stdout=subprocess.DEVNULL)


def add_packages(record, *packages, chosen=None):
    """Install or upgrade packages, and add the ones that are new on this computer to the record.

    chosen names the ones that count as asked for, if packages holds more than those.
    """
    command = ["install", "--no-install-recommends", *packages]
    if removed := planned("Remv", *command):
        raise Problem("This would remove software you have: " + ", ".join(sorted(removed)))
    new, along = planned("Inst", *command) - installed(), came_along(packages)
    # Recorded first: if the power fails halfway, removing still knows what was being added.
    record.save(packages=sorted(new | set(record.get("packages", []))), changing=sorted(new))
    apt("-y", *command, builds=any(package.endswith("-dkms") for package in new - {"dkms"}))
    # The rest can go when the ones asked for go.
    mark_auto(new - set(packages if chosen is None else chosen) | along)
    record.save(changing=[])


def needed_by(packages, free):
    """Which of the free packages these packages can't do without, directly or not."""
    here, needed, look = installed(), set(), sorted(packages)
    while look:
        told = output("apt-cache", "depends", "--no-recommends", "--no-suggests", "--no-conflicts", "--no-breaks",
                      "--no-replaces", "--no-enhances", *look)
        look = []
        # Each need has one line for each package that would do, and further in, those that can stand in for it.
        for need in re.findall(r"(?:^ \|\w+: .*\n(?:    .*\n)*)*^  \w+: .*\n(?:    .*\n)*", told, re.M):
            able = [name for name in re.findall(r" ([^\s<>]+)$", need, re.M) if name in here]
            if able and free.issuperset(able) and needed.isdisjoint(able):
                needed.add(able[0])
                look.append(able[0])
    return needed


def unneeded(packages, chosen):
    """Which of these packages nothing else on this computer needs. chosen are the ones the add-on asked for."""
    present = installed() & set(packages)
    mark_auto(present & set(chosen))
    # The user may have asked for some of them by now. "apt autoremove" would also keep what could stand in
    # for another package, such as curl for wget.
    free = present - set(output("apt-mark", "showmanual").split())
    while free and (others := planned("Remv|Purg", "purge", *free) - free):
        say("Other software still uses some of the added packages, so they stay.")
        needed = needed_by(others, free)
        free = free - needed if needed else set()
    return sorted(free)


def mend(record):
    """Before a removal, let dpkg and apt finish what an interruption left halfway, as far as they can."""
    if not record["finished"]:
        subprocess.run(["dpkg", "--configure", "-a"], stdin=subprocess.DEVNULL)
        try:
            apt("install", "-y", "--fix-broken")
        except Problem:
            say("Some of it can't be finished, such as a driver that doesn't fit this system. It goes as it is.")
    record.save(finished=False)  # because the removal can be cut short too


def drop(record, packages, chosen):
    """Take away those of these packages in the record that nothing else on this computer needs."""
    # When apt is cut short, it takes the ones it was changing for the user's own choice, or leaves only their settings.
    gone = [*unneeded(packages, {*chosen, *record.get("changing", [])}), *installed(settings_only=True).intersection(packages)]
    if gone:
        record.save(changing=gone)
        # Debian calls the base 32-bit libraries essential, even when nothing uses them. Those that this computer had are not here.
        apt("purge", "-y", "--allow-remove-essential", *gone)
        record.save(changing=[], packages=[p for p in record["packages"] if p not in gone])


def remove_packages(record, *chosen):
    """Take away what add_packages added, except what other software needs by now."""
    drop(record, record["packages"], chosen)
    # What another add-on still uses goes when that one goes.
    left = installed().intersection(record["packages"])
    for other in (Record(path) for folder in RECORDS for path in sorted(folder.glob("*.json"))):
        if left and other.path != record.path:
            other.save(packages=sorted(left.union(other.get("packages", []))))
