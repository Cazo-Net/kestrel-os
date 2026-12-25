#!/usr/bin/python3 -I
"""Unity Hub from Unity's own package source. The Hub then gets the editors, and the user signs in there.

The one on Flathub is not from Unity. Started through pkexec, this takes "install" or "remove". apt runs it with "tidy" after each of its own runs.
"""
import http.client
import os
import pathlib
import re
import resource
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

if __name__ == "__main__":
    sys.path.insert(0, "/usr/lib/valcon-apps")

from valcon_apps import addon
from valcon_apps.addon import Problem, say
from valcon_apps.launch import fastest

PACKAGE = "unityhub"
SITE = "https://hub.unity3d.com/linux/"
FINGERPRINT = "A08CA7CD4D006A4128EC2850BE3E6EA534E8243F"  # Unity Technologies ApS <security@unity3d.com>
# The names from Unity's instructions, so that a source which its package adds by itself is the same one, not a second.
KEY = pathlib.Path("/etc/apt/keyrings/unityhub.gpg")
SOURCES = pathlib.Path("/etc/apt/sources.list.d")
SOURCE = SOURCES / "unityhub.sources"
PIN = pathlib.Path("/etc/apt/preferences.d/valcon-unity.pref")
HOOK = pathlib.Path("/etc/apt/apt.conf.d/90valcon-unity")
ENTRIES = pathlib.Path("/usr/local/share/applications")
RECORD = "/var/lib/valcon-engines/unity.json"
GIGABYTES = 2  # for the Hub. It checks the space for an editor itself.
FILES = 65536  # Unity's editor crashes in large projects with the usual 1024
STEPS = [("Getting Unity Hub from Unity", "Unity Hub", 1)]


def version():
    told = subprocess.run(["dpkg-query", "-W", "-f", "${db:Status-Status} ${Version}", PACKAGE], capture_output=True, text=True).stdout
    return told.removeprefix("installed ") if told.startswith("installed ") else ""


def install():
    as_root("install", add)


def remove():
    as_root("remove", take_away)


def as_root(job, work):
    if os.geteuid() == 0:
        addon.prepare_root()
        return work()
    code = subprocess.run(["/usr/bin/pkexec", os.path.realpath(__file__), job]).returncode
    if code:
        raise Problem("Nothing was changed, because the password was not given." if code in (126, 127) else "Unity Hub: this did not work.")


def fetch_key():
    """Unity's key, after making sure that it is the one we know."""
    import urllib.request   # not above: it would hold up the window
    try:
        with urllib.request.urlopen(SITE + "keys/public", timeout=60) as page:
            key = page.read(1 << 20)
    except (OSError, http.client.HTTPException) as error:
        raise Problem(f"Can't get Unity's key from its site: {error}") from None
    with tempfile.TemporaryDirectory() as home:
        def gpg(*args, given=None):
            return subprocess.run(["gpg", "--homedir", home, "--batch", "--quiet", "--no-autostart", *args], input=given, capture_output=True).stdout
        gpg("--import", given=key)
        # All of them, because a stranger's key can carry Unity's inside it.
        found = re.findall(r"^pub:.*\n(?:(?!fpr:).*\n)*fpr:+(\w+):", gpg("--list-keys", "--with-colons").decode(errors="replace"), re.M)
        if found != [FINGERPRINT]:
            raise Problem("Unity's site gave another key than the one Valcon knows, so nothing was added. Look for an update of Valcon.")
        return gpg("--export", FINGERPRINT)


def strays():
    """Other entries for Unity's source. apt refuses all sources when two for one place name different keys."""
    return [path for path in SOURCES.glob("*") if path != SOURCE and path.suffix in (".list", ".sources")
            and re.search(rf"^[^#]*{re.escape(SITE)}repos/deb", path.read_text(errors="replace"), re.M)]


def add_source():
    KEY.parent.mkdir(parents=True, exist_ok=True)
    KEY.write_bytes(fetch_key())
    KEY.chmod(0o644)
    addon.put(f"""\
# Added by Valcon with Unity Hub, and deleted when it is removed.
Types: deb
URIs: {SITE}repos/deb
Suites: stable
Components: main
Architectures: amd64
Signed-By: {KEY}
""", SOURCE)
    host = urlsplit(SITE).hostname
    addon.put(f"""\
# Added by Valcon with Unity Hub, and deleted when it is removed. Take only the Hub from Unity.
Package: {PACKAGE}
Pin: origin {host}
Pin-Priority: 500

Package: *
Pin: origin {host}
Pin-Priority: -1
""", PIN)
    # An update of Unity's package may add its own entry for this source again, and with two entries apt gets no updates at all.
    me = os.path.realpath(__file__)
    addon.put(f'DPkg::Post-Invoke {{ "[ ! -x {me} ] || {me} tidy || true"; }};\n', HOOK)


