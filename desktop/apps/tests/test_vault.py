#!/usr/bin/env python3
"""Tests of the vault's storage: python3 test_vault.py. Needs python3-nacl."""
import base64
import contextlib
import copy
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))
from valcon_vault import store
from valcon_vault.store import Damaged, Vault, VaultError, WrongPassword

GOOD, OTHER = "correct horse battery staple", "kopi susu panas pagi"
store.OPS, store.MEMORY = 1, 8 << 20   # quick; test_strength checks the real settings


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.top = pathlib.Path(self.tmp.name)
        self.folder = self.top / "Northwind"
        self.v = Vault.create(self.folder, GOOD)
        self.addCleanup(lambda: self.v.close())

    def again(self, password=GOOD):
        self.v.close()
        self.v = Vault.open(self.folder, password)
        return self.v

    def file(self, name, data):
        (self.top / name).write_bytes(data)
        return self.top / name


class Keeping(Base):
    def test_text_and_files_come_back(self):
        e = self.v.add("Login page")
        self.v.write(e["id"], "Login page ✓", "Größe\n" * 1000)
        for size in (0, 1, store.PIECE - 1, store.PIECE, store.PIECE + 1, 3 * store.PIECE + 7):
            data = os.urandom(size)
            f = self.v.attach(e["id"], self.file("evidence.bin", data))
            self.assertEqual(f["sha256"], hashlib.sha256(data).hexdigest())
            self.again()
            self.v.export(e["id"], f["id"], self.top / "copy.bin")
            self.assertEqual((self.top / "copy.bin").read_bytes(), data)
        self.assertEqual(self.v.text(e["id"]), "Größe\n" * 1000)
        self.assertEqual(self.v.entries()[0]["title"], "Login page ✓")
        self.assertEqual(self.v.check(), [])
        self.assertTrue((self.top / "evidence.bin").exists(), "the original stays")

    def test_nothing_readable_on_disk(self):
        e = self.v.add("SECRETTITLE")
        self.v.write(e["id"], "SECRETTITLE", "SECRETTEXT")
        self.v.attach_bytes(e["id"], "SECRETNAME.txt", b"SECRETDATA")
        for path in self.folder.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"SECRET", path.read_bytes(), path)
                self.assertEqual(path.stat().st_mode & 0o077, 0, path)
        self.assertEqual(self.folder.stat().st_mode & 0o077, 0)

    def test_log(self):
        e = self.v.add("A")
        f = self.v.attach_bytes(e["id"], "a.txt", b"x")
        self.v.export(e["id"], f["id"], self.top / "out")
        self.v.detach(e["id"], f["id"])
        self.v.remove(e["id"])
        self.assertEqual([r["event"] for r in self.again().log()],
                         ["Vault created", "Entry added", "File added", "Copy saved outside the vault", "File deleted", "Entry deleted"])

    def test_deleted_data_leaves_the_disk(self):
        e = self.v.add("A")
        f = self.v.attach_bytes(e["id"], "a.txt", b"x")
        self.v.detach(e["id"], f["id"])
        self.v.write(e["id"], "A", "1")
        self.assertFalse((self.v.data / f["data"]).exists())
        for i in range(5):
            self.v.write(e["id"], "A", str(i))
        self.assertLessEqual(len(list(self.v.data.iterdir())), 2)

    def test_special_files_are_refused(self):
        e = self.v.add("A")
        os.mkfifo(self.top / "pipe")
        for path in (self.top / "pipe", self.top, self.top / "absent", "/dev/zero"):
            with self.assertRaises(VaultError):
                self.v.attach(e["id"], path)
        self.assertEqual(list(self.v.data.iterdir()), [])


