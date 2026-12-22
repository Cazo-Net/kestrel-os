"""The vault on disk. All encryption is libsodium's, through PyNaCl; nothing here invents any.

A vault is a folder:

  vault.json   the format, the settings of the password function, and the vault's random key,
               locked with a key made from the password (Argon2id, then XSalsa20-Poly1305)
  index        the list of entries, their files and the activity record
  index.old    the list before the last change, used if index is damaged. The damaged one is
               then kept as index.damaged, and from then on no data is deleted
  data/        one encrypted file for each text and each attached file

index and everything in data/ are secretstreams (XChaCha20-Poly1305 in pieces). Each is
bound to its vault and its own name, so files cannot be swapped, cut short or changed
without the vault noticing. Someone with the folder can still see how many files it has,
their sizes and their dates.
"""
import base64
import copy
import datetime
import fcntl
import hashlib
import json
import os
import re
import secrets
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
OPS, MEMORY = argon.OPSLIMIT_MODERATE, argon.MEMLIMIT_MODERATE   # 256 MiB, about a second
MOST_OPS, MOST_MEMORY = 20, 2 << 30   # refuse a vault that asks for more, it could freeze the computer
SHORTEST = 12
NAME = re.compile(r"[0-9a-f]{32}\Z")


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


def check_password(password):
    if len(password) < SHORTEST:
        raise VaultError(f"Use at least {SHORTEST} characters. Four or more unrelated words work well.")
    if len(set(password)) < 6:
        raise VaultError("This password repeats too few characters to protect anything.")


def password_key(password, salt, ops, memory):
    text = unicodedata.normalize("NFC", password).encode()
    return argon.kdf(SecretBox.KEY_SIZE, text, salt, opslimit=ops, memlimit=memory)


def sync_folder(folder):
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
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


def unseal(key, name, f):
    """Decrypt a file piece by piece. Raises Damaged unless all of it is there and unchanged."""
    state = sodium.crypto_secretstream_xchacha20poly1305_state()
    try:
        sodium.crypto_secretstream_xchacha20poly1305_init_pull(state, f.read(HEADER), key)
        tag = MORE
        while tag != FINAL:
            piece, tag = sodium.crypto_secretstream_xchacha20poly1305_pull(state, f.read(SEALED), name)
            yield piece
    except (nacl.exceptions.CryptoError, ValueError) as e:
        raise Damaged("A file in this vault is damaged or was changed outside Valcon Vault.") from e
    if f.read(1):
        raise Damaged("A file in this vault has extra data at its end.")


def is_vault(folder):
    return (Path(folder) / "vault.json").is_file()


