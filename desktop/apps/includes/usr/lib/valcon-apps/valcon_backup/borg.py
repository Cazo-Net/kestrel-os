"""Talks to BorgBackup, which does all of the encryption, storage and checking.

The passphrase goes to Borg through a pipe, never on a command line or in its environment.
"""
import collections
import contextlib
import errno
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .settings import CONFIG, HOME

# Borg's modes in which the server or disk sees nothing of the content. The others are refused.
ENCRYPTED = ("repokey", "keyfile")
NOTES = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "borg"   # what Borg knows about each backup, to be faster
FULL = "There is not enough free space for the backup. Leave out large folders, or use a larger disk."
KEEP = ("--keep-within=2d", "--keep-daily=14", "--keep-weekly=8", "--keep-monthly=24")
SAY = {
    "PassphraseWrong": "That passphrase does not open this backup.",
    "Repository.DoesNotExist": "There is no backup in this place.",
    "Repository.InvalidRepository": "There is no backup in this place.",
    "LockTimeout": "The backup is in use. Perhaps a new one is being made right now, on this or another computer. Try again later.",
    "Repository.InsufficientFreeSpaceError": FULL,
    "Repository.StorageQuotaExceeded": "The server's storage limit for this backup is reached.",
    "Repository.ParentPathDoesNotExist": "The folder for the backup does not exist.",
    "ConnectionClosed": "The server did not answer, or BorgBackup is not installed on it.",
    "ConnectionClosedWithHint": "The server did not answer, or BorgBackup is not installed on it.",
    "PathNotAllowed": "The server does not allow backups in this folder.",
    "ConnectionBrokenWithHint": "The connection to the server was lost.",
    "Repository.AlreadyExists": "This place has a backup that is not complete. Rename its folder, then try again.",
    "Repository.PathAlreadyExists": "The folder for the backup has other files in it. Rename that folder, then try again.",
}
for _name in ("Cache.RepositoryReplay", "Cache.EncryptionMethodMismatch", "Cache.RepositoryAccessAborted", "Cache.CacheInitAbortedError",
              "Cache.RepositoryIDNotUnique", "RepositoryReplay", "EncryptionMethodMismatch", "RepositoryAccessAborted", "CacheInitAbortedError"):
    SAY[_name] = "This is not the backup that this computer knows. Someone may have replaced it with another or an older one, so nothing was done."
MISSING = "DoesNotExist", "InvalidRepository", "ParentPathDoesNotExist"
DISK = "The disk stopped answering. Connect it again, and test the backup."
SIGNS = (
    ("No space left on device", "NoSpace", FULL),
    ("Input/output error", "Disk", DISK),
    ("Permission denied", "Denied", "You may not write to this place. Make a folder “Valcon Backup” there that belongs to you."),
    ("Read-only file system", "Denied", "This disk can only be read, not written to."))
# Why ssh or the server's shell did not start Borg there, when it does not help to try again later
NOT_ALLOWED = "NotAllowed"
SSH_SIGNS = (
    ("HOST IDENTIFICATION HAS CHANGED", "KeyChanged", "The server's key is not the one that this computer knows. The server may have been set up again, "
     "but another computer can also be answering in its place. Ask whoever runs it."),
    ("Host key verification failed", NOT_ALLOWED, "This computer does not know the server yet. Choose “Allow this computer” first."),
    # with the bracket, because "connect to host …: Permission denied" means that this computer's own firewall refused
    (r"Permission denied \(", NOT_ALLOWED, "The server does not let this computer in. Choose “Allow this computer” first."),
    (r"\bborg: .*not found|not found: borg|Unknown command: borg", "NoBorg", "BorgBackup is not installed on the server."))
DAMAGED = "Damaged"
ADVICE = "Keep it for what can still be restored, and start a new backup in another place: More, Use another disk or server."
# Borg's names for its warnings about a file that was being written, and one that was deleted, while it made a backup
CHANGED = "FileChangedWarning", "BackupRaceConditionError"
GONE = "BackupFileNotFoundError"
# How a warning about a file ends when the system refused something: what Borg did, and the system's number for the reason
REFUSED = re.compile(r": (\w+): \[Errno (\d+)\] [\w /-]*(: '[^']*')?\Z")