class Passwords(Base):
    def test_wrong_and_weak(self):
        self.v.close()
        with self.assertRaises(WrongPassword):
            Vault.open(self.folder, GOOD + " ")
        for weak in ("", "short", "aaaaaaaaaaaaaaaaaaa", "password1234", "123456789012", "Welcome2026!", "Contoso Bank 2026", "x" * 5000):
            with self.assertRaises(VaultError, msg=weak):
                Vault.create(self.top / "Contoso Bank", weak)
        self.assertFalse((self.top / "Contoso Bank").exists())
        for good in (GOOD, "kopi susu panas pagi", "gjqzkvxwpyhd", "\u5317\u4eac\u7684\u51ac\u5929\u5f88\u51b7\u4f46\u662f\u5f88\u7f8e\u4e3d"):
            store.check_password(good, "Contoso Bank")
        self.v = Vault.open(self.folder, GOOD)

    def test_change(self):
        e = self.v.add("A")
        self.v.write(e["id"], "A", "text")
        with self.assertRaises(WrongPassword):
            self.v.change_password("not the password", OTHER)
        self.v.change_password(GOOD, OTHER)
        self.v.renew()
        self.v.close()
        with self.assertRaises(WrongPassword):
            Vault.open(self.folder, GOOD)
        self.v = Vault.open(self.folder, OTHER)
        self.assertEqual(self.v.text(e["id"]), "text")
        self.assertFalse(self.v.unfinished)

    def test_the_old_password_opens_nothing_after_a_change(self):
        """Not even together with the old vault.json, which has the old key."""
        e = self.v.add("A")
        self.v.write(e["id"], "A", "text")
        self.v.attach_bytes(e["id"], "big", os.urandom(2 * store.PIECE + 5))
        old = (self.folder / "vault.json").read_bytes()
        self.v.change_password(GOOD, OTHER)
        self.v.renew()
        self.assertEqual(self.v.check(), [])
        self.v.close()
        new = (self.folder / "vault.json").read_bytes()
        (self.folder / "vault.json").write_bytes(old)
        header, keys = Vault._unlock(self.folder, GOOD)
        for path in (self.folder / "index", self.folder / "index.old", *(self.folder / "data").iterdir()):
            name = f"{store.FORMAT}|{header['id']}|{'index' if path.parent == self.folder else path.name}".encode()
            with open(path, "rb") as f, self.assertRaises(Damaged, msg=path):
                next(store.unseal(keys, name, f))
        (self.folder / "vault.json").write_bytes(new)
        self.v = Vault.open(self.folder, OTHER)

    def test_a_stopped_change_goes_on_later(self):
        e = self.v.add("A")
        for i in range(4):
            self.v.attach_bytes(e["id"], str(i), os.urandom(1000))
        self.v.change_password(GOOD, OTHER)
        left = iter((False, False, True))
        with self.assertRaises(store.Stopped):
            self.v.renew(lambda: next(left))
        self.assertEqual(self.v.check(), [])
        self.again(OTHER)
        self.assertTrue(self.v.unfinished)
        self.v.detach(e["id"], self.v.entries()[0]["files"][0]["id"])
        self.v.change_password(OTHER, GOOD)
        self.v.renew()
        self.again()
        self.assertFalse(self.v.unfinished)
        self.assertEqual((self.v.check(), len(self.v.entries()[0]["files"])), ([], 3))

    def test_deleting_during_a_change(self):
        e = self.v.add("A")
        f = self.v.attach_bytes(e["id"], "a", b"x")
        self.v.change_password(GOOD, OTHER)

        def late():   # the user deletes the file while it is being encrypted again
            if self.v.entries()[0]["files"]:
                self.v.detach(e["id"], f["id"])
                self.v.write(e["id"], "A", "text")
            return False
        self.v.renew(late)
        self.assertFalse((self.v.data / f["data"]).exists())

    def test_accents_typed_either_way(self):
        self.v.change_password(GOOD, "caf\u00e9 au lait bien chaud")
        self.v.renew()
        self.again("cafe\u0301 au lait bien chaud")

    def test_strength(self):
        source = pathlib.Path(store.__file__).read_text()
        self.assertIn("OPS, MEMORY = argon.OPSLIMIT_MODERATE, argon.MEMLIMIT_MODERATE", source)
        self.assertGreaterEqual(store.argon.MEMLIMIT_MODERATE, 256 << 20)

    def test_same_password_gives_different_files(self):
        other = Vault.create(self.top / "Other", GOOD)
        self.addCleanup(other.close)
        a, b = (json.loads((f / "vault.json").read_text()) for f in (self.folder, self.top / "Other"))
        for part in ("id", "key"):
            self.assertNotEqual(a[part], b[part])
        self.assertNotEqual(a["password"]["salt"], b["password"]["salt"])


