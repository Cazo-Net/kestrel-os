"""Makes the backup, away from the window: systemd starts it, it does what is due or asked for, and it ends."""
import datetime
import json
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import borg, places, settings
from .settings import HOME

REMIND = 3 * 24 * settings.HOUR
CALM = 300         # seconds after start-up in which no backup starts by itself
MOST = 200         # warnings that are kept


def tell(title, text, urgent=False):
    """Show a notification. The desktop reads its text as markup."""
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    subprocess.run(["busctl", "--user", "--", "call", "org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                    "Notify", "susssasa{sv}i", "Valcon Backup", "0", "valcon-backup", title, text, "0",
                    "2", "desktop-entry", "s", "valcon-backup", "urgency", "y", "2" if urgent else "1", "-1"], capture_output=True)


def left_out(c):
    """Borg patterns for what is never copied: caches, the trash, and what belongs to this computer's backups."""
    never = [HOME / ".cache", HOME / ".local/share/Trash", settings.CONFIG, settings.STATE, HOME / ".config/borg"]
    return [f"pp:{p}" for p in (*never, *c.get("leave_out", []))] + [f"sh:{HOME}/.var/app/*/cache", f"sh:{HOME}/.valcon-restore-*"]


def vaults():
    """The state of the user's vaults. A vault that changes while it is copied can end up with a list that does not fit its data."""
    seen = {}
    for vault in (HOME / "Vaults").glob("*/vault.json"):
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
        warnings.append("A vault was being changed all the time. Lock your vaults and back up again.")
    warnings += [f"{f}: this folder does not exist" for f in c["folders"] if not Path(f).is_dir()]
    settings.update_state(last=time.time(), error="", waiting=False, warned=len(warnings), warnings=warnings[:MOST],
                          bytes=stats["original_size"], files=stats["nfiles"])
    Progress("tidy")
    repo.thin_out(prefix)


def test(repo, c):
    ours = [a for a in repo.archives() if a["name"].startswith(f"valcon-{c['id']}-")] or repo.archives()
    if not ours:
        raise borg.BorgError("There is no backup to test yet.")
    try:
        warnings = repo.test(ours[0]["name"], Progress("test"))
        if warnings:
            raise borg.BorgError(warnings[0])
    except borg.BorgError as e:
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
    try:
        with places.ready(c["target"]) as address:
            repo = borg.Repo(address, secret)
            {"backup": back_up, "test": test}[what](repo, c)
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
            remind("A backup is due", str(e) + " The backup then starts by itself.")
        return 0
    except (borg.BorgError, places.PlaceError, OSError) as e:
        if not asked and getattr(e, "kind", "").startswith("ConnectionClosed"):
            remind("A backup is due", f"{places.name(c['target']).capitalize()} cannot be reached. It is tried again later.")
            return 0
        settings.update_state(**({"error": str(e)} if what == "backup" else {"tested": time.time(), "test_error": str(e)}))
        tell("The backup failed" if what == "backup" else "The backup test failed", str(e), urgent=True)
        return 1


def main():
    lock = settings.take_lock()
    if not lock:
        return 0
    result = 0
    with lock:
        try:
            c, request = settings.config(), settings.take_request()
            if not c:
                return 0
            if not request:
                with open("/proc/uptime") as f:
                    calm = float(f.read().split()[0]) < CALM
                secret = settings.passphrase()
                if calm or secret is None or not settings.due(c, settings.state()):
                    return 0
                result = do(c, "backup", secret, False)
            while request:
                if request.get("do") in ("backup", "test") and isinstance(request.get("passphrase"), str):
                    result = do(c, request["do"], request["passphrase"], True)
                request = settings.take_request()
        finally:
            (settings.RUN / "progress").unlink(missing_ok=True)
    return result


if __name__ == "__main__":
    sys.exit(main())