class BorgError(Exception):
    """Something the user has to know, in words for the user. kind is Borg's name for it, or one from explain()."""

    def __init__(self, text, kind=""):
        super().__init__(text)
        self.kind = kind


class NotesDamaged(BorgError):
    """Not the backup is damaged, but what Borg notes about it in ~/.cache on this computer. It can make that again."""


class Stopped(Exception):
    """The user, or the system shutting down, stopped it."""


def literal(text):
    """Borg replaces {words} in comments."""
    return text.replace("{", "{{").replace("}", "}}")


def cage(*folders, network):
    """The start of a command line for a program that can change nothing but these folders, and reaches no other computer without network."""
    return ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", *(() if network else ("--unshare-net",)),
            *(a for f in map(os.path.realpath, folders) for a in ("--bind", f, f))]


def borg_runs():
    """Whether anyone runs Borg on this computer."""
    for p in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            if any(os.path.basename(w) == b"borg" for w in p.read_bytes().split(b"\0")[:2]):
                return True
        except OSError:
            pass
    return False


def only(path):
    """Borg's pattern for a path from its list and everything in it."""
    if "?" not in path:
        return f"pp:{path}"
    # In the list, a question mark can also stand for a byte that is no text, as in names from old systems
    return "re:^" + re.escape(path).replace(r"\?", "[?\udc80-\udcff]") + r"(/|\Z)"