class Tampering(Base):
    def setUp(self):
        super().setUp()
        self.e = self.v.add("A")
        self.v.write(self.e["id"], "A", "one")
        self.f = self.v.attach_bytes(self.e["id"], "big", os.urandom(2 * store.PIECE + 5))
        self.g = self.v.attach_bytes(self.e["id"], "big2", os.urandom(2 * store.PIECE + 5))

    def export(self, f):
        self.v.export(self.e["id"], f["id"], self.top / "out")

    def test_any_change_is_noticed(self):
        path = self.v.data / self.f["data"]
        good = path.read_bytes()
        first = store.HEADER + store.SEALED
        swapped = good[:store.HEADER] + good[first:first + store.SEALED] + good[store.HEADER:first] + good[first + store.SEALED:]
        flips = [good[:i] + bytes([good[i] ^ 1]) + good[i + 1:] for i in (0, store.HEADER, first + 9, len(good) - 1)]
        for bad in (*flips, swapped, good[:-1], good[:first], good[:first + store.SEALED], good + b"x", b"", good[:10]):
            path.write_bytes(bad)
            with self.assertRaises(Damaged):
                self.export(self.f)
            self.assertFalse((self.top / "out").exists(), "no half copy is left")
        self.assertEqual(self.v.check(), ["big"])
        path.write_bytes(good)
        self.export(self.f)

    def test_files_cannot_be_swapped(self):
        a, b = self.v.data / self.f["data"], self.v.data / self.g["data"]
        a.write_bytes(b.read_bytes())
        with self.assertRaises(Damaged):
            self.export(self.f)

    def test_damaged_list_falls_back_and_keeps_data(self):
        self.v.close()
        (self.folder / "index").write_bytes(b"junk")
        self.v = Vault.open(self.folder, GOOD)
        self.assertIn("damaged", self.v.notice)
        self.assertEqual(len(self.v.entries()[0]["files"]), 1, "the list before the last change")
        first = self.v.entries()[0]["text"]
        self.v.write(self.e["id"], "A", "two")
        self.assertEqual((self.folder / "index.kept-1").read_bytes(), b"junk")
        for _ in range(3):
            self.again().write(self.e["id"], "A", "three")
        for name in (self.g["data"], first):
            self.assertTrue((self.v.data / name).exists(), "data that the damaged list may name is kept")
        self.assertEqual(self.v.notice, "")

    def test_a_missing_list(self):
        self.v.close()
        (self.folder / "index").unlink()
        self.v = Vault.open(self.folder, GOOD)
        self.v.write(self.e["id"], "A", "two")
        self.assertEqual(self.again().text(self.e["id"]), "two")

    def test_both_lists_damaged(self):
        self.v.close()
        for name in ("index", "index.old"):
            (self.folder / name).write_bytes(b"junk")
        before = sorted(p.name for p in self.v.data.iterdir())
        with self.assertRaises(Damaged):
            Vault.open(self.folder, GOOD)
        self.assertEqual(sorted(p.name for p in self.v.data.iterdir()), before)
        self.v = Vault.create(self.top / "x", GOOD)

    def test_header_from_an_attacker(self):
        self.v.close()
        path = self.folder / "vault.json"
        good = json.loads(path.read_text())
        for change in ({"memory": 1 << 40}, {"memory": 5}, {"ops": 10 ** 9}, {"ops": True}, {"ops": "3"}, {"function": "md5"},
                       {"salt": "!!"}, {"salt": base64.b64encode(b"x").decode()}):
            path.write_text(json.dumps(good | {"password": good["password"] | change}))
            with self.assertRaises(VaultError):
                Vault.open(self.folder, GOOD)
        for text in ("", "[]", "{}", json.dumps(good | {"id": "../../x"}), json.dumps(good | {"key": "AAAA"})):
            path.write_text(text)
            with self.assertRaises(VaultError):
                Vault.open(self.folder, GOOD)
        path.write_text(json.dumps(good))
        self.v = Vault.open(self.folder, GOOD)