def refresh_entries():
    """The list of which entry opens which kind of link. Without this, a unityhub: link from the browser misses the entry here."""
    if not ENTRIES.is_dir() or not any(ENTRIES.glob("*.desktop")):
        (ENTRIES / "mimeinfo.cache").unlink(missing_ok=True)  # a package with a menu entry may have written one for nothing
    elif shutil.which("update-desktop-database"):
        subprocess.run(["update-desktop-database", "-q", ENTRIES], stdin=subprocess.DEVNULL)


def add_entry(record):
    """Let the applications menu start the Hub through start()."""
    listed = addon.output("dpkg", "-L", PACKAGE).splitlines()
    entry = next((pathlib.Path(line) for line in listed if re.fullmatch(r"/usr/share/applications/[^/]+\.desktop", line)), None)
    if entry:
        record.save(entry=entry.name)
        addon.put(re.sub(r"^Exec=.*$", "Exec=/usr/bin/valcon-engines start unity %U", entry.read_text(), flags=re.M), ENTRIES / entry.name)
        refresh_entries()


def add():
    record = addon.Record(RECORD)
    if record and not (record["finished"] and version()):
        say("Clearing up what is left of an earlier Unity Hub.")
        take_away()
    if version():
        return say(f"Unity Hub {version()} is here already. Its updates come with your others.")
    if addon.is_live():
        raise Problem("Valcon is running from its live image, which loses everything at shutdown. Install Valcon on this computer first.")
    if there := strays() or [path for path in (SOURCE, KEY) if path.exists()]:
        raise Problem(f"Someone has set up Unity's package source here already. Delete {there[0]} first.")
    if shutil.disk_usage("/var").free < GIGABYTES * 10**9:
        raise Problem(f"At least {GIGABYTES} GB of free disk space is needed.")
    record.save(finished=False, packages=[])
    try:
        say(f"\n== {STEPS[0][0]}")
        add_source()
        addon.apt("update")
        addon.add_packages(record, PACKAGE)
        for path in strays():
            path.unlink()  # its package adds one by itself
        add_entry(record)
        record.save(finished=True)
    except (Exception, KeyboardInterrupt) as error:
        say(f"\n{error or 'Stopped.'}\nUndoing the changes made so far.")
        take_away()
        raise Problem(f"Unity Hub was not added. {error}") from None
    say(f"\nUnity Hub {version()} is in the applications menu. Sign in there, and add an editor. One takes 10 GB or more.")


def take_away():
    record = addon.Record(RECORD)
    if not record:
        raise Problem("Unity Hub was not added by Valcon Store." if version() else "Unity Hub is not installed.")
    for path in (SOURCE, PIN, KEY, HOOK, *strays(), *([ENTRIES / record["entry"]] if "entry" in record else [])):
        path.unlink(missing_ok=True)
    addon.mend(record)
    subprocess.run(["apt-get", "-q", "update"], stdin=subprocess.DEVNULL)  # drop the old package lists
    addon.remove_packages(record, PACKAGE)
    for path in (SOURCE, *strays()):  # by its package, while it was completed
        path.unlink(missing_ok=True)
    refresh_entries()
    record.delete()
    if not any(record.path.parent.iterdir()):
        record.path.parent.rmdir()
    say("Unity Hub was removed. Your projects are still there, and so are the editors, in Unity/Hub/Editor in your home folder.")


def start(files):
    """Start the Hub, or hand it a unityhub: link from the browser. Its editors get what it gets."""
    if not version():
        raise Problem("Unity Hub is not installed. Open Game Engines to add it.")
    most = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
    resource.setrlimit(resource.RLIMIT_NOFILE, (FILES if most == resource.RLIM_INFINITY else min(FILES, most), most))
    command = fastest(PACKAGE, *files)
    os.execvp(command[0], command)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("install", "remove", "tidy") or os.geteuid():
        sys.exit("This is a part of Valcon. Run: valcon-engines install unity")
    if sys.argv[1] == "tidy":
        for path in strays() if SOURCE.exists() else ():
            path.unlink()
        sys.exit()
    if not sys.stdout.isatty():
        addon.show_progress()
    try:
        install() if sys.argv[1] == "install" else remove()
    except Problem as problem:
        sys.exit(str(problem))
    except OSError as error:  # a full disk, for example
        sys.exit(f"This did not work: {error.strerror or error}.")