class Repo:
    def __init__(self, address, passphrase, patience=60):
        """patience: how many seconds to wait while another program uses the backup."""
        self.address, self.rsh, self.gone, self.passphrase, self.patience = str(address), address.rsh, address.gone, passphrase, patience
        self.on_disk = self.address.startswith("/")
        self.process, self.gently, self.stopping = None, False, False
        self._guard = threading.RLock()   # stop() can be a signal handler, which interrupts run()

    def stop(self):
        with self._guard:
            self.stopping = True
            if self.process:
                self._end(self.process, self.gently)

    def _end(self, process, gently=False):
        with self._guard, contextlib.suppress(ProcessLookupError):
            if process.poll() is not None:
                return
            if gently:
                process.send_signal(signal.SIGINT)   # Borg keeps what it has copied so far, once it copies the next piece
                later = threading.Timer(20, self._end, [process])
                later.daemon = True
                later.start()
            else:
                os.killpg(process.pid, signal.SIGTERM)

    def environment(self, fd):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("BORG_", "PYTHON"))}
        env |= {"LC_ALL": "C.UTF-8", "BORG_PASSPHRASE_FD": str(fd), "BORG_EXIT_CODES": "modern", "BORG_DISPLAY_PASSPHRASE": "no",
                "BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK": "no",
                "BORG_RELOCATED_REPO_ACCESS_IS_OK": "yes",   # the same disk can be mounted under another name
                "BORG_HOST_ID": "valcon-backup"}   # for its locks. Without it, Borg takes the network card's address, which can change
        return env | ({"BORG_RSH": self.rsh} if self.rsh else {})

    def unlock(self):
        """Remove the locks that an interrupted backup left, on this computer and on the disk.

        Borg removes them only while no program has the number that is in them, and would wait in vain for the others.
        """
        folders = [*NOTES.glob("*")]
        if self.on_disk:
            folders.append(Path(self.address))
        left = [f / name for f in folders for name in ("lock.exclusive", "lock.roster") if os.path.lexists(f / name)]
        if left and not borg_runs():
            for lock in left:
                with contextlib.suppress(OSError):   # Borg says what is wrong with the disk
                    shutil.rmtree(lock) if lock.is_dir() and not lock.is_symlink() else lock.unlink()

    def _hopeless(self, command, warning):
        """The reason to stop, if a warning about one file means that the disk Borg writes to is full or gone. Borg would try all the others."""
        m = REFUSED.search(warning)
        if not m:
            return None
        doing, number = m[1], int(m[2])
        if command == "extract":
            return BorgError(FULL, "NoSpace") if number in (errno.ENOSPC, errno.EDQUOT) else None
        if command != "create" or doing != "read" or not self.on_disk:   # Borg says "read" also when it could not write to the backup
            return None
        if number == errno.EIO:   # this can also be about the disk with the file
            try:
                with tempfile.TemporaryFile(dir=self.address) as f:
                    f.write(b"x")
                    f.flush()
                    os.fsync(f.fileno())
                return None
            except OSError:
                pass
        return self.explain([("", m[0])], []) if any(sign in m[0] for sign, _, _ in SIGNS) else BorgError(DISK, "Disk")

    def _away(self, error):
        """Whether the disk was taken away, so that Borg's own reason misleads."""
        if not self.on_disk:
            return False
        for n in range(1 if error.kind in SAY or error.kind == "NoSpace" else 10):   # the system can notice it a moment later than Borg
            time.sleep(.2 if n else 0)
            if self.gone():
                return True
        return False

    def _whose(self, error):
        """Say how to take over a backup of another user. On a disk with a Linux file system, a new computer can know its owner by another number."""
        try:
            if os.stat(self.address).st_uid == os.getuid():
                return error
        except OSError:
            return error
        folder = shlex.quote(os.path.realpath(self.address))
        return BorgError("The backup on this disk belongs to another user, perhaps of your old computer. To take it over, open the disk in Valcon Files, "
                         f"run this in a terminal, and try again: sudo chown -R \"$USER\" {folder}", error.kind)

    def _ask_ssh(self, error):
        """Find out why the connection closed. Borg misses what ssh says when both end at the same moment."""
        server = "/".join(self.address.split("/")[:3])
        try:
            said = subprocess.run([*shlex.split(self.rsh), server, "borg --version"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                  errors="replace", timeout=30).stderr
        except (OSError, subprocess.TimeoutExpired):
            return error
        return self.explain([(error.kind, "")], [t for t in said.split("\n") if t.strip()])

    def run(self, command, *args, archive=None, cwd="/", line=None, note=None, within=(), **settings):
        """Run a Borg command. line gets each line of its output, note its progress messages. within: a cage() for it.

        Returns the warnings, each with Borg's name for it. Raises BorgError when Borg could not do it, and Stopped after stop().
        """
        how = {"archive": archive, "cwd": cwd, "line": line, "note": note, "within": within, **settings}
        try:
            return self._run(command, *args, **how)
        except BorgError as error:
            # A power cut during a backup, or up to half a minute after it, damages Borg's notes on this computer, and
            # Borg doesn't always say that it was them. So make them again once. A check reads the whole backup, not them.
            if error.kind != DAMAGED or command == "check" and not isinstance(error, NotesDamaged):
                raise
            try:
                self._run("delete", "--cache-only", archive=None)
            except BorgError:
                raise error from None
            return self._run(command, *args, **how)

    def _run(self, command, *args, archive, cwd="/", line=None, note=None, within=(), **settings):
        self.unlock()
        read, write = os.pipe()
        os.write(write, self.passphrase.encode())
        os.close(write)
        where = self.address + (f"::{archive}" if archive else "")
        options = [a for a in args if a.startswith("-")]
        rest = [a for a in args if not a.startswith("-")]
        try:
            with self._guard:
                if self.stopping:
                    raise Stopped
                self.gently = command == "create"
                self.process = p = subprocess.Popen(
                    [*within, "borg", *command.split(), "--log-json", f"--lock-wait={self.patience}", *options, where, *rest],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="surrogateescape",
                    cwd=cwd, env=self.environment(read) | settings, pass_fds=(read,), start_new_session=True)
                if self.stopping:   # by a signal that came just now
                    self._end(p, self.gently)
        except FileNotFoundError as e:
            raise BorgError({"borg": "BorgBackup is not installed.", "bwrap": "Bubblewrap is not installed."}.get(e.filename, str(e))) from None
        except OSError as e:
            if e.errno == errno.E2BIG:
                raise BorgError("Too many files were chosen one by one. Choose their folder.") from None
            raise
        finally:
            os.close(read)
        warnings, errors, other, hopeless = [], [], collections.deque(maxlen=5), []

        def messages():
            for text in p.stderr:
                try:
                    m = json.loads(text)
                    kind = m["type"]
                except (ValueError, KeyError, TypeError):
                    other.append(text.strip())
                    continue
                if kind != "log_message":
                    if note:
                        note(m)
                elif m.get("levelname") == "WARNING":
                    warnings.append((m.get("msgid") or "", m["message"]))
                    if not hopeless and (reason := self._hopeless(command, m["message"])):
                        hopeless.append(reason)
                        self._end(p)
                elif m.get("levelname") in ("ERROR", "CRITICAL"):
                    errors.append((m.get("msgid") or "", m["message"]))
        reader = threading.Thread(target=messages)
        reader.start()
        try:
            for text in p.stdout:
                if line:
                    line(text)
        except BaseException:
            self._end(p)
            raise
        finally:
            code = p.wait()
            reader.join()
            p.stdout.close()
            p.stderr.close()
        if self.stopping:
            raise Stopped
        if within and any(t.startswith("bwrap: ") for t in other):   # it ends with 1, which from Borg only means a warning
            raise BorgError(f"Borg could not be shut in, so nothing was done: {other[-1]}")
        if not hopeless and (code in (0, 1) or 100 <= code <= 127):
            return warnings
        error = (hopeless or [self.explain(errors, [t for t in other if t] + [w for _, w in warnings if w.startswith("Remote: ")])])[0]
        if any(f"{NOTES}/" in m for _, m in errors) and error.kind == DAMAGED:
            raise NotesDamaged(str(error), error.kind)
        if self._away(error):
            raise BorgError("The disk was disconnected before the end.", "Disconnected")
        if error.kind == "Denied" and self.on_disk:
            error = self._whose(error)
        if error.kind.startswith("ConnectionClosed") and "ssh: " not in str(error):
            error = self._ask_ssh(error)
        elif error.kind == "ConnectionBrokenWithHint":   # also when ssh never got there and ended just before Borg's first words to it
            again = self._ask_ssh(BorgError("", "ConnectionClosed"))
            error = again if "ssh: " in str(again) or again.kind != "ConnectionClosed" else error
        elif error.kind == "KeyChanged" and "ssh-keygen" not in str(error):   # Borg missed the end, with the command that accepts the new key
            again = self._ask_ssh(BorgError("", "ConnectionClosed"))
            error = again if again.kind == "KeyChanged" else error
        raise error

    @staticmethod
    def explain(errors, other):
        """Turn Borg's error messages, and what else was printed, into one for the user."""
        text = "\n".join([m for _, m in errors] + other)
        for kind, _ in errors:
            if kind.startswith("ConnectionClosed"):
                for sign, why, meaning in SSH_SIGNS:
                    if re.search(sign, text):
                        fix = re.search("ssh-keygen -f .* -R .*", text) if why == "KeyChanged" else None
                        return BorgError(meaning + (f" To accept the new key, first run this in a terminal: {fix[0]}" if fix else ""), why)
                return BorgError(" ".join([SAY[kind], *(t.removeprefix("Remote: ") for t in other[-1:])]), kind)
            if kind in SAY:
                return BorgError(SAY[kind], kind)
        for sign, kind, meaning in SIGNS:
            if sign in text:
                return BorgError(meaning, kind)
        kind, reported = next((e for e in errors if e[0]), (errors or [("", (other or ["it gave no reason."])[-1])])[0])
        if re.search("Integrity|TAM|Decompression|CheckNeeded|ObjectNotFound|NoManifest|InvalidRepositoryConfig|Key(file)?(Invalid|NotFound)", kind):
            return BorgError("This backup is damaged.", DAMAGED)
        # Borg has no message for every kind of damage. Then it prints how it failed, with the reason in a line like this one.
        reason = re.findall(r"^[\w.]*(?:Error|Exception)\b.*", "\n".join(m for _, m in errors), re.MULTILINE)
        if kind in ("Exception", "FileNotFoundError") and reason and not reason[-1].startswith(("MemoryError", "OSError")):
            return BorgError(f"This backup cannot be read. It may be damaged: {reason[-1]}", DAMAGED)
        return BorgError("The backup program reported: " + (reason or [reported])[-1].strip().split("\n")[-1], kind)

    # What Valcon Backup does with it

    def exists(self):
        """Whether there is a backup here. The passphrase does not matter."""
        try:
            self.run("info", "--json")
            return True
        except BorgError as e:
            if e.kind.endswith(MISSING):
                return False
            if e.kind == "PassphraseWrong":
                return True
            raise

    def create_repository(self):
        self.run("init", "--encryption=repokey-blake2", "--make-parent-dirs")
        if self.on_disk:
            self.run("config", "additional_free_space", "200M")   # Borg needs space even to delete

    def check_access(self):
        """Raises BorgError unless the passphrase opens this backup and its content is encrypted."""
        mode = self.json("info")["encryption"]["mode"]
        if not mode.startswith(ENCRYPTED):
            raise BorgError("The backup in this place is not encrypted, so Valcon Backup does not use it.", "NotEncrypted")

    def json(self, command, *args, **how):
        out = []
        self.run(command, "--json", *args, line=out.append, **how)
        return json.loads("".join(out))

    def archives(self):
        """The backups, the newest first. comment holds what the backup's own computer noted."""
        found = []
        for a in self.json("list", "--format={comment}{hostname}{username}")["archives"]:
            try:
                about = json.loads(a.get("comment") or "")
            except ValueError:
                about = {}
            found.append({"name": a["archive"], "time": a["time"], "host": a.get("hostname", ""), "user": a.get("username", ""),
                          "home": about.get("home", "") if isinstance(about, dict) else ""})
        return sorted(found, key=lambda a: a["time"])[::-1]   # of two in the same second, Borg lists the later one last

    def files(self, archive, line):
        """Calls line with a dictionary for each file and folder."""
        self.run("list", "--json-lines", "--format={type}{path}{size}{mtime}", archive=archive, line=lambda t: line(json.loads(t)))

    def create(self, archive, folders, leave_out, comment, note=None):
        """Returns the warnings and the statistics."""
        out = []
        warnings = self.run("create", "--json", "--progress", "--one-file-system", "--exclude-caches", "--compression=auto,zstd",
                            "--checkpoint-interval=600", f"--comment={literal(comment)}", *(f"--exclude={p}" for p in leave_out),
                            *folders, archive=archive, line=out.append, note=note)
        return warnings, json.loads("".join(out))["archive"]["stats"]

    def delete(self, archive):
        self.run("delete", archive=archive)

    def give_back(self):
        """Give the space of deleted backups back."""
        self.run("compact")

    def thin_out(self, prefix):
        """Delete old backups of this computer only, and give their space back."""
        self.run("prune", f"--glob-archives={prefix}*", *KEEP)
        self.give_back()

    def test(self, archive, note=None):
        """Read and decrypt everything in a backup, without writing it anywhere."""
        return self.run("extract", "--dry-run", "--progress", archive=archive, note=note)

    def extract(self, archive, paths, staging, note=None):
        """Bring files back into staging/files. staging is a new private folder.

        Borg before 1.4.5 follows links in a backup that was made to do harm (CVE-2026-62268). So it is shut in while it writes files:
        it can change only staging and the backup itself, which gets its lock. It can read the rest of the computer, so it gets
        a network only when the backup is on a server.
        """
        files, own, keys = staging / "files", staging / "borg", CONFIG.parent / "borg/keys"
        for folder in (files, own):
            folder.mkdir()
        writable = [staging, self.address] if self.on_disk else [staging]
        try:
            return self.run("extract", "--progress", "--sparse", *map(only, paths), archive=archive, cwd=files, note=note,
                            within=cage(*writable, network=not self.on_disk),
                            BORG_BASE_DIR=str(own), **({"BORG_KEYS_DIR": str(keys)} if keys.is_dir() else {}))
        except BorgError as e:
            if e.kind == "NoSpace":
                raise BorgError("There is not enough free space on this computer for these files.", e.kind) from e
            if e.kind == DAMAGED:
                raise BorgError(f"{e} Choose fewer folders to bring back the others, or try an older backup.", e.kind) from e
            raise

    def export_key(self, path):
        self.run("key export", str(path))