class Strangers(Base):
    """Vaults that someone else made. They know the key, so they can write any list."""

    def victim(self):
        """Another vault of the user, and its files."""
        other = Vault.create(self.top / "Other", GOOD)
        e = other.add("A")
        other.write(e["id"], "A", "text")
        other.close()
        return sorted(p for p in (self.top / "Other").rglob("*") if p.is_file())

    def write(self, data, *names):
        """Write a list as the attacker would, with the vault's key but without Valcon Vault."""
        for name in names or ("index", "index.old"):
            store.write_whole(self.folder / name, store.seal(self.keys[0], self.v._bound("index"), [data]))

    def hostile(self):
        """A list that names an entry with a text and a file, to be changed."""
        e = self.v.add("A")
        self.v.write(e["id"], "A", "text")
        self.v.attach_bytes(e["id"], "a.txt", b"x")
        self.keys = self.v._keys
        self.v.close()
        with open(self.folder / "index", "rb") as f:
            return json.loads(b"".join(store.unseal(self.keys, self.v._bound("index"), f)))

    def refused(self, data):
        self.write(data)
        with self.assertRaises(VaultError, msg=data[:300]):
            Vault.open(self.folder, GOOD)

    def test_names_that_lead_elsewhere(self):
        mine = [*self.victim(), self.file("mine", b"mine")]
        good = self.hostile()
        for bad in ("../../Other/vault.json", str(self.top / "mine"), "../../mine", "../vault.json", ".", "x" * 32, "a" * 32 + "\n"):
            for place in ("text", "data", "gone"):
                index = copy.deepcopy(good)
                if place == "text":
                    index["entries"][0]["text"] = bad
                elif place == "data":
                    index["entries"][0]["files"][0]["data"] = bad
                else:
                    index["gone"] = [bad]
                self.refused(json.dumps(index).encode())
        self.assertTrue(all(p.exists() for p in mine))

    def test_only_the_spare_list_is_hostile(self):
        """It is the spare list that decides what the next change deletes."""
        mine = self.file("mine", b"mine")
        index = self.hostile()
        entry = index["entries"][0]["id"]
        index["entries"][0]["text"] = "../../mine"
        self.write(json.dumps(index).encode(), "index.old")
        self.v = Vault.open(self.folder, GOOD)
        for i in range(3):
            self.v.write(entry, "A", str(i))
        self.assertEqual(mine.read_bytes(), b"mine")

    def test_links(self):
        mine = self.victim()
        self.v.close()
        (self.folder / "data").rmdir()
        (self.folder / "data").symlink_to(self.top / "Other/data")
        with self.assertRaises(VaultError):
            Vault.open(self.folder, GOOD)
        (self.folder / "data").unlink()
        with self.assertRaises(VaultError):
            Vault.open(self.folder, GOOD)
        self.assertTrue(all(p.exists() for p in mine))

    def test_a_link_does_not_bring_private_files_in(self):
        secret = self.file("id_ed25519", b"PRIVATE KEY")
        e = self.v.add("A")
        f = self.v.attach_bytes(e["id"], "a.txt", b"x")
        self.v.close()
        for path in (self.folder / "index", self.folder / "data" / f["data"]):
            path.unlink()
            path.symlink_to(secret)
        self.v = Vault.open(self.folder, GOOD)
        self.assertTrue(self.v.notice)
        self.v.write(e["id"], "A", "text")
        self.v.change_password(GOOD, OTHER)
        self.v.renew()
        self.v.close()
        for path in self.folder.rglob("*"):
            self.assertFalse(path.is_file() and not path.is_symlink() and b"PRIVATE" in path.read_bytes(), path)
        self.assertEqual(secret.read_bytes(), b"PRIVATE KEY")

    def test_pipes_do_not_stop_the_app(self):
        """Opening a pipe to read waits until someone writes to it, which could be never."""
        name = self.hostile()["entries"][0]["text"]
        for path in (f"data/{name}", "index", ".lock", "index.old", "vault.json"):
            (self.folder / path).unlink()
            os.mkfifo(self.folder / path)
            try:
                v = Vault.open(self.folder, GOOD)
            except VaultError:
                self.assertNotEqual(path[:5], "data/")
            else:
                self.assertEqual(v.check(), ["A"])
                v.close()

    def test_lists_of_any_shape(self):
        """Whatever the list says, the answer is a clean refusal, because the window is not ready for anything else."""
        good = self.hostile()
        entry, file, event = ("entries", 0), ("entries", 0, "files", 0), ("log", 0)
        for *path, last, value in (
                ("entries", {}), ("entries", [5]), ("log", [[]]), ("log", 5), ("gone", ""), ("revision", "1"), ("more", 1), (*entry, "title", None),
                (*entry, "id", 5), (*entry, "changed", "yesterday"), (*entry, "created", "0001-01-01T00:00:00+14:00"), (*entry, "more", ""),
                (*entry, "files", "abc"), (*file, "size", -1), (*file, "size", 10 ** 30), (*file, "size", True), (*file, "sha256", "0" * 63),
                (*file, "name", ["x"]), (*event, "event", {}), (*event, "time", "")):
            index = place = copy.deepcopy(good)
            for step in path:
                place = place[step]
            place[last] = value
            self.refused(json.dumps(index).encode())
        for data in (b"", b"[]", b"5", b"{}", b"[" * 100_000, b"\xff", b"9" * 5000):
            self.refused(data)
        self.write(json.dumps(good).encode())
        self.v = Vault.open(self.folder, GOOD)

    def test_a_file_larger_than_it_says(self):
        e = self.v.add("A")
        f = self.v.attach_bytes(e["id"], "a.png", bytes(3 * store.PIECE))
        index = copy.deepcopy(self.v._index)
        index["entries"][0]["files"][0]["size"] = 5
        self.v._save(index)
        with self.assertRaises(VaultError):
            self.v.read(e["id"], f["id"], store.PIECE)

    def test_the_maker_of_a_vault_loses_access_after_a_new_password(self):
        theirs = (self.folder / "vault.json").read_bytes()
        self.v.change_password(GOOD, OTHER)
        self.v.renew()
        e = self.v.add("SECRET")
        self.v.write(e["id"], "SECRET", "text")
        self.v.close()
        (self.folder / "vault.json").write_bytes(theirs)
        with self.assertRaises(Damaged):
            Vault.open(self.folder, GOOD)