class Vault:
    """An open vault. Safe to use from several threads."""

    def __init__(self, folder, key, header, lock):
        self.folder, self.data, self._key, self._header, self._lock = folder, folder / "data", key, header, lock
        self._busy = threading.RLock()
        self.recovered = False   # the list was damaged, and this is the one before it
        self._index = {"revision": 0, "entries": [], "log": []}
        self._named, self._kept = set(), set()   # data files that index and index.old name

    # Opening and closing

    @staticmethod
    def _take(folder):
        lock = open(os.open(folder / ".lock", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock.close()
            raise VaultError("This vault is already open in another window.") from None
        return lock

    @staticmethod
    def _header_for(key, vault_id, password):
        salt = secrets.token_bytes(argon.SALTBYTES)
        locked = SecretBox(password_key(password, salt, OPS, MEMORY)).encrypt(key)
        return {"format": FORMAT, "id": vault_id, "key": base64.b64encode(locked).decode(),
                "password": {"function": "argon2id13", "salt": base64.b64encode(salt).decode(), "ops": OPS, "memory": MEMORY}}

    @classmethod
    def create(cls, folder, password):
        check_password(password)
        folder = Path(folder)
        try:
            folder.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            raise VaultError(f"There is already a folder called {folder.name}. Choose another name.") from None
        (folder / "data").mkdir(mode=0o700)
        key = secrets.token_bytes(SecretBox.KEY_SIZE)
        header = cls._header_for(key, secrets.token_hex(16), password)
        vault = cls(folder, key, header, cls._take(folder))
        # vault.json comes last: a folder without it is not a vault
        vault._save(copy.deepcopy(vault._index), "Vault created")
        write_whole(folder / "vault.json", [json.dumps(header, indent=1).encode()])
        return vault

    @classmethod
    def _read_header(cls, folder):
        try:
            with open(folder / "vault.json", "rb") as f:
                header = json.loads(f.read(65536))
            if header["format"] != FORMAT:
                raise VaultError("This vault was made by a newer version of Valcon Vault.")
            how = header["password"]
            ops, memory = how["ops"], how["memory"]
            if how["function"] != "argon2id13" or type(ops) is not int or type(memory) is not int:
                raise ValueError
            if not (1 <= ops <= MOST_OPS and argon.MEMLIMIT_MIN <= memory <= MOST_MEMORY):
                raise ValueError
            salt, locked = (base64.b64decode(t, validate=True) for t in (how["salt"], header["key"]))
            if len(salt) != argon.SALTBYTES or not NAME.match(header["id"]):
                raise ValueError
        except OSError as e:
            raise VaultError(f"This vault cannot be read: {e.strerror}.") from e
        except (ValueError, KeyError, TypeError) as e:
            raise Damaged("vault.json is damaged. Restore it from a backup of this vault.") from e
        return header, salt, locked, ops, memory

    @classmethod
    def _unlock(cls, folder, password):
        header, salt, locked, ops, memory = cls._read_header(folder)
        try:
            return header, SecretBox(password_key(password, salt, ops, memory)).decrypt(locked)
        except (nacl.exceptions.CryptoError, ValueError) as e:
            raise WrongPassword("That password does not open this vault.") from e

    @classmethod
    def open(cls, folder, password):
        folder = Path(folder)
        header, key = cls._unlock(folder, password)
        try:
            lock = cls._take(folder)
        except OSError as e:
            raise VaultError(f"This vault cannot be opened for writing: {e.strerror}.") from e
        vault = cls(folder, key, header, lock)
        try:
            vault._load()
        except BaseException:
            lock.close()
            raise
        return vault

    def _load(self):
        old = None
        try:
            old = self._read_index("index.old")
        except (OSError, Damaged):
            pass
        try:
            self._index = self._read_index("index")
        except (OSError, Damaged) as e:
            if old is None:
                raise Damaged("The list of entries is damaged, and so is its spare copy. Restore this vault from a backup.") from e
            self._index, self.recovered = old, True
        self._named = self._names(self._index)
        self._kept = self._names(old) if old else set()
        for path in self.folder.glob(".*.new"):  # left behind by a crash
            path.unlink()
        for path in self.data.iterdir():
            if path.name.endswith(".new") or path.name not in self._named | self._kept and not self._rescue():
                path.unlink()

    def close(self):
        """Lock the vault. Python cannot promise to wipe the key from memory; see the README."""
        with self._busy:
            self._key, self._index = None, None
            self._lock.close()

    def change_password(self, old, new):
        check_password(new)
        self._unlock(self.folder, old)
        with self._busy:
            header = self._header_for(self._key, self._header["id"], new)
            write_whole(self.folder / "vault.json", [json.dumps(header, indent=1).encode()])
            self._header = header
            self._save(copy.deepcopy(self._index), "Password changed")

    # The encrypted files

    def _bound(self, name):
        return f"{FORMAT}|{self._header['id']}|{name}".encode()

    def _open_key(self):
        if self._key is None:
            raise VaultError("The vault is locked.")
        return self._key

    def _write_data(self, pieces):
        name = secrets.token_hex(16)
        write_whole(self.data / name, seal(self._open_key(), self._bound(name), pieces))
        return name

    def _read_data(self, name):
        key = self._open_key()
        try:
            f = open(self.data / name, "rb")
        except OSError as e:
            raise Damaged("A file is missing from this vault. Restore it from a backup.") from e
        with f:
            yield from unseal(key, self._bound(name), f)

    def _read_index(self, name):
        with open(self.folder / name, "rb") as f:
            return json.loads(b"".join(unseal(self._key, self._bound("index"), f)))

    @staticmethod
    def _names(index):
        return {n for e in index["entries"] for n in (e["text"], *(f["data"] for f in e["files"])) if n}

    def _save(self, index, event="", entry=None, **more):
        """Write a changed copy of the list, and note what happened in the activity record."""
        if event:
            index["log"].append({"time": now(), "event": event, **({"entry": entry["title"]} if entry else {}), **more})
        index["revision"] += 1
        path = self.folder / "index"
        if path.exists():
            # index.old is a copy, so that there is a complete index at every moment
            write_whole(self.folder / ("index.damaged" if self.recovered else "index.old"), [path.read_bytes()])
        write_whole(path, seal(self._open_key(), self._bound("index"), [json.dumps(index).encode()]))
        names, unused = self._names(index), self._kept - self._named
        self._index, self._kept, self._named = index, self._named, names
        if not self._rescue():
            for name in unused - names:
                (self.data / name).unlink(missing_ok=True)
        self.recovered = False

    def _rescue(self):
        """Whether a damaged list was kept. Then no data is deleted, because it may name some that the current one does not."""
        return self.recovered or (self.folder / "index.damaged").exists()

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
            self._open_key()
            return sorted(copy.deepcopy(self._index["entries"]), key=lambda e: e["changed"], reverse=True)

    def log(self):
        with self._busy:
            self._open_key()
            return copy.deepcopy(self._index["log"])

    def add(self, title):
        with self._busy:
            self._open_key()
            index, time = copy.deepcopy(self._index), now()
            entry = {"id": secrets.token_hex(16), "title": title, "created": time, "changed": time, "text": "", "files": []}
            index["entries"].append(entry)
            self._save(index, "Entry added", entry)
            return copy.deepcopy(entry)

    def text(self, entry_id):
        with self._busy:
            name = self._edit(entry_id)[1]["text"]
            return b"".join(self._read_data(name)).decode(errors="surrogatepass") if name else ""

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
            self._save(index, "Entry deleted", entry, files=[[f["name"], f["sha256"]] for f in entry["files"]])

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
            for piece in pieces:
                if stopped():
                    raise Stopped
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
                self._save(index, "File added", entry, file=name, sha256=added["sha256"])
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
            self._save(index, "File deleted", entry, file=f["name"], sha256=f["sha256"])

    def read(self, entry_id, file_id, limit):
        """The contents of a small file, to show it."""
        f = self._file(self._edit(entry_id)[1], file_id)
        if f["size"] > limit:
            raise VaultError("This file is too large to show here. Save a copy of it instead.")
        return b"".join(self._read_data(f["data"]))

    def export(self, entry_id, file_id, path, stopped=lambda: False):
        """Save a decrypted copy. Its hash is compared with the one taken when the file was added."""
        path = Path(path)
        entry = self._edit(entry_id)[1]
        f, digest = self._file(entry, file_id), hashlib.sha256()

        def checked():
            for piece in self._read_data(f["data"]):
                if stopped():
                    raise Stopped
                digest.update(piece)
                yield piece
            if digest.hexdigest() != f["sha256"]:
                raise Damaged("The copy does not match the file that was added, so it was not saved.")

        try:
            write_whole(path, checked())
        except OSError as e:
            raise VaultError(f"The copy could not be saved: {e.strerror}.") from e
        with self._busy:
            self._save(copy.deepcopy(self._index), "Copy saved outside the vault", entry, file=f["name"], sha256=f["sha256"])

    def check(self):
        """Read everything in the vault. Returns the names of what is damaged."""
        bad = []
        for entry in self.entries():
            for name, data, expected in ((entry["title"], entry["text"], None), *((f["name"], f["data"], f["sha256"]) for f in entry["files"])):
                digest = hashlib.sha256()
                try:
                    for piece in self._read_data(data) if data else ():
                        digest.update(piece)
                    if expected and digest.hexdigest() != expected:
                        raise Damaged
                except Damaged:
                    bad.append(name)
        return bad
