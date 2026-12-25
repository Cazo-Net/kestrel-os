#!/usr/bin/python3 -I
"""Install one .deb file that the user has downloaded. This part runs as root.

Started through pkexec, which asks for the administrator's password every time, because a package may do anything while it is installed.
It takes the path of the file and nothing else. The file is copied first, so that nobody can exchange it after it was looked at.
Prints one JSON object per line, as the store's other helpers do.
"""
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
    if not debian.NAME.fullmatch(name):
        raise Refused("This package is damaged. Download it again")
    made_for = ask("/usr/bin/dpkg-deb", "--field", path, "Architecture")
    here = [ask("/usr/bin/dpkg", "--print-architecture"), *ask("/usr/bin/dpkg", "--print-foreign-architectures").split()]
    if made_for not in ("all", *here):
        raise Refused("This package is made for another kind of processor. Look for the one for amd64 or x86_64")
    return name


def check(path, name, mine):
    """Raise Refused when the package would touch Valcon itself or push something out."""
    if name in mine:
        raise Refused(f"{name} is a part of Valcon, and gets its updates with the system")
    code, new, gone, errors = debian.plan("install", path)
    new, gone = ({n.split(":")[0] for n in names} for names in (new, gone))
    if gone:
        raise Refused("It doesn't fit beside: " + ", ".join(sorted(gone)[:5]))
    if code or name not in new:
        if "Unmet dependencies" in errors or "unmet dependencies" in errors or "Depends" in errors:
            raise Refused("It needs parts that this system doesn't have. It may be made for another version of Debian or for Ubuntu")
        raise Refused("The same version or a newer one is here already" if not code else "This package doesn't fit this system")


def main(argv):
    if len(argv) != 1 or not argv[0].startswith("/"):
        say(error="This is not the path of a file")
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
            name = name_of(path)
            say(percent=0)
            debian.fetch_lists()
            check(path, name, mine)
            code, errors = debian.act("install", path)
            if code and debian.BROKEN.search(errors):
                debian.mend()
                check(path, name, mine)
                code, errors = debian.act("install", path)
            if code:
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