class Places(Base):
    """Where the vaults of one client may be."""

    def test_real_folders_of_this_user(self):
        client = self.top / "client"
        client.mkdir()
        store.check_place(client / "vaults")      # not there yet
        (client / "vaults").mkdir()
        store.check_place(client / "vaults")

    def test_everything_else(self):
        client = self.top / "client"
        client.mkdir()
        (client / "link").symlink_to(self.top)
        (client / "dangling").symlink_to(self.top / "nothing")
        (client / "file").touch()
        (self.top / "way").symlink_to(client)
        for folder, why in ((client / "link", "is a link"), (client / "dangling", "is a link"), (client / "file", "a file"),
                            (self.top / "way/vaults", "is a link"), (client / "no/vaults", "does not exist"), (client / "file/vaults", "a file"),
                            (pathlib.Path("vaults"), "full path"), (pathlib.Path("/usr/vaults"), "another user" if os.getuid() else "")):
            with self.subTest(str(folder)), self.assertRaisesRegex(VaultError, why) if why else contextlib.nullcontext():
                store.check_place(folder)


class Copies(Base):
    """Folders that were copied or restored only in part."""

    def setUp(self):
        super().setUp()
        self.e = self.v.add("A")
        self.v.write(self.e["id"], "A", "one")
        self.before = {n: (self.folder / n).read_bytes() for n in ("index", "index.old")}
        self.late = [self.v.attach_bytes(self.e["id"], str(i), os.urandom(500)) for i in range(4)]
        self.v.write(self.e["id"], "A", "two")

    def restore(self, *names):
        self.v.close()
        after = {n: (self.folder / n).read_bytes() for n in names}
        for n in names:
            (self.folder / n).write_bytes(self.before[n])
        self.v = Vault.open(self.folder, GOOD)
        return after

    def test_data_newer_than_the_lists_stays(self):
        after = self.restore("index", "index.old")
        for i in range(4):
            self.v.write(self.e["id"], "A", str(i))
        self.again().close()
        for name, data in after.items():
            (self.folder / name).write_bytes(data)
        self.v = Vault.open(self.folder, GOOD)
        self.assertEqual((self.v.check(), len(self.v.entries()[0]["files"])), ([], 4))

    def test_a_spare_list_that_is_newer_is_kept(self):
        newest = (self.folder / "index.old").read_bytes()
        self.restore("index")
        self.assertIn("newer", self.v.notice)
        for i in range(4):
            self.v.write(self.e["id"], "A", str(i))
        self.assertEqual((self.folder / "index.kept-1").read_bytes(), newest)
        self.assertTrue(all((self.v.data / f["data"]).exists() for f in self.late))
        self.assertEqual(self.again().notice, "")
        self.v.change_password(GOOD, OTHER)
        self.v.renew()
        self.assertEqual(len(self.v._read_index("index.kept-1")["entries"][0]["files"]), 4)

    def test_leftovers_of_a_crash_go_at_the_next_start(self):
        name = self.late[0]["data"]
        keep = (self.v.data / name).read_bytes()
        self.v.detach(self.e["id"], self.late[0]["id"])
        self.v.write(self.e["id"], "A", "three")
        self.assertFalse((self.v.data / name).exists())
        (self.v.data / name).write_bytes(keep)   # as if the program had ended before it could delete it
        near = self.folder / "data/.0123456789abcdef.new"
        near.write_bytes(b"half")
        self.again()
        self.assertFalse((self.v.data / name).exists() or near.exists())


