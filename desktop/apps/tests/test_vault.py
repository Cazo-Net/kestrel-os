#!/usr/bin/env python3
"""Tests of the vault's storage: python3 test_vault.py. Needs python3-nacl."""
import base64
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

GOOD = "correct horse battery staple"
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
        for weak in ("", "short", "aaaaaaaaaaaaaaaaaaa"):
            with self.assertRaises(VaultError):
                Vault.create(self.top / "weak", weak)
        self.assertFalse((self.top / "weak").exists())
        self.v = Vault.open(self.folder, GOOD)

    def test_change(self):
        e = self.v.add("A")
        self.v.write(e["id"], "A", "text")
        with self.assertRaises(WrongPassword):
            self.v.change_password("not the password", "another good password")
        self.v.change_password(GOOD, "another good password")
        self.v.close()
        with self.assertRaises(WrongPassword):
            Vault.open(self.folder, GOOD)
        self.v = Vault.open(self.folder, "another good password")
        self.assertEqual(self.v.text(e["id"]), "text")

    def test_accents_typed_either_way(self):
        self.v.change_password(GOOD, "caf\u00e9 au lait bien chaud")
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
        self.assertTrue(self.v.recovered)
        self.assertEqual(len(self.v.entries()[0]["files"]), 1, "the list before the last change")
        self.v.write(self.e["id"], "A", "two")
        self.assertEqual((self.folder / "index.damaged").read_bytes(), b"junk")
        for _ in range(3):
            self.again().write(self.e["id"], "A", "three")
        self.assertTrue((self.v.data / self.g["data"]).exists(), "data of the damaged list is kept")
        self.assertFalse(self.v.recovered)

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


class Accidents(Base):
    def test_only_one_window(self):
        with self.assertRaises(VaultError):
            Vault.open(self.folder, GOOD)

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

    def test_killed_at_any_moment(self):
        """End the program at each write in turn. The vault must open, with the old text or the new."""
        e = self.v.add("A")
        self.v.write(e["id"], "A", "0")
        self.v.close()
        code = ("import os, sys; sys.path.insert(0, sys.argv[1]); from valcon_vault import store as s\n"
                "v = s.Vault.open(sys.argv[2], sys.argv[3]); left = int(sys.argv[5])\n"
                "def trap(f):\n"
                "    def g(*a, **k):\n"
                "        global left\n"
                "        left -= 1\n"
                "        if left < 0: os._exit(9)\n"
                "        return f(*a, **k)\n"
                "    return g\n"
                "for n in ('replace', 'fsync', 'unlink'): setattr(os, n, trap(getattr(os, n)))\n"
                "v.write(sys.argv[4], 'A', str(int(v.text(sys.argv[4])) + 1)); v.close()")
        died = 0
        for step in range(12):
            before = int(self.again().text(e["id"]))
            self.v.close()
            rc = subprocess.run([sys.executable, "-c", code, sys.path[0], str(self.folder), GOOD, e["id"], str(step)]).returncode
            self.assertIn(rc, (0, 9))
            died += rc == 9
            self.v = Vault.open(self.folder, GOOD)
            self.assertFalse(self.v.recovered)
            self.assertIn(int(self.v.text(e["id"])), (before, before + 1))
            self.assertEqual(self.v.check(), [])
            self.v.close()
        self.assertGreater(died, 5)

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
