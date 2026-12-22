"""What the user chose, what happened last, and when the next backup is due.

  ~/.config/valcon-backup/config.json        where, what and when
  ~/.config/valcon-backup/passphrase         only if the user lets backups start by themselves
  ~/.local/state/valcon-backup/state.json    the last result
  $XDG_RUNTIME_DIR/valcon-backup/            the running backup: its lock, its progress and what was asked for
"""
import fcntl
import json
import os
import re
import secrets
import subprocess
import time
from pathlib import Path

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "valcon-backup"
STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "valcon-backup"
RUN = Path(os.environ.get("XDG_RUNTIME_DIR") or STATE) / "valcon-backup"
UNITS = CONFIG.parent / "systemd/user"
HOUR = 3600
# Less than a day and a week, so that a backup does not slip to a later hour each time, or past the timer's last look of the day
EVERY = {"day": 16 * HOUR, "week": 156 * HOUR}


def write(path, text):
    """Write a private file so that a crash leaves the old one or the new one."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    new = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
    try:
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, path)
    except BaseException:
        new.unlink(missing_ok=True)
        raise


def read(path):
    try:
        found = json.loads(path.read_text(encoding="utf-8", errors="surrogateescape"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def config():
    return read(CONFIG / "config.json")


def save_config(c):
    write(CONFIG / "config.json", json.dumps(c, indent=1))


def new_config(target, when):
    return {"id": secrets.token_hex(4), "target": target, "folders": [str(HOME)], "leave_out": [], "when": when}


def state():
    return read(STATE / "state.json")


def update_state(**changes):
    write(STATE / "state.json", json.dumps(state() | changes, indent=1))


def passphrase():
    try:
        return (CONFIG / "passphrase").read_text(encoding="utf-8")
    except OSError:
        return None


def keep_passphrase(text):
    if text is None:
        (CONFIG / "passphrase").unlink(missing_ok=True)
    else:
        write(CONFIG / "passphrase", text)


def due(c, s, now=None):
    now = now or time.time()
    every = EVERY.get(c.get("when"))
    last = s.get("last", 0)
    return bool(every) and (now - last >= every or last > now + HOUR)   # a clock that was set back counts as due


# The running backup

def take_lock():
    """Returns the lock, or None while another backup runs. It is released when the file is closed."""
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    f = open(os.open(RUN / "lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def running():
    lock = take_lock()
    if lock:
        lock.close()
    return lock is None


def ask(what, secret):
    """Leave a request for the worker. The passphrase stays in memory: this folder is a tmpfs."""
    write(RUN / "ask", json.dumps({"do": what, "passphrase": secret, "time": time.time()}))


def asked():
    """Whether a request waits for the worker."""
    return (RUN / "ask").exists()


def starting():
    """Whether systemd is starting the worker, or runs it. On a slow computer, that takes a while."""
    return systemctl("is-active", "valcon-backup.service").stdout.strip() == "activating"


def take_request():
    request = read(RUN / "ask")
    (RUN / "ask").unlink(missing_ok=True)
    return request


# Starting it. Between two backups nothing of this app is in memory: systemd waits for the time or the disk.

def systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def quiet():
    """Whether a game or a heavy scan runs. Afterwards, valcon-quiet starts the timer again, and that looks at once whether a backup is due."""
    return systemctl("is-active", "valcon-quiet.service").stdout.strip() in ("active", "activating")


def schedule(c):
    """Let systemd start the worker when a backup can be due, and when the backup disk is connected."""
    for old in UNITS.glob("*.device.wants/valcon-backup.service"):
        old.unlink()
        try:
            old.parent.rmdir()
        except OSError:
            pass
    automatic = c.get("when") in EVERY
    target = c.get("target", {})
    if automatic and target.get("kind") == "disk" and re.fullmatch(r"[0-9A-Fa-f-]+", target["uuid"]):
        name = f"dev-disk-by\\x2duuid-{target['uuid'].replace('-', chr(92) + 'x2d')}.device.wants"
        (UNITS / name).mkdir(parents=True, exist_ok=True)
        (UNITS / name / "valcon-backup.service").symlink_to("/usr/lib/systemd/user/valcon-backup.service")
    systemctl("daemon-reload")
    done = systemctl(*(("enable", "--now") if automatic else ("disable", "--now")), "valcon-backup.timer")
    return done.returncode == 0
