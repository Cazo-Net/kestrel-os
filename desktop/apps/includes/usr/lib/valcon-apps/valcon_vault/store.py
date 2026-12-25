"""The vault on disk. All encryption is libsodium's, through PyNaCl; nothing here invents any.

A vault is a folder:

  vault.json    the format, the settings of the password function, and the vault's random key,
                locked with a key made from the password (Argon2id, then XSalsa20-Poly1305).
                Until a password change has reached every file, also the key before it
  index         the list of entries, their files and the activity record
  index.old     the list before the last change, used if index is damaged
  index.kept-1  a list that was set aside: a damaged one, or a spare one that is newer than
                index because only a part of the vault was copied. While there is one, no
                data is deleted, because it may name some that index does not
  data/         one encrypted file for each text and each attached file

index and everything in data/ are secretstreams (XChaCha20-Poly1305 in pieces). Each is
bound to its vault and its own name, so files cannot be swapped, cut short or changed
without the vault noticing. Someone with the folder can still see how many files it has,
their sizes and their dates.

A vault can come from someone else, who then knows its key. So nothing in one is trusted,
not even what the key opens: the list must have the right shape before a name in it is used
for a file, and links are not followed.
"""
import base64
import contextlib
import copy
import ctypes
import datetime
import errno
import fcntl
import hashlib
import itertools
import json
import os
import re
import secrets
import shutil
import stat
import threading
import unicodedata
from pathlib import Path

import nacl.bindings as sodium
import nacl.exceptions
import nacl.pwhash.argon2id as argon
from nacl.secret import SecretBox

FORMAT = "valcon-vault/1"
PIECE = 1 << 20                # plain bytes in one piece of a stream
SEALED = PIECE + sodium.crypto_secretstream_xchacha20poly1305_ABYTES
HEADER = sodium.crypto_secretstream_xchacha20poly1305_HEADERBYTES
MORE, FINAL = sodium.crypto_secretstream_xchacha20poly1305_TAG_MESSAGE, sodium.crypto_secretstream_xchacha20poly1305_TAG_FINAL
OPS, MEMORY = argon.OPSLIMIT_MODERATE, argon.MEMLIMIT_MODERATE   # 256 MiB, about half a second
MOST_OPS, MOST_MEMORY = 20, 2 << 30   # refuse a vault that asks for more, it could freeze the computer
SHORTEST = 12
EASY = 33                      # bits: about nine billion guesses
guesses = ctypes.CDLL("libzxcvbn.so.0").ZxcvbnMatch   # estimates how many guesses find a password, in bits
guesses.argtypes, guesses.restype = (ctypes.c_char_p, ctypes.POINTER(ctypes.c_char_p), ctypes.c_void_p), ctypes.c_double

NAME = re.compile("[0-9a-f]{32}").fullmatch
LEFTOVER = re.compile(r"\.[0-9a-f]{16}\.new").fullmatch   # a write that a crash cut short


class VaultError(Exception):
    """Something the user has to know, in words for the user."""


class Stopped(Exception):
    """The user stopped a copy."""


class WrongPassword(VaultError):
    pass


class Damaged(VaultError):
    pass


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="milliseconds")


def is_time(text):
    try:
        return bool(datetime.datetime.fromisoformat(text).astimezone())
    except (ValueError, OverflowError):
        return False


# What a list of entries looks like. See fits()
FILE = {"id": NAME, "name": str, "data": NAME, "size": int, "sha256": re.compile("[0-9a-f]{64}").fullmatch, "added": is_time}
ENTRY = {"id": NAME, "title": str, "created": is_time, "changed": is_time, "text": lambda t: not t or NAME(t), "files": [FILE]}
EVENT = {"time": is_time, "event": str, "entry": str, "file": str, "sha256": str}
INDEX = {"revision": int, "entries": [ENTRY], "log": [EVENT], "gone": [NAME]}   # gone: data to delete


def fits(value, shape):
    """Whether something from JSON has a shape: a type, a test for text, a list of one shape, or a dict of shapes."""
    if isinstance(shape, dict):
        return type(value) is dict and value.keys() == shape.keys() and all(fits(value[k], s) for k, s in shape.items())
    if isinstance(shape, list):
        return type(value) is list and all(fits(v, shape[0]) for v in value)
    if shape is int:
        return type(value) is int and 0 <= value < 1 << 60
    return type(value) is str and (shape is str or bool(shape(value)))


