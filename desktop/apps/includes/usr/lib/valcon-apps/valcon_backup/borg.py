"""Talks to BorgBackup, which does all of the encryption, storage and checking.

The passphrase goes to Borg through a pipe, never on a command line or in its environment.
"""
import collections
import errno
import json
import os
import re
import signal
import subprocess
import threading

# Borg's modes in which the server or disk sees nothing of the content. The others are refused.
ENCRYPTED = ("repokey", "keyfile")
FULL = "There is not enough free space for the backup. Leave out large folders, or use a larger disk."
KEEP = ("--keep-within=2d", "--keep-daily=14", "--keep-weekly=8", "--keep-monthly=24")
SAY = {
    "PassphraseWrong": "That passphrase does not open this backup.",
    "Repository.DoesNotExist": "There is no backup in this place.",
    "Repository.InvalidRepository": "There is no backup in this place.",
    "LockTimeout": "The backup is in use, perhaps by another computer. Try again later.",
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
SIGNS = (
    ("No space left on device", "NoSpace", FULL),
    ("Input/output error", "Disk", "The disk stopped answering. Connect it again, and test the backup."),
    ("Permission denied", "Denied", "You may not write to this place. Make a folder “Valcon Backup” there that belongs to you."),
    ("Read-only file system", "Denied", "This disk can only be read, not written to."))
DAMAGED = "Damaged"
ADVICE = "Keep it for what can still be restored, and start a new backup in another place: More, Use another disk or server."
# Borg's names for its warnings about a file that was being written, and one that was deleted, while it made a backup
CHANGED = "FileChangedWarning", "BackupRaceConditionError"
GONE = "BackupFileNotFoundError"


class BorgError(Exception):
    """Something the user has to know, in words for the user. kind is Borg's name for it, or one from explain()."""

    def __init__(self, text, kind=""):
        super().__init__(text)
        self.kind = kind


class Stopped(Exception):
    """The user, or the system shutting down, stopped it."""


def literal(text):
    """Borg replaces {words} in comments."""
    return text.replace("{", "{{").replace("}", "}}")


def only(path):
    """Borg's pattern for a path from its list and everything in it."""
    if "?" not in path:
        return f"pp:{path}"
    # In the list, a question mark can also stand for a byte that is no text, as in names from old systems
    return "re:^" + re.escape(path).replace(r"\?", "[?\udc80-\udcff]") + r"(/|\Z)"


class Repo:
    def __init__(self, address, passphrase):
        self.address, self.rsh, self.passphrase = str(address), address.rsh, passphrase
        self.process, self.stopping = None, False
        self._guard = threading.RLock()   # stop() can be a signal handler, which interrupts run()

    def stop(self):
        with self._guard:
            self.stopping = True
            if self.process and self.process.poll() is None:
                self.process.send_signal(signal.SIGINT)   # Borg keeps what it has copied so far

    def environment(self, fd):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("BORG_", "PYTHON"))}
        env |= {"LC_ALL": "C.UTF-8", "BORG_PASSPHRASE_FD": str(fd), "BORG_EXIT_CODES": "modern", "BORG_DISPLAY_PASSPHRASE": "no",
                "BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK": "no",
                "BORG_RELOCATED_REPO_ACCESS_IS_OK": "yes"}   # the same disk can be mounted under another name
        return env | ({"BORG_RSH": self.rsh} if self.rsh else {})

    def run(self, command, *args, archive=None, cwd="/", line=None, note=None):
        """Run a Borg command. line gets each line of its output, note its progress messages.

        Returns the warnings, each with Borg's name for it. Raises BorgError when Borg could not do it, and Stopped after stop().
        """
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
                self.process = p = subprocess.Popen(
                    ["borg", *command.split(), "--log-json", "--lock-wait=60", *options, where, *rest],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="surrogateescape",
                    cwd=cwd, env=self.environment(read), pass_fds=(read,), start_new_session=True)
                if self.stopping:
                    p.send_signal(signal.SIGINT)
        except FileNotFoundError:
            raise BorgError("BorgBackup is not installed.") from None
        except OSError as e:
            if e.errno == errno.E2BIG:
                raise BorgError("Too many files were chosen one by one. Choose their folder.") from None
            raise
        finally:
            os.close(read)
        warnings, errors, other = [], [], collections.deque(maxlen=5)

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
                elif m.get("levelname") in ("ERROR", "CRITICAL"):
                    errors.append((m.get("msgid") or "", m["message"]))
        reader = threading.Thread(target=messages)
        reader.start()
        try:
            for text in p.stdout:
                if line:
                    line(text)
        except BaseException:
            p.kill()
            raise
        finally:
            code = p.wait()
            reader.join()
            p.stdout.close()
            p.stderr.close()
        if self.stopping:
            raise Stopped
        if code == 0 or code == 1 or 100 <= code <= 127:
            return warnings
        raise self.explain(errors, [t for t in other if t] + [w for _, w in warnings if w.startswith("Remote: ")])

    @staticmethod
    def explain(errors, other):
        """Turn Borg's error messages, and what else was printed, into one for the user."""
        for kind, _ in errors:
            if kind in SAY:
                more = other[-1:] if kind.startswith("ConnectionClosed") else []
                return BorgError(" ".join([SAY[kind], *more]), kind)
        text = "\n".join([m for _, m in errors] + other)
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
        if self.address.startswith("/"):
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

    def thin_out(self, prefix):
        """Delete old backups of this computer only, and give their space back."""
        self.run("prune", f"--glob-archives={prefix}*", *KEEP)
        self.run("compact")

    def test(self, archive, note=None):
        """Read and decrypt everything in a backup, without writing it anywhere."""
        return self.run("extract", "--dry-run", "--progress", archive=archive, note=note)

    def extract(self, archive, paths, folder, note=None):
        try:
            return self.run("extract", "--progress", *map(only, paths), archive=archive, cwd=folder, note=note)
        except BorgError as e:
            if e.kind == "NoSpace":
                raise BorgError("There is not enough free space on this computer for these files.", e.kind) from e
            if e.kind == DAMAGED:
                raise BorgError(f"{e} Choose fewer folders to bring back the others, or try an older backup.", e.kind) from e
            raise

    def export_key(self, path):
        self.run("key export", str(path))
