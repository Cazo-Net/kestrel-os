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
import time

RECORDS = pathlib.Path("/var/lib/valcon-gaming"), pathlib.Path("/var/lib/valcon-graphics"), pathlib.Path("/var/lib/valcon-engines")  # one file for each add-on


class Problem(Exception):
    """Something the user should read, without a traceback."""


def plain(error):
    """What to tell a person about something that went wrong. A Problem was written for people. What the system says about a file or a
    disk was not: of that, a sentence that a person can act on is said, and the system's own words go to the log for whoever looks for the cause."""
    if isinstance(error, Problem):
        return str(error)
    import errno
    import sys
    print(f"{type(error).__name__}: {error}", file=sys.stderr, flush=True)
    code = getattr(error, "errno", None)
    if code in (errno.ENOSPC, errno.EDQUOT):
        return "The disk is full. Make room on it and try again."
    if code in (errno.EACCES, errno.EPERM, errno.EROFS):
        return "A file or folder that is needed for this can't be opened or changed."
    if code == errno.ENOENT:
        return "A file that is needed for this is not there any more."
    if code in (errno.EIO, errno.ESTALE, errno.ENODEV, errno.ENXIO):
        return "The disk that holds the files did not answer. Is it still connected?"
    return "Something went wrong. Try again."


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


# A download that stops goes on from where it was. After a try that brought nothing new it waits so many seconds before the next one, and
# when nothing new has come for PATIENCE seconds it gives up. So a connection that is back within a minute and a half is not noticed.
PAUSES = (1, 2, 4, 8, 15, 30)
PATIENCE = 90
SILENCE = 30  # seconds without a byte after which a try counts as broken. Less where less of the patience is left, but a try always gets LAST
LAST = 10
TRIES = 300   # of one download, and one more for each megabyte that has come. So a line that drops often gets a large file too, and a server that hands out next to nothing has an end
PIECE = 1 << 16   # bytes that are taken from the connection at once, at most. What has arrived is kept, however soon after it the connection breaks
_waits = False


def waiting():
    """True while a download waits for the connection to come back. Who shows how far a download is can say so with this."""
    return _waits


def download(url, checksum, target):
    """Get a file and make sure that it is the one with this SHA-256 checksum. That is None if its maker changes it at any time.

    A connection that breaks is no reason to stop or to start again: the download goes on from where it was, as often as it has to.
    Only when that doesn't help does the user read about it, in plain words. What the network said goes into the log.
    """
    import errno
    import hashlib   # here with the next ones, because they take 4 and 10 ms, and most programs that use this module never download
    import http.client
    import socket
    import ssl
    import urllib.error
    import urllib.request
    global _waits
    away = socket.EAI_NONAME, socket.EAI_AGAIN, errno.ENETDOWN, errno.ENETUNREACH, errno.EHOSTUNREACH   # this computer is not connected at all
    digest, done, most, size, same, whole, told, shown, failed, tries = hashlib.sha256(), 0, 0, None, None, False, 0, 0, 0, 0
    news = time.monotonic()   # when the last byte came that was not here before

    def mark(headers):   # what shows that a file there is still the same one: its own mark, or else the time of its last change
        return headers["ETag"] if (headers["ETag"] or "W/").startswith('"') else headers["Last-Modified"]

    @contextlib.contextmanager
    def saving():   # what the disk refuses is no matter of the connection, and no later try would change it
        try:
            yield
        except OSError as error:
            say(f"The download could not be saved: {error!r}")
            raise Problem("The download could not be saved. Is the disk full?") from None

    def afresh():
        nonlocal digest, done, shown
        digest, done, shown = hashlib.sha256(), 0, 0
        with saving():
            file.seek(0)
            file.truncate()

    with saving():
        file = open(target, "wb")
    try:
        while size is None or done < size:
            tries += 1
            before = most
            try:
                request = urllib.request.Request(url)
                if done:   # only the rest
                    request.add_header("Range", f"bytes={done}-")
                    if same and not checksum:   # and only of the same file, where no checksum will show whether it was
                        request.add_header("If-Range", same)
                listen = min(SILENCE, max(LAST, PATIENCE - (time.monotonic() - news)))   # a line that says nothing is not waited for beyond the patience
                with urllib.request.urlopen(request, timeout=listen) as source:
                    if done and source.status != 206:   # the whole file once more: this server sends no parts, or the file has changed
                        afresh()
                    elif done and not re.fullmatch(rf"bytes {done}-\d+/{size}", source.headers["Content-Range"] or ""):
                        whole = True
                        raise OSError("the server sent another part than the one asked for")
                    elif done and not checksum and mark(source.headers) != same:   # this server did not look at If-Range, and its file is another one now
                        afresh()
                        raise OSError("the server sent a part of another file than the one that was begun")
                    if not done:
                        size = int(source.headers["Content-Length"])
                        same = mark(source.headers)
                    # read1() hands on what has arrived. read() would wait until all it was asked for is here, and lose that when the connection breaks.
                    while done < size and (piece := source.read1(min(PIECE, size - done))):
                        with saving():
                            file.write(piece)
                        digest.update(piece)
                        done += len(piece)
                        _waits = False
                        if done > most:
                            most, news = done, time.monotonic()
                        if done == size or done - shown >= max(PIECE, size // 1000):   # often enough for a bar that moves, and not for every piece
                            shown = done
                            tell(done / size, f"Downloading, {done // 10**6} of {size // 10**6} MB" if size > 10**8 else "Downloading")
                        if size > 10**8 and done * 10 // size > told:
                            told = done * 10 // size
                            say(f"{told * 10}% of {size // 10**6} MB")
                if done < size:
                    raise OSError("the connection was closed early")
            except (OSError, ValueError, TypeError, http.client.HTTPException) as error:
                refused = isinstance(error, (ValueError, TypeError))
                if isinstance(error, urllib.error.HTTPError):
                    refused = error.code < 500 and error.code not in (408, 425, 429)   # the others pass by themselves
                    error.close()
                if refused and done and not whole:   # it is the rest that the server does not hand out: then all of it once more, and no part again
                    refused, whole = False, True
                cause = getattr(error, "reason", error)
                gone = isinstance(cause, OSError) and cause.errno in away
                other = isinstance(cause, ssl.SSLCertVerificationError)   # somebody else answers in the server's place, as a network does that wants a sign-in first
                failed = 0 if most > before else failed + 1
                left = PATIENCE - (time.monotonic() - news)   # of the patience, which each new byte fills up again
                if refused or other or tries >= TRIES + (most >> 20) or gone and not most or left < 1:
                    say(f"The download ended at {done // 10**6} of {(size or 0) // 10**6} MB: {error!r}")
                    raise Problem("The download's server could not be recognized. Does this network want a sign-in first, or is the computer's clock wrong?" if other
                                  else "This download is not available at the moment. Try again later." if refused
                                  else "The download could not start. Is this computer connected to the internet?" if gone and not most
                                  else "The download was cut off. Check your connection and try again.") from None
                pause = min(PAUSES[min(failed, len(PAUSES)) - 1], left) if failed else 0   # a try that brought something is followed by the next one at once
                say(f"The download stopped at {done // 10**6} of {(size or 0) // 10**6} MB: {error!r}. Trying again in {pause:.0f} seconds.")
                if failed:
                    _waits = True
                    tell(done / size if size else 0, "Waiting for the connection")
                    time.sleep(pause)
                if whole or not (same or checksum):   # nothing would show that the file there is still the same one
                    afresh()
        with saving():
            file.flush()
    finally:
        _waits = False
        with contextlib.suppress(OSError):
            file.close()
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
