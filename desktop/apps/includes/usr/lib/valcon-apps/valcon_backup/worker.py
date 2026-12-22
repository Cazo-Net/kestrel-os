"""Makes the backup, away from the window: systemd starts it, it does what is due or asked for, and it ends."""
import datetime
import json
import os
import signal
import subprocess
import time
from pathlib import Path

from . import borg, places, settings
from .settings import HOME

REMIND = 3 * 24 * settings.HOUR
CALM = 300         # seconds after login in which no backup starts by itself
MOST = 200         # warnings that are kept
NOTES = "org.freedesktop.Notifications"


def call(name, *args):
    """Call D-Bus. Returns the last word of the answer, or nothing when it fails."""
    done = subprocess.run(["busctl", "--user", "--", "call", name, "/" + name.replace(".", "/"), name, *args], capture_output=True, text=True)
    return "".join(done.stdout.split()[-1:])


def notifier():
    """Who shows the notifications now. After a crash it is another one, and it counts them from the start again."""
    return call("org.freedesktop.DBus", "GetNameOwner", "s", NOTES)


def take_back():
    """Close the notification of a failure, which stays until then."""
    shown = settings.read(settings.RUN / "failure")
    (settings.RUN / "failure").unlink(missing_ok=True)
    if shown and shown["by"] == notifier():
        call(NOTES, "CloseNotification", "u", shown["id"])


def tell(title, text, urgent=False):
    """Show a notification, in place of an earlier failure. The desktop reads its text as markup."""
    take_back()
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    shown = call(NOTES, "Notify", "susssasa{sv}i", "Valcon Backup", "0", "valcon-backup", title, text, "0",
                 "2", "desktop-entry", "s", "valcon-backup", "urgency", "y", "2" if urgent else "1", "-1")
    if urgent and shown:
        settings.write(settings.RUN / "failure", json.dumps({"id": shown, "by": notifier()}))


def left_out(c):
    """Borg patterns for what is never copied: caches, the trash, apps from the store, and what belongs to this computer's backups."""
    never = [HOME / ".cache", HOME / ".local/share/Trash", HOME / ".local/share/flatpak", settings.CONFIG, settings.STATE, HOME / ".config/borg"]
    patterns = (".var/app/*/cache", ".valcon-restore-*", "engagements/*/*home/.cache", "engagements/*/home/.local/share/Trash")
    return [f"pp:{p}" for p in (*never, *c.get("leave_out", []))] + [f"sh:{HOME}/{p}" for p in patterns]


def vaults():
    """The state of the user's vaults. A vault that changes while it is copied can end up with a list that does not fit its data."""
    seen = {}
    for vault in (*(HOME / "Vaults").glob("*/vault.json"), *(HOME / "engagements").glob("*/vaults/*/vault.json")):
        for f in (*vault.parent.glob("*"), *(vault.parent / "data").glob("*")):
            try:
                s = f.stat()
            except OSError:
                continue
            seen[str(f)] = s.st_ino, s.st_size, s.st_mtime_ns
    return seen


class Progress:
    """Tells the window how far it is, at most twice a second."""

    def __init__(self, doing, total=0):
        self.shown, self.now = 0, {"doing": doing, "of": total}
        self.write()

    def write(self):
        self.shown = time.monotonic()
        settings.write(settings.RUN / "progress", json.dumps(self.now))

    def __call__(self, m):
        if m["type"] == "archive_progress" and not m.get("finished"):
            self.now |= {"files": m.get("nfiles", 0), "bytes": m.get("original_size", 0)}
        elif m["type"] == "progress_percent" and not m.get("finished"):
            self.now |= {"bytes": m.get("current", 0), "of": m.get("total", 0)}
        else:
            return
        if time.monotonic() - self.shown > .5:
            self.write()


def back_up(repo, c):
    prefix = f"valcon-{c['id']}-"
    comment = json.dumps({"home": str(HOME)})
    progress = Progress("backup", settings.state().get("bytes", 0))
    previous = None
    for _ in range(3):
        before = vaults()
        name = prefix + datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H.%M.%S.%f")
        warnings, stats = repo.create(name, c["folders"], left_out(c), comment, progress)
        if previous:
            repo.delete(previous)
        previous = name
        if vaults() == before:
            break
    else:
        warnings.append(("", "A vault was being changed all the time. Lock your vaults and back up again."))
    # A desktop always writes to some of its files. The next backup copies those again, so they are only counted.
    changed = sum(kind in borg.CHANGED for kind, _ in warnings)
    missed = [text for kind, text in warnings if kind not in (*borg.CHANGED, borg.GONE)]
    missed += [f"{f}: this folder does not exist" for f in c["folders"] if not Path(f).is_dir()]
    settings.update_state(last=time.time(), error="", waiting=False, warned=len(missed), warnings=missed[:MOST], changed=changed,
                          bytes=stats["original_size"], files=stats["nfiles"])
    Progress("tidy")
    try:
        repo.thin_out(prefix)
    except borg.BorgError as e:
        settings.update_state(error=f"The backup is complete, but old ones could not be removed. {e}")