class Accidents(Base):
    def test_only_one_window(self):
        with self.assertRaises(VaultError):
            Vault.open(self.folder, GOOD)

    def test_a_vault_that_could_not_be_made_leaves_its_name_free(self):
        folder, real = self.top / "Second", store.write_whole
        for failing in ("index", "vault.json"):
            def full(path, pieces):
                if path.name == failing:
                    raise OSError(28, "No space left on device")
                real(path, pieces)
            with mock.patch.object(store, "write_whole", full), self.assertRaises(OSError):
                Vault.create(folder, GOOD)
            self.assertFalse(folder.exists())
        Vault.create(folder, GOOD).close()
        with self.assertRaises(store.VaultError):   # one that is there is never touched
            Vault.create(folder, GOOD)
        self.assertTrue(store.is_vault(folder))

    def test_full_disk_changes_nothing(self):
        e = self.v.add("A")
        self.v.write(e["id"], "A", "one")
        real, before = store.write_whole, sorted(self.v.data.iterdir())
        for failing in ("data", "index.old", "index"):
            def full(path, pieces):
                if path.name == failing or path.parent.name == failing:
                    raise OSError(28, "No space left on device")
                real(path, pieces)
            with mock.patch.object(store, "write_whole", full), self.assertRaises(OSError):
                self.v.write(e["id"], "A", "two")
            self.assertEqual(self.v.text(e["id"]), "one")
            self.assertEqual(sorted(self.v.data.iterdir()), before)
        self.assertEqual(self.again().text(e["id"]), "one")

    def run_until(self, step, work, *args):
        """Do something to the vault in another program, which ends at the given write to the disk. Returns whether it came that far."""
        self.v.close()
        code = ("import os, sys; sys.path.insert(0, sys.argv[1]); from valcon_vault import store as s\n"
                "s.OPS, s.MEMORY = 1, 8 << 20\n"
                "left, a = int(sys.argv[2]), sys.argv[4:]\n"
                "v = s.Vault.open(sys.argv[3], a[0])\n"
                "def trap(f):\n"
                "    def g(*a, **k):\n"
                "        global left\n"
                "        left -= 1\n"
                "        if left < 0: os._exit(9)\n"
                "        return f(*a, **k)\n"
                "    return g\n"
                "for n in ('replace', 'fsync', 'unlink'): setattr(os, n, trap(getattr(os, n)))\n" + work + "; v.close()")
        rc = subprocess.run([sys.executable, "-c", code, sys.path[0], str(step), str(self.folder), *args]).returncode
        self.assertIn(rc, (0, 9))
        return rc == 9

    def test_killed_at_any_moment(self):
        """End the program at each write in turn. The vault must open, with the old text or the new."""
        e = self.v.add("A")
        self.v.write(e["id"], "A", "0")
        died = 0
        for step in range(12):
            before = int(self.again().text(e["id"]))
            died += self.run_until(step, "v.write(a[1], 'A', str(int(v.text(a[1])) + 1))", GOOD, e["id"])
            self.v = Vault.open(self.folder, GOOD)
            self.assertEqual(self.v.notice, "")
            self.assertIn(int(self.v.text(e["id"])), (before, before + 1))
            self.assertEqual(self.v.check(), [])
        self.assertGreater(died, 5)

    def test_killed_while_the_password_changes(self):
        e = self.v.add("A")
        self.v.write(e["id"], "A", "text")
        self.v.attach_bytes(e["id"], "a", b"x")
        now, other, step = GOOD, OTHER, 0
        while self.run_until(step, "v.change_password(a[0], a[1]); v.renew()", now, other):
            step += 1
            try:
                self.v = Vault.open(self.folder, other)
                now, other = other, now
            except WrongPassword:
                self.v = Vault.open(self.folder, now)
            self.assertEqual((self.v.notice, self.v.check(), self.v.text(e["id"])), ("", [], "text"))
            self.v.renew()
            self.assertFalse(self.v.unfinished)
        self.assertGreater(step, 20)
        self.v = Vault.open(self.folder, other)
        self.assertFalse(self.v.unfinished)

    def test_saving_a_copy_touches_nothing_else(self):
        e = self.v.add("A")
        f = self.v.attach_bytes(e["id"], "a", b"new")
        near = [self.file(n, b"mine") for n in ("copy.new", ".copy.new", "copy.part")]
        self.v.export(e["id"], f["id"], self.top / "copy")
        self.assertEqual([p.read_bytes() for p in near], [b"mine"] * 3)
        self.assertEqual((self.top / "copy").stat().st_mode & 0o777, 0o600)

    def test_stopped_copies_leave_nothing(self):
        e = self.v.add("A")
        big = self.file("big", bytes(3 * store.PIECE))
        with self.assertRaises(store.Stopped):
            self.v.attach(e["id"], big, lambda: True)
        self.assertEqual(list(self.v.data.iterdir()), [])
        f = self.v.attach(e["id"], big)
        with self.assertRaises(store.Stopped):
            self.v.export(e["id"], f["id"], self.top / "out", lambda: True)
        self.assertEqual([p.name for p in self.top.iterdir() if "out" in p.name], [])

    def full(self, *names):
        """A disk on which these files no longer fit."""
        real = store.write_whole

        def write(path, pieces):
            if path.name in names:
                raise OSError(28, "No space left on device")
            real(path, pieces)
        return mock.patch.object(store, "write_whole", write)

    def test_a_password_that_changed_is_not_called_unchanged(self):
        """The new password counts from vault.json on. An error after that would send the user back to the old one."""
        e = self.v.add("A")
        self.v.write(e["id"], "A", "text")
        with self.full("index", "index.old"):
            self.v.change_password(GOOD, OTHER)
            with self.assertRaises(OSError):
                self.v.renew()
        self.v.renew()
        self.assertIn("Password changed", [r["event"] for r in self.again(OTHER).log()])
        self.assertEqual((self.v.text(e["id"]), self.v.unfinished), ("text", False))

    def test_a_file_that_keeps_its_old_key_is_told(self):
        e = self.v.add("A")
        big, small = (self.v.attach_bytes(e["id"], n, n.encode()) for n in ("big", "small"))
        self.v.change_password(GOOD, OTHER)
        with self.full(big["data"]), self.assertRaises(OSError):
            self.v.renew()
        with open(self.v.data / small["data"], "rb") as f:
            next(store.unseal(self.v._keys[:1], self.v._bound(small["data"]), f))   # the others have the new one
        self.assertTrue(self.v.unfinished)
        self.v.renew()
        self.assertEqual((self.v.unfinished, self.v.check()), (False, []))

    def test_a_copy_that_was_saved_is_not_called_lost(self):
        e = self.v.add("A")
        f = self.v.attach_bytes(e["id"], "a", b"x")
        with self.full("index", "index.old"):   # the vault's disk is full, the one for the copy is not
            self.v.export(e["id"], f["id"], self.top / "copy")
        self.assertEqual((self.top / "copy").read_bytes(), b"x")
        self.v.write(e["id"], "A", "text")
        self.assertEqual([r["event"] for r in self.again().log()].count("Copy saved outside the vault"), 1)

    def test_a_disk_that_fails_after_the_list_was_written(self):
        """The list on the disk is then the new one, so the text that it names has to stay."""
        e = self.v.add("A")

        def sync(folder):
            synced.append(folder)
            if synced.count(self.folder) == 2:   # after index.old comes index
                raise OSError(5, "Input/output error")
        synced = []
        with mock.patch.object(store, "sync_folder", sync):
            with contextlib.suppress(OSError):
                self.v.write(e["id"], "A", "text")
        self.assertEqual(self.again().check(), [])

    def test_a_disk_that_does_not_keep_new_names(self):
        """After a power cut the old files can be back. So no text is called saved, and the old key stays."""
        e = self.v.add("A")
        self.v.write(e["id"], "A", "one")
        self.v.change_password(GOOD, OTHER)
        real = store.sync_folder

        def sync(folder):
            if folder == self.v.data:
                raise OSError(5, "Input/output error")
            real(folder)
        with mock.patch.object(store, "sync_folder", sync):
            with self.assertRaises(OSError):
                self.v.write(e["id"], "A", "two")
            with self.assertRaises(OSError):
                self.v.renew()
        self.assertEqual((self.v.text(e["id"]), self.v.unfinished), ("one", True))
        self.assertEqual(len(list(self.v.data.iterdir())), 1)
        self.v.renew()
        self.assertFalse(self.v.unfinished)

    def test_the_check_goes_on_after_a_bad_place_on_the_disk(self):
        e = self.v.add("A")
        bad, _good = (self.v.attach_bytes(e["id"], n, b"x") for n in ("bad", "good"))
        real = store.open_plain

        def read(path):
            f = real(path)
            if path.name != bad["data"]:
                return f
            f.close()
            return mock.MagicMock(read=mock.Mock(side_effect=OSError(5, "Input/output error")))
        with mock.patch.object(store, "open_plain", read):
            self.assertEqual(self.v.check(), ["bad"])
        with self.assertRaises(store.Stopped):
            self.v.check(lambda: True)

    def test_too_little_memory_is_not_a_wrong_password(self):
        self.v.close()
        with mock.patch.object(store.argon, "kdf", side_effect=store.nacl.exceptions.RuntimeError("Unexpected failure in key derivation")):
            with self.assertRaisesRegex(VaultError, "memory"):
                Vault.open(self.folder, GOOD)
        self.v = Vault.open(self.folder, GOOD)

    def test_the_last_changed_is_first_in_every_time_zone(self):
        with mock.patch.object(store, "now", side_effect=lambda: next(times)):
            times = iter(["2026-10-25T02:50:00.000+02:00"] * 2 + ["2026-10-25T02:10:00.000+01:00"] * 2)   # when summer time ends
            self.v.add("before")
            self.v.add("after")
        self.assertEqual([e["title"] for e in self.v.entries()], ["after", "before"])

    def test_threads(self):
        e = self.v.add("A")
        jobs = [threading.Thread(target=self.v.attach_bytes, args=(e["id"], f"{i}", os.urandom(1000))) for i in range(12)]
        jobs += [threading.Thread(target=self.v.write, args=(e["id"], "A", str(i))) for i in range(12)]
        for j in jobs:
            j.start()
        for j in jobs:
            j.join()
        self.assertEqual(len(self.again().entries()[0]["files"]), 12)
        self.assertEqual(self.v.check(), [])

    def test_locked_vault_gives_nothing(self):
        e = self.v.add("A")
        self.v.close()
        for call in (self.v.entries, self.v.log, lambda: self.v.add("B")):
            with self.assertRaises(VaultError):
                call()
        self.v = Vault.open(self.folder, GOOD)
        self.assertEqual(self.v.entries()[0]["id"], e["id"])


if __name__ == "__main__":
    unittest.main()