def check_password(password, name=""):
    """Raise unless a new password can protect a vault. A password made from the vault's name counts as easy."""
    if len(password) < SHORTEST:
        raise VaultError(f"Use at least {SHORTEST} characters. Four or more unrelated words work well.")
    words = [w.encode() for w in re.findall(r"\w+", name.lower())]
    if guesses(password[:200].encode(errors="replace"), (ctypes.c_char_p * (len(words) + 1))(*words), None) < EASY:
        raise VaultError("This password is too easy to guess. Four or more unrelated words work well.")


def password_key(password, salt, ops, memory):
    text = unicodedata.normalize("NFC", password).encode()
    try:
        return argon.kdf(SecretBox.KEY_SIZE, text, salt, opslimit=ops, memlimit=memory)
    except nacl.exceptions.RuntimeError as e:   # it is a CryptoError too, as if the password was wrong
        raise VaultError(f"There is not enough free memory for this vault, which needs {memory >> 20} MB. Close other programs and try again.") from e


def sync_folder(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    except OSError as e:
        if e.errno != errno.EINVAL:   # some file systems can't do this for a folder
            raise
    finally:
        os.close(fd)


def write_whole(path, pieces):
    """Write a private file so that a crash leaves the old one or the new one, never half of it."""
    new = path.with_name(f".{secrets.token_hex(8)}.new")
    try:
        with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            for piece in pieces:
                f.write(piece)
            f.flush()
            os.fsync(f.fileno())
        os.replace(new, path)
    except BaseException:
        new.unlink(missing_ok=True)
        raise
    with contextlib.suppress(OSError):   # the new file is in its place: with an error, the caller would undo only the rest
        sync_folder(path.parent)


def seal(key, name, pieces):
    """Encrypt an iterable of bytes. name is bound to the result."""
    state = sodium.crypto_secretstream_xchacha20poly1305_state()
    yield sodium.crypto_secretstream_xchacha20poly1305_init_push(state, key)
    held = b""
    for piece in pieces:
        held += piece
        while len(held) > PIECE:
            yield sodium.crypto_secretstream_xchacha20poly1305_push(state, held[:PIECE], name, MORE)
            held = held[PIECE:]
    yield sodium.crypto_secretstream_xchacha20poly1305_push(state, held, name, FINAL)


def unseal(keys, name, f):
    """Decrypt a file piece by piece, with whichever key fits. Raises Damaged unless all of it is there and unchanged."""
    def pull(state, sealed):
        try:
            return sodium.crypto_secretstream_xchacha20poly1305_pull(state, sealed, name)
        except (nacl.exceptions.CryptoError, ValueError) as e:
            raise Damaged("A file in this vault is damaged or was changed outside Valcon Vault.") from e

    header, sealed = f.read(HEADER).ljust(HEADER, b"\0"), f.read(SEALED)
    for key in keys:
        state = sodium.crypto_secretstream_xchacha20poly1305_state()
        sodium.crypto_secretstream_xchacha20poly1305_init_pull(state, header, key)
        try:
            piece, tag = pull(state, sealed)
            break
        except Damaged:
            if key is keys[-1]:
                raise
    yield piece
    while tag != FINAL:
        piece, tag = pull(state, f.read(SEALED))
        yield piece
    if f.read(1):
        raise Damaged("A file in this vault has extra data at its end.")


def open_plain(path):
    """Open a file of a vault to read it. Something else in its place, such as a link or a pipe, is refused."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise Damaged(f"{path.name} in this vault is not a file.")
    return open(fd, "rb")


def until(stopped, pieces):
    """The same pieces, until the user stops the work."""
    for piece in pieces:
        if stopped():
            raise Stopped
        yield piece


def lock_key(key, other):
    """One key, locked with another."""
    return base64.b64encode(SecretBox(key).encrypt(other)).decode()


def check_place(folder):
    """Raise unless a folder and the one above it are real folders of this user. The first may still be missing.

    Whoever can change a client's folder could put a link there, which leads to another client's vaults.
    """
    if not folder.is_absolute():
        raise VaultError("Give the full path of the folder for vaults.")
    for path in (folder.parent, folder):
        try:
            about = path.lstat()
        except FileNotFoundError:
            if path == folder:
                return
            raise VaultError(f"{path} does not exist.") from None
        except OSError as e:
            raise VaultError(f"{path} cannot be used: {e.strerror}.") from e
        if not stat.S_ISDIR(about.st_mode) or about.st_uid != os.getuid():
            raise VaultError(f"{path} is a link, a file, or belongs to another user, so vaults are not kept there.")


def is_vault(folder):
    return os.path.isfile(Path(folder) / "vault.json")   # not Path.is_file, which raises an error in a folder that may not be opened


class Vault:
    """An open vault. Safe to use from several threads."""

    def __init__(self, folder, keys, header, lock):
        self.folder, self.data, self._keys, self._header, self._lock = folder, folder / "data", keys, header, lock
        self._busy = threading.RLock()
        self.notice = ""         # what the user should know about the list that was opened
        self._aside = ""         # the list to set aside at the next change
        self._index = {"revision": 0, "entries": [], "log": [], "gone": []}
        self._named, self._kept = set(), set()   # data files that index and index.old name
        self._deleted = set()

    # Opening and closing

    @staticmethod
    def _take(folder):
        lock = open(os.open(folder / ".lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock.close()
            raise VaultError("This vault is already open in another window.") from None
        return lock

    @staticmethod
    def _header_for(keys, vault_id, password):
        salt = secrets.token_bytes(argon.SALTBYTES)
        return {"format": FORMAT, "id": vault_id, "key": lock_key(password_key(password, salt, OPS, MEMORY), keys[0]),
                "older": [lock_key(keys[0], k) for k in keys[1:]],
                "password": {"function": "argon2id13", "salt": base64.b64encode(salt).decode(), "ops": OPS, "memory": MEMORY}}

    def _use(self, header, keys):
        write_whole(self.folder / "vault.json", [json.dumps(header, indent=1).encode()])
        self._header, self._keys = header, keys

    @classmethod
    def create(cls, folder, password):
        folder = Path(folder)
        check_password(password, folder.name)
        try:
            folder.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            raise VaultError(f"There is already a folder called {folder.name}. Choose another name.") from None
        vault = None
        try:
            (folder / "data").mkdir(mode=0o700)
            keys = [secrets.token_bytes(SecretBox.KEY_SIZE)]
            header = cls._header_for(keys, secrets.token_hex(16), password)
            vault = cls(folder, keys, header, cls._take(folder))
            # vault.json comes last: a folder without it is not a vault
            vault._save(copy.deepcopy(vault._index), "Vault created")
            vault._use(header, keys)
        except BaseException:   # such as a full disk. Nothing is in it yet, and the same name must work next time
            if vault:
                vault.close()
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return vault

    @staticmethod
    def _unlock(folder, password):
        """Return what vault.json says, and the vault's keys, the newest first."""
        damaged = "vault.json is damaged. Restore it from a backup of this vault."
        try:
            with open_plain(folder / "vault.json") as f:
                header = json.loads(f.read(65536))
            if header["format"] != FORMAT:
                raise VaultError("This vault was made by a newer version of Valcon Vault.")
            how = header["password"]
            ops, memory = how["ops"], how["memory"]
            if how["function"] != "argon2id13" or type(ops) is not int or type(memory) is not int:
                raise ValueError
            if not (1 <= ops <= MOST_OPS and argon.MEMLIMIT_MIN <= memory <= MOST_MEMORY):
                raise ValueError
            salt, locked, *older = (base64.b64decode(t, validate=True) for t in (how["salt"], header["key"], *header.get("older", ())))
            if len(salt) != argon.SALTBYTES or not NAME(header["id"]):
                raise ValueError
        except OSError as e:
            raise VaultError(f"This vault cannot be read: {e.strerror}.") from e
        except (ValueError, KeyError, TypeError, RecursionError) as e:
            raise Damaged(damaged) from e
        try:
            key = SecretBox(password_key(password, salt, ops, memory)).decrypt(locked)
        except (nacl.exceptions.CryptoError, ValueError) as e:
            raise WrongPassword("That password does not open this vault.") from e
        try:
            keys = [key, *(SecretBox(key).decrypt(k) for k in older)]
        except (nacl.exceptions.CryptoError, ValueError) as e:
            raise Damaged(damaged) from e
        if any(len(k) != SecretBox.KEY_SIZE for k in keys):
            raise Damaged(damaged)
        return header, keys

    @classmethod
    def open(cls, folder, password):
        folder = Path(folder)
        header, keys = cls._unlock(folder, password)
        if (folder / "data").is_symlink() or not (folder / "data").is_dir():
            raise Damaged("The data folder of this vault is missing or is a link to another place, so the vault was not opened.")
        try:
            lock = cls._take(folder)
        except OSError as e:
            raise VaultError(f"This vault cannot be opened for writing: {e.strerror}.") from e
        vault = cls(folder, keys, header, lock)
        try:
            vault._load()
        except BaseException:
            lock.close()
            raise
        return vault

    def _load(self):
        lists = []
        for name in ("index", "index.old"):
            try:
                lists.append(self._read_index(name))
            except (OSError, Damaged):
                lists.append(None)
        index, old = lists
        if not index and not old:
            raise Damaged("The list of entries is damaged, and so is its spare copy. Restore this vault from a backup.")
        if not index:
            self._aside = "index"
            self.notice = "The last change was damaged, so the version before it was opened. Check your latest entries."
        elif old and old["revision"] > index["revision"]:
            self._aside = "index.old"
            self.notice = ("The vault's folder has parts of a newer version. If you are still copying or restoring it, "
                           "close the vault and finish that first.")
        self._index = index or old
        self._named, self._kept = self._names(self._index), self._names(old) if old else set()
        for path in (*self.folder.iterdir(), *self.data.iterdir()):
            if LEFTOVER(path.name):
                path.unlink()
        self._delete(self._index["gone"])   # again, because a crash may have come first

    def close(self):
        """Lock the vault. Python cannot promise to wipe the key from memory; see the README."""
        with self._busy:
            self._keys, self._index = None, None
            self._lock.close()

    def change_password(self, old, new):
        """Give the vault a new password and a new key. renew() then encrypts everything again."""
        check_password(new, self.folder.name)
        self._unlock(self.folder, old)
        with self._busy:
            keys = [secrets.token_bytes(SecretBox.KEY_SIZE), *self._keys]
            self._use(self._header_for(keys, self._header["id"], new), keys)
            self._record("Password changed")

    @property
    def unfinished(self):
        """Whether some files may still have a key from before a password change."""
        return len(self._keys) > 1

    def renew(self, stopped=lambda: False):
        """Encrypt again what has an older key, then forget that key. It can end at any moment, and be called again."""
        damaged, full = False, None
        for path in (*self.data.iterdir(), *self.folder.glob("index.kept-*")):
            name = "index" if path.parent == self.folder else path.name
            try:
                with open_plain(path) as f:
                    next(unseal(self._keys[:1], self._bound(name), f))
                continue
            except (OSError, Damaged):
                pass
            try:
                with open_plain(path) as f:
                    write_whole(path, seal(self._keys[0], self._bound(name), until(stopped, unseal(self._keys, self._bound(name), f))))
            except (OSError, Damaged) as e:
                damaged = True   # it stays as it is, and so does its key
                if isinstance(e, OSError) and e.errno in (errno.ENOSPC, errno.EDQUOT):
                    full = e
            with self._busy:
                if name in self._deleted:   # by the user, in the meantime
                    path.unlink(missing_ok=True)
        with self._busy:
            self._save(copy.deepcopy(self._index))   # index.old gets the new key too
            if not damaged:
                for folder in (self.data, self.folder):
                    sync_folder(folder)   # otherwise a power cut could bring back files that need the old key
                self._use(self._header | {"older": []}, self._keys[:1])
        if full:
            raise full

    # The encrypted files

    def _bound(self, name):
        return f"{FORMAT}|{self._header['id']}|{name}".encode()

    def _open_keys(self):
        if self._keys is None:
            raise VaultError("The vault is locked.")
        return self._keys

    def _write_data(self, pieces):
        name = secrets.token_hex(16)
        write_whole(self.data / name, seal(self._open_keys()[0], self._bound(name), pieces))
        try:
            sync_folder(self.data)   # no list names it yet, so here an error can still be told
        except OSError:
            (self.data / name).unlink(missing_ok=True)
            raise
        return name

    def _read_data(self, name):
        keys = self._open_keys()
        try:
            f = open_plain(self.data / name)
        except OSError as e:
            raise Damaged("A file is missing from this vault. Restore it from a backup.") from e
        with f:
            yield from unseal(keys, self._bound(name), f)

    def _read_index(self, name):
        with open_plain(self.folder / name) as f:
            data = b"".join(unseal(self._keys, self._bound("index"), f))
        try:
            index = {"gone": []} | json.loads(data)
            events = [{k: e.get(k, "") for k in EVENT} for e in index["log"]]
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as e:
            raise Damaged("The list of entries cannot be read.") from e
        if not fits(index | {"log": events}, INDEX):
            raise Damaged("The list of entries is not one that Valcon Vault writes.")
        return index

    @staticmethod
    def _names(index):
        return {n for e in index["entries"] for n in (e["text"], *(f["data"] for f in e["files"])) if n}

    @staticmethod
    def _note(index, event, entry=None, file=None):
        index["log"].append({"time": now(), "event": event, **({"entry": entry["title"]} if entry else {}),
                             **({"file": file["name"], "sha256": file["sha256"]} if file else {})})

    def _save(self, index, event="", entry=None, file=None):
        """Write a changed copy of the list, and note what happened in the activity record."""
        if event:
            self._note(index, event, entry, file)
        names = self._names(index)
        gone = self._kept - self._named - names
        index["revision"] += 1
        index["gone"] = sorted(gone)
        path = self.folder / "index"
        if self._aside and os.path.lexists(self.folder / self._aside):
            spare = next(p for n in itertools.count(1) if not os.path.lexists(p := self.folder / f"index.kept-{n}"))
            os.replace(self.folder / self._aside, spare)
        self._aside = ""
        if path.exists():
            # index.old is a copy, so that there is a complete index at every moment
            with open_plain(path) as f:
                write_whole(self.folder / "index.old", [f.read()])
        write_whole(path, seal(self._open_keys()[0], self._bound("index"), [json.dumps(index).encode()]))
        self._index, self._kept, self._named = index, self._named, names
        self._delete(gone)

    def _record(self, event, entry=None, file=None):
        """Note something that has happened already. If the list cannot be saved now, the next change saves it."""
        index = copy.deepcopy(self._index)
        try:
            self._save(index, event, entry, file)
        except OSError:
            if self._index is not index:
                self._note(self._index, event, entry, file)

    def _delete(self, names):
        """Delete data that the lists no longer name. What they never named stays: it can belong to a newer version."""
        if self._aside or any(self.folder.glob("index.kept-*")):
            return
        for name in set(names) - self._named - self._kept:
            self._deleted.add(name)
            (self.data / name).unlink(missing_ok=True)

    def _edit(self, entry_id):
        """A copy of the list to change, and the entry in it."""
        index = copy.deepcopy(self._index)
        for entry in index["entries"]:
            if entry["id"] == entry_id:
                return index, entry
        raise VaultError("This entry is no longer in the vault.")

    # Entries

    def entries(self):
        """Every entry, the last changed first."""
        with self._busy:
            self._open_keys()
            return sorted(copy.deepcopy(self._index["entries"]), key=lambda e: datetime.datetime.fromisoformat(e["changed"]).astimezone(), reverse=True)

    def log(self):
        with self._busy:
            self._open_keys()
            return copy.deepcopy(self._index["log"])

    def add(self, title):
        with self._busy:
            self._open_keys()
            index, time = copy.deepcopy(self._index), now()
            entry = {"id": secrets.token_hex(16), "title": title, "created": time, "changed": time, "text": "", "files": []}
            index["entries"].append(entry)
            self._save(index, "Entry added", entry)
            return copy.deepcopy(entry)

    def text(self, entry_id):
        with self._busy:
            name = self._edit(entry_id)[1]["text"]
            try:
                return b"".join(self._read_data(name)).decode(errors="surrogatepass") if name else ""
            except UnicodeDecodeError as e:
                raise Damaged("This text cannot be read.") from e

    def write(self, entry_id, title, text):
        with self._busy:
            index, entry = self._edit(entry_id)
            name = self._write_data([text.encode(errors="surrogatepass")])
            entry |= {"title": title, "text": name, "changed": now()}
            try:
                self._save(index)
            except BaseException:
                self._discard(name)
                raise

    def remove(self, entry_id):
        with self._busy:
            index, entry = self._edit(entry_id)
            index["entries"].remove(entry)
            for f in entry["files"]:
                self._note(index, "File deleted", entry, f)
            self._save(index, "Entry deleted", entry)

    # Attached files. They are never changed, only added and removed.

    def attach(self, entry_id, path, stopped=lambda: False):
        """Copy a file into the vault. The original stays where it is."""
        path = Path(path)
        try:
            f = open(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC), "rb")
        except OSError as e:
            raise VaultError(f"{path.name} cannot be read: {e.strerror}.") from e
        with f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise VaultError(f"{path.name} is not a file. To keep a folder, make an archive of it first.")
            return self._attach(entry_id, path.name, iter(lambda: f.read(PIECE), b""), stopped)

    def attach_bytes(self, entry_id, name, data):
        return self._attach(entry_id, name, [data], lambda: False)

    def _attach(self, entry_id, name, pieces, stopped):
        digest, size = hashlib.sha256(), 0

        def counted():
            nonlocal size
            for piece in until(stopped, pieces):
                digest.update(piece)
                size += len(piece)
                yield piece

        data = self._write_data(counted())   # without the lock: this can take minutes
        try:
            with self._busy:
                index, entry = self._edit(entry_id)
                added = {"id": secrets.token_hex(16), "name": name, "data": data, "size": size, "sha256": digest.hexdigest(), "added": now()}
                entry["files"].append(added)
                entry["changed"] = added["added"]
                self._save(index, "File added", entry, added)
                return copy.deepcopy(added)
        except BaseException:
            self._discard(data)
            raise

    def _discard(self, name):
        if name not in self._named | self._kept:
            (self.data / name).unlink(missing_ok=True)

    def _file(self, entry, file_id):
        for f in entry["files"]:
            if f["id"] == file_id:
                return f
        raise VaultError("This file is no longer in the vault.")

    def detach(self, entry_id, file_id):
        with self._busy:
            index, entry = self._edit(entry_id)
            f = self._file(entry, file_id)
            entry["files"].remove(f)
            entry["changed"] = now()
            self._save(index, "File deleted", entry, f)

    def read(self, entry_id, file_id, limit):
        """The contents of a small file, to show it."""
        data = b""
        for piece in self._read_data(self._file(self._edit(entry_id)[1], file_id)["data"]):
            data += piece
            if len(data) > limit:
                raise VaultError("This file is too large to show here. Save a copy of it instead.")
        return data

    def export(self, entry_id, file_id, path, stopped=lambda: False):
        """Save a decrypted copy. Its hash is compared with the one taken when the file was added."""
        path = Path(path)
        entry = self._edit(entry_id)[1]
        f, digest = self._file(entry, file_id), hashlib.sha256()

        def checked():
            for piece in until(stopped, self._read_data(f["data"])):
                digest.update(piece)
                yield piece
            if digest.hexdigest() != f["sha256"]:
                raise Damaged("The copy does not match the file that was added, so it was not saved.")

        try:
            write_whole(path, checked())
        except OSError as e:
            raise VaultError(f"The copy could not be saved: {e.strerror}.") from e
        with self._busy:
            self._record("Copy saved outside the vault", entry, f)

    def check(self, stopped=lambda: False):
        """Read everything in the vault. Returns the names of what is damaged."""
        bad = []
        for entry in self.entries():
            for name, data, expected in ((entry["title"], entry["text"], None), *((f["name"], f["data"], f["sha256"]) for f in entry["files"])):
                digest = hashlib.sha256()
                try:
                    for piece in until(stopped, self._read_data(data)) if data else ():
                        digest.update(piece)
                    if expected and digest.hexdigest() != expected:
                        raise Damaged
                except (OSError, Damaged):
                    bad.append(name)
        return bad
