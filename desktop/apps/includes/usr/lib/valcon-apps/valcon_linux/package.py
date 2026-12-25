#!/usr/bin/python3 -I
"""Install one .deb file that the user has downloaded. This part runs as root.

Started through pkexec, which asks for the administrator's password every time, because a package may do anything while it is installed.
It takes the path of the file and the key of what the user was shown (apps.key_of). The file is copied first, so that nobody can exchange it
after it was looked at, and the copy must have that key.
Prints one JSON object per line, as the store's other helpers do.
"""
import hashlib
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile

sys.path.insert(0, "/usr/lib/valcon-apps")

from valcon_store import debian  # noqa: E402
from valcon_store.debian import Failed, Refused, say  # noqa: E402

LARGEST = 4 << 30


def copy(path, target):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC), "rb") as file, open(target, "xb") as new:
        about = os.fstat(file.fileno())
        if not stat.S_ISREG(about.st_mode) or file.read(8) != b"!<arch>\n" or about.st_size > LARGEST:
            raise Refused("This is not a package for Debian")
        file.seek(0)
        shutil.copyfileobj(file, new, 1 << 20)


def ask(*command):
    told = subprocess.run(command, capture_output=True, text=True, errors="replace", env=debian.CLEAN, stdin=subprocess.DEVNULL)
    return "" if told.returncode else told.stdout.strip()


def name_of(path):
    name = ask("/usr/bin/dpkg-deb", "--field", path, "Package")
    # All of it is read, because a download that broke off has its name too. Otherwise the system would get the blame.
    if not debian.NAME.fullmatch(name) or not ask("/usr/bin/dpkg-deb", "--contents", path):
        raise Refused("This package is damaged. Download it again")
    made_for = ask("/usr/bin/dpkg-deb", "--field", path, "Architecture")
    here = [ask("/usr/bin/dpkg", "--print-architecture"), *ask("/usr/bin/dpkg", "--print-foreign-architectures").split()]
    if made_for not in ("all", *here):
        raise Refused("This package is made for another kind of processor. Look for the one for amd64 or x86_64")
    return name


def state(name):
    """What dpkg says about this package: how far it is installed, and in which version."""
    status, _, version = ask("/usr/bin/dpkg-query", "--show", "--showformat=${db:Status-Status} ${Version}", name).partition(" ")
    return status, version


def check(path, name, mine, missing=""):
    """Raise Refused when the package would touch Valcon itself or push something out. missing: why Debian's lists couldn't be fetched."""
    if name in mine:
        raise Refused(f"{name} is a part of Valcon, and gets its updates with the system")
    code, new, gone, errors = debian.plan("install", path)
    new, gone = ({n.split(":")[0] for n in names} for names in (new, gone))
    if gone:
        raise Refused("It doesn't fit beside: " + ", ".join(sorted(gone)[:5]))
    if code and missing and "downgraded" not in errors:
        raise Failed(missing)   # what it needs may be in the lists that didn't come
    if code or name not in new:
        if "Unmet dependencies" in errors or "unmet dependencies" in errors or "Depends" in errors:
            raise Refused("It needs parts that this system doesn't have. It may be made for another version of Debian or for Ubuntu")
        raise Refused("The same version or a newer one is here already" if not code or "downgraded" in errors else "This package doesn't fit this system")


def main(argv):
    if len(argv) != 2 or not argv[0].startswith("/"):
        say(error="This needs the path of a file and its key")
        return 2
    for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(s, signal.SIG_IGN)  # apt must not be cut off halfway
    os.umask(0o022)
    try:
        with open(debian.PART_OF_VALCON) as f:
            mine = set(f.read().split())
        with tempfile.TemporaryDirectory(dir="/var/cache", prefix="valcon-package-") as folder:
            os.chmod(folder, 0o755)   # apt reads the file as a user without rights
            path = f"{folder}/package.deb"
            copy(argv[0], path)
            with open(path, "rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest()[:24] != argv[1]:
                    raise Refused("The file has changed. Open it again")
            name = name_of(path)
            say(percent=0)
            missing = debian.fetch_lists()
            if debian.broken():   # before anything is asked, because what was cut off may be this very package
                debian.mend()
                if state(name) == ("installed", ask("/usr/bin/dpkg-deb", "--field", path, "Version")):
                    say(done=True, package=name)
                    return 0
            check(path, name, mine, missing)
            before = state(name)[0]
            code, errors = debian.act("install", path)
            if code:
                if before != "installed":   # half of it would make apt fail for every other package from then on
                    ask(*debian.APT, "remove", "--", name)
                raise Failed(debian.reason(errors))
    except Refused as e:
        say(error=str(e), final=True)
        return 1
    except (Failed, OSError) as e:
        say(error=str(e))
        return 1
    say(done=True, package=name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