def test(repo, c):
    progress = Progress("test")
    try:
        found = repo.archives()
        if not found:
            raise borg.BorgError("There is no backup to test yet.")
        ours = [a for a in found if a["name"].startswith(f"valcon-{c['id']}-")]
        warnings = repo.test((ours or found)[0]["name"], progress)
        if warnings:
            raise borg.BorgError(warnings[0][1], borg.DAMAGED)
    except borg.BorgError as e:
        if e.kind in (borg.DAMAGED, "Disk"):
            settings.update_state(tested=time.time(), test_error=str(e))
        raise
    settings.update_state(tested=time.time(), test_error="")


def remind(title, text):
    s = settings.state()
    if not s.get("waiting") or time.time() - s.get("told", 0) > REMIND:
        tell(title, text)
        settings.update_state(told=time.time())
    settings.update_state(waiting=True)


def do(c, what, secret, asked):
    """Returns 1 when it failed. asked: the user is looking at the window, which shows the result."""
    repo = None

    def stop(*_):
        if repo:
            repo.stop()
        else:
            raise borg.Stopped
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    failed = "The backup failed" if what == "backup" else "The backup test failed"
    try:
        with places.ready(c["target"]) as address:
            repo = borg.Repo(address, secret, 60 if asked else settings.HOUR)   # the window can be busy with a long restore
            {"backup": back_up, "test": test}[what](repo, c)
        take_back()
        if address.unplug:
            tell("Backup finished" if what == "backup" else "Test finished", f"You can unplug {places.name(c['target'])}.")
        return 0
    except borg.Stopped:
        settings.update_state(error="The last backup was stopped before its end. The next one continues from there." if what == "backup" else "")
        return 0
    except places.Missing as e:
        if asked:
            settings.update_state(error=str(e))
        else:
            remind("A backup is due", f"{e} The backup then starts by itself.")
        return 0
    except (borg.BorgError, places.PlaceError, OSError) as e:
        if not asked and getattr(e, "kind", "").startswith("ConnectionClosed"):
            remind("A backup is due", f"The server {c['target']['host']} cannot be reached. It is tried again later.")
            return 0
        advice = ""
        if what == "backup" and getattr(e, "kind", "") == borg.DAMAGED:
            advice = f" {borg.ADVICE}"
        elif what == "backup" and getattr(e, "kind", "") == "Disconnected":
            again = settings.due(c, settings.state())
            advice = " Connect it again, and a new backup starts." if again else " Connect it again, and start a new backup."
        elif getattr(e, "kind", "") == borg.NOT_ALLOWED:
            advice = " It is under More, Use another disk or server."
        settings.update_state(error=f"{e}{advice}")
        tell(failed, f"{e}{advice}", urgent=True)
        return 1
    except Exception as e:   # a mistake in this program must never end the backups in silence
        settings.update_state(error=f"Valcon Backup made a mistake: {e!r}")
        tell(failed, f"Valcon Backup made a mistake: {e!r}", urgent=True)
        raise


def may_start(c):
    """Whether a backup is due that can start by itself. Not right after login, when everything else loads, and not during a game."""
    # The parent is the user's systemd, which starts with the login. Field 22 of its stat is when, in ticks since the computer started.
    with open("/proc/uptime") as now, open(f"/proc/{os.getppid()}/stat") as parent:
        since = float(now.read().split()[0]) - int(parent.read().rpartition(")")[2].split()[19]) / os.sysconf("SC_CLK_TCK")
    return since >= CALM and settings.due(c, settings.state()) and settings.passphrase() is not None and not settings.quiet()


def main():
    for _ in range(10):   # the window holds the lock for a moment when it looks whether a backup runs
        if lock := settings.take_lock():
            break
        time.sleep(.2)
    else:
        return 0
    result = 0
    with lock:
        try:
            request, c = settings.take_request(), settings.config()
            if not c:
                return 0
            if not request and may_start(c):
                result = do(c, "backup", settings.passphrase(), False)
                request = settings.take_request()
            while request:
                done = request.get("do") == "backup" and settings.state().get("last", 0) > request.get("time", 0)
                if not done and request.get("do") in ("backup", "test") and isinstance(request.get("passphrase"), str):
                    result = do(c, request["do"], request["passphrase"], True)
                request = settings.take_request()
        finally:
            (settings.RUN / "progress").unlink(missing_ok=True)
    return result
