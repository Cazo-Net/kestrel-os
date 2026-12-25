#!/usr/bin/env python3
"""Tests of Valcon Backup: python3 test_backup.py [folder for screenshots].

Needs a display, BorgBackup and the packages of the apps. It uses a home folder of its own, and
a folder stands in for the USB disk. With an SSH server installed it also backs up over SSH.
tests/apps_test.py mounts a real USB disk, in a virtual machine.
"""
import datetime
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from unittest import mock

WORK = sys.argv[1:] == ["--work"]          # the worker, started by the window's test
if not WORK:
    base = tempfile.TemporaryDirectory()
    if os.environ.get("WAYLAND_DISPLAY"):   # the desktop's socket is in the real runtime folder
        os.environ["WAYLAND_DISPLAY"] = os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"])
    os.environ |= {"HOME": f"{base.name}/home/anna", "XDG_RUNTIME_DIR": f"{base.name}/run"}
    for name in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        os.environ.pop(name, None)
    os.makedirs(os.environ["HOME"])
    os.makedirs(os.environ["XDG_RUNTIME_DIR"], 0o700)
LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))
sys.path.append(str(LIB.parents[4] / "desktops/kde/includes/usr/lib/valcon"))     # what all of Valcon's windows are made of
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from valcon_backup import borg, places, restore, settings, worker

HOME = settings.HOME
DISK = HOME.parents[1] / "disk {now}::1"   # Borg gives a meaning to both of these
GOOD = "correct horse battery staple"
VOLUME = {"path": "/dev/none", "uuid": "1234-ABCD", "label": "Backup {now}::1", "fstype": "exfat", "size": 64 << 30, "fsavail": 60 << 30, "ro": False,
          "model": "", "parttypename": "", "tran": "usb", "outside": True, "system": False, "mounts": [str(DISK)]}
TARGET = places.disk_target(VOLUME)
TELL = worker.tell

real_volumes = places.volumes
places.volumes = lambda: [VOLUME] if DISK.is_dir() else []   # the folder is the one USB disk, while it exists
if WORK:
    worker.CALM = 0
    sys.exit(worker.main())

from PySide6.QtCore import QItemSelectionModel
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from valcon_apps import ui
from valcon_backup import window
from valcon_vault import store

store.OPS, store.MEMORY = 1, 8 << 20
app = QApplication([])


def write(path, text):
    path = HOME / path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class Case(unittest.TestCase):
    def setUp(self):
        for folder in (HOME, DISK):
            if folder.exists():
                restore.remove(folder)
            folder.mkdir(parents=True)
        shutil.rmtree(settings.RUN, ignore_errors=True)
        self.told = []
        p = mock.patch.object(worker, "tell", lambda *a, **k: self.told.append(a[0]))
        p.start()
        self.addCleanup(p.stop)

    def repo(self, secret=GOOD, address=None):
        return borg.Repo(address or places.Address(places.link(VOLUME["uuid"], DISK) / places.FOLDER), secret)

    def backed_up(self):
        """A repository with one backup of the home folder."""
        repo, c = self.repo(), settings.new_config(TARGET, "day")
        repo.create_repository()
        worker.back_up(repo, c)
        return repo, c

    def restored(self, repo, paths=(), new_folder=False, **changes):
        return restore.restore(repo, repo.archives()[0] | changes, list(paths), new_folder)


class TestBackup(Case):
    def test_nothing_readable_leaves_the_computer(self):
        write("Clients/Northwind secret.txt", "The admin password is hunter2. " * 50)
        repo, _ = self.backed_up()
        stored = b"".join(f.read_bytes() for f in DISK.rglob("*") if f.is_file())
        self.assertGreater(len(stored), 1000)
        for word in (b"hunter2", b"Northwind", b"anna", GOOD.encode()):
            self.assertNotIn(word, stored)
        self.assertNotIn(GOOD, str(repo.environment(3)))

    def test_only_an_encrypted_backup_and_the_right_passphrase_are_accepted(self):
        self.assertFalse(self.repo("").exists())
        repo, _ = self.backed_up()
        self.assertTrue(self.repo("").exists())
        repo.check_access()
        with self.assertRaisesRegex(borg.BorgError, "does not open"):
            self.repo("wrong").check_access()
        for mode in ("none", "authenticated"):
            other = places.Address(places.link(VOLUME["uuid"], DISK) / mode)
            subprocess.run(["borg", "init", "-e", mode, str(other)], env=os.environ | {"BORG_PASSPHRASE": GOOD}, check=True, capture_output=True)
            shutil.rmtree(HOME / ".config/borg")   # as on another computer
            with self.assertRaises(borg.BorgError):
                self.repo(address=other).check_access()

    def test_files_come_back_exactly_and_newer_ones_are_kept(self):
        text = write("Documents/report.txt", "first version")
        script = write("bin/run ü {x}.sh", "#!/bin/sh\n")
        script.chmod(0o750)
        os.utime(script, (1e9, 1e9))
        (HOME / "link").symlink_to("Documents/report.txt")
        write("same.txt", "same")
        locked, gone = write("read only/a.txt", "a").parent, write("read only, deleted/b.txt", "b").parent
        for folder in (locked, gone):
            folder.chmod(0o500)
        write(".cache/x", "cache")
        write(".local/share/Trash/files/y", "trash")
        write(".local/share/flatpak/app/z", "app")
        for home in ("home", "tool-home"):   # a client's own ones
            write(f"engagements/acme/{home}/.cache/x", "cache")
        write("engagements/acme/home/.local/share/Trash/files/y", "trash")
        repo, _ = self.backed_up()
        text.write_text("second version")
        script.unlink()
        (HOME / "link").unlink()
        locked.chmod(0o700)
        (locked / "a.txt").unlink()
        gone.chmod(0o700)
        shutil.rmtree(gone)
        done = self.restored(repo)
        self.assertEqual(text.read_text(), "first version")
        self.assertEqual([pathlib.Path(p).read_text() for p in done["beside"]], ["second version"])
        self.assertEqual((script.stat().st_mode & 0o777, script.stat().st_mtime), (0o750, 1e9))
        self.assertEqual(os.readlink(HOME / "link"), "Documents/report.txt")
        self.assertEqual((locked / "a.txt").read_text(), "a")
        self.assertEqual(((gone / "b.txt").read_text(), gone.stat().st_mode & 0o777), ("b", 0o500))
        self.assertEqual((done["restored"], done["failed"], done["warnings"]), (5, [], []))
        self.assertEqual(self.restored(repo)["restored"], 0)
        paths = []
        repo.files(repo.archives()[0]["name"], lambda f: paths.append(f["path"]))
        self.assertFalse([p for p in paths if "/.cache" in p or "Trash" in p or "flatpak" in p or "valcon-backup" in p])
        self.assertFalse(list(HOME.glob(".valcon-restore-*")))

    def test_every_kind_of_name_can_be_chosen(self):
        names = [os.fsdecode(b"caf\xe9.txt"), "caf?.txt", "two\nlines", "-dash", "[x]*.txt", "{now}", "re:x", "ü"]
        for name in names:
            write(f"Odd/{name}", "x")
        repo, _ = self.backed_up()
        paths = []
        repo.files(repo.archives()[0]["name"], lambda f: f["type"] == "-" and paths.append(f["path"]))
        self.assertEqual(len(paths), len(names))
        for path in paths:
            shutil.rmtree(HOME / "Odd")
            done = self.restored(repo, [path])
            self.assertEqual((done["warnings"], done["failed"]), ([], []))
            both = path.endswith("caf?.txt")   # Borg's list shows the first two names in the same way
            self.assertEqual(sorted(os.listdir(HOME / "Odd")), sorted(names[:2]) if both else [path.rpartition("/")[2]])

    def test_one_failure_does_not_stop_the_rest(self):
        if os.geteuid() == 0:
            self.skipTest("root writes everywhere")
        a, b = write("closed/a.txt", "a"), write("open/b.txt", "b")
        repo, _ = self.backed_up()
        a.unlink()
        b.unlink()
        a.parent.chmod(0o500)
        done = self.restored(repo)
        self.assertEqual((done["restored"], done["failed"]), (1, [f"{a}: Permission denied"]))
        self.assertEqual(b.read_text(), "b")

    def test_files_that_change_or_vanish_meanwhile(self):
        # Borg reads a folder in the order of the inodes, so the first one is the big file
        big, *small = sorted((write(f"{n}.txt", "x") for n in range(6)), key=lambda f: f.stat().st_ino)
        big.write_bytes(os.urandom(40 << 20))
        repo, c = self.repo(), settings.new_config(TARGET, "day")
        repo.create_repository()
        real, seen = repo.create, []

        def create(*a):
            done = real(*a)
            seen.extend(kind for kind, _ in done[0])
            return done
        repo.create = create

        def meddle():
            """As soon as Borg reads the big file, write to it and delete the others."""
            end = time.time() + 60
            while time.time() < end:
                for f in pathlib.Path(f"/proc/{repo.process.pid}/fd").glob("*"):
                    if os.path.realpath(f) == str(big):
                        for s in small:
                            s.unlink()
                        for _ in range(20):
                            os.utime(big)
                            time.sleep(.005)
                        return
        t = threading.Thread(target=meddle)
        t.start()
        worker.back_up(repo, c)
        t.join()
        self.assertIn("FileChangedWarning", seen)
        self.assertIn(borg.GONE, seen)
        s = settings.state()
        self.assertEqual((s["changed"], s["warned"]), (1, 0), s)

    def test_a_new_folder_and_a_new_user_name(self):
        write("Documents/a.txt", "a")
        write("Music/b.txt", "b")
        repo, _ = self.backed_up()
        inside = str(HOME).strip("/")
        done = self.restored(repo, [f"{inside}/Documents"], True)
        self.assertEqual([str(p.relative_to(done["folder"])) for p in pathlib.Path(done["folder"]).rglob("*.txt")], ["Documents/a.txt"])
        shutil.rmtree(HOME / "Documents")
        with mock.patch.object(restore, "HOME", HOME.parent / "ben"):
            restore.HOME.mkdir()
            self.addCleanup(shutil.rmtree, restore.HOME)
            self.restored(repo)
            self.assertEqual((restore.HOME / "Documents/a.txt").read_text(), "a")
        self.assertFalse((HOME / "Documents").exists())
        for home in ("/../../..", "/" + inside + "/../../.."):   # a backup made to do harm
            with self.assertRaises(ValueError):
                self.restored(repo, home=home)

    def test_a_new_computer_with_another_user_name(self):
        write("Documents/a.txt", "a")
        write(".ssh/id_ed25519", "key").chmod(0o600)
        write(".config/autostart/notes.desktop", "old")
        (HOME / ".ssh").chmod(0o700)
        closed = write("closed/b.txt", "b").parent
        for link, to in ((HOME / "inside", HOME / "Documents/a.txt"), (closed / "link", HOME / "Documents"), (HOME / "other", HOME.parent / "annabel/x")):
            link.symlink_to(to)
            os.utime(link, (1e9, 1e9), follow_symlinks=False)
        closed.chmod(0o500)
        os.utime(closed, (1e9, 1e9))
        with open(HOME / "disk.img", "wb") as f:
            f.truncate(64 << 20)
        repo, _ = self.backed_up()
        with mock.patch.object(restore, "HOME", HOME.parent / "ben"):
            ben = restore.HOME
            self.addCleanup(restore.remove, ben)
            for folder in (".ssh", "Documents", ".config/autostart"):
                (ben / folder).mkdir(0o755, parents=True)
            (ben / "Documents").chmod(0o700)
            (ben / ".config/autostart/notes.desktop").write_text("new")
            done = self.restored(repo)
            self.assertEqual([done["failed"], done["warnings"]], [[], []])
            self.assertEqual([(ben / f).stat().st_mode & 0o777 for f in (".ssh", "Documents", "closed")], [0o700, 0o700, 0o500])
            self.assertEqual([os.readlink(ben / f) for f in ("inside", "closed/link", "other")],
                             [str(ben / "Documents/a.txt"), str(ben / "Documents"), str(HOME.parent / "annabel/x")])
            self.assertEqual([(ben / f).lstat().st_mtime for f in ("inside", "closed/link", "closed")], [1e9] * 3)
            self.assertLess((ben / "disk.img").stat().st_blocks * 512, 1 << 20)     # its empty parts need no space
            # Only one of the two starts at the next login. systemd looks at every file there, except those that end like this
            self.assertEqual((ben / ".config/autostart/notes.desktop").read_text(), "old")
            self.assertTrue(done["beside"][0].endswith(").bak"), done)
            self.assertEqual(pathlib.Path(done["beside"][0]).read_text(), "new")
            done = self.restored(repo)
            self.assertEqual([done["restored"], done["beside"], done["failed"]], [0, [], []])

    def test_a_backup_that_belongs_to_another_user(self):
        repo, _ = self.backed_up()
        denied = [("", "Permission denied")]
        self.assertIn("folder", str(repo._whose(repo.explain(denied, []))))
        with mock.patch.object(os, "getuid", return_value=os.getuid() + 1):
            error = repo._whose(repo.explain(denied, []))
        self.assertEqual(error.kind, "Denied")
        self.assertTrue(str(error).endswith(f"sudo chown -R \"$USER\" '{os.path.realpath(DISK)}/Valcon Backup'"), error)

    def test_a_folder_outside_the_home_folder(self):
        outside = HOME.parents[1] / "data"
        outside.mkdir(exist_ok=True)
        self.addCleanup(shutil.rmtree, outside)
        (outside / "c.txt").write_text("c")
        write("a.txt", "a")
        repo, c = self.backed_up()
        c["folders"].append(str(outside))
        worker.back_up(repo, c)
        (outside / "c.txt").unlink()
        self.assertEqual(self.restored(repo)["restored"], 1)
        self.assertEqual((outside / "c.txt").read_text(), "c")
        done = self.restored(repo, [], True)
        self.assertEqual((pathlib.Path(done["folder"]) / str(outside / "c.txt").strip("/")).read_text(), "c")
        disk = outside.rename(outside.with_name("other disk"))
        self.addCleanup(shutil.rmtree, disk)
        outside.symlink_to(disk)
        self.addCleanup(outside.mkdir)
        self.addCleanup(outside.unlink)
        (disk / "c.txt").unlink()
        done = self.restored(repo)
        self.assertEqual(([pathlib.Path(p, "c.txt").read_text() for p in done["beside"]], list(disk.iterdir())), (["c"], []))
        restore.remove(pathlib.Path(done["beside"][0]))
        with mock.patch.object(os, "access", return_value=False):   # a link that only the system can have made
            self.restored(repo)
        self.assertEqual((disk / "c.txt").read_text(), "c")

    def test_a_folder_on_another_disk(self):
        """Files cannot be moved there, so they are copied."""
        other = pathlib.Path(tempfile.mkdtemp(dir="/dev/shm"))
        self.addCleanup(restore.remove, other)
        if other.stat().st_dev == HOME.stat().st_dev:
            self.skipTest("this needs two file systems")
        locked = other / "tools/read only"
        locked.mkdir(parents=True)
        script = locked / "a.sh"
        script.write_text("a")
        script.chmod(0o750)
        (locked / "link").symlink_to("a.sh")
        os.mkfifo(other / "tools/pipe")
        for path in (script, locked):
            os.utime(path, (1e9, 1e9))
        locked.chmod(0o500)
        repo, c = self.backed_up()
        c["folders"].append(str(other))
        worker.back_up(repo, c)
        restore.remove(other / "tools")
        done = self.restored(repo)
        self.assertEqual([(s.st_mode & 0o777, s.st_mtime) for s in (script.stat(), locked.stat())], [(0o750, 1e9), (0o500, 1e9)])
        self.assertEqual((script.read_text(), os.readlink(locked / "link")), ("a", "a.sh"))
        self.assertEqual(len(done["failed"]), 1)
        self.assertRegex(done["failed"][0], "tools: pipe: .* is a named pipe")

    def test_a_file_that_cannot_be_read_is_reported(self):
        if os.geteuid() == 0:
            self.skipTest("root reads everything")
        write("closed.txt", "x").chmod(0)
        write("open.txt", "x")
        self.backed_up()
        s = settings.state()
        self.assertEqual(s["warned"], 1)
        self.assertIn("closed.txt", s["warnings"][0])

    def test_damage_is_found(self):
        write("big.bin", os.urandom(300_000).hex())
        repo, c = self.backed_up()
        worker.test(repo, c)
        self.assertEqual(settings.state()["test_error"], "")
        segment = max((DISK / places.FOLDER / "data").rglob("*"), key=lambda p: p.is_file() and p.stat().st_size)
        with open(segment, "r+b") as f:
            f.seek(200_000)
            f.write(b"damage")
        with self.assertRaises(borg.BorgError):
            worker.test(repo, c)
        self.assertIn("damaged", settings.state()["test_error"])
        settings.update_state(test_error="")
        segment.unlink()
        with self.assertRaises(borg.BorgError):
            worker.test(repo, c)
        self.assertIn("damaged", settings.state()["test_error"])

    def test_old_backups_of_other_computers_stay(self):
        write("a.txt", "a")
        repo, c = self.backed_up()
        def add(name, day): repo.run("create", f"--timestamp=2020-01-{day}T10:00:00", str(HOME), archive=name)
        for day in ("01", "02"):
            add(f"valcon-{c['id']}-2020-{day}", day)
            add(f"valcon-ffffffff-2020-{day}", day)
        with mock.patch.object(borg, "KEEP", ("--keep-last=1",)):
            repo.thin_out(f"valcon-{c['id']}-")
        names = [a["name"] for a in repo.archives()]
        self.assertEqual(len([n for n in names if c["id"] in n]), 1)
        self.assertEqual(len([n for n in names if "ffffffff" in n]), 2)

    def test_a_stopped_backup_can_go_on(self):
        for n in range(30):
            write(f"{n}.bin", os.urandom(500_000).hex())
        repo, c = self.repo(), settings.new_config(TARGET, "day")
        repo.create_repository()
        with self.assertRaises(borg.Stopped):
            repo.create("valcon-x", c["folders"], [], "{}", lambda m: repo.stop())
        worker.back_up(self.repo(), c)
        self.assertEqual(len(self.repo().archives()), 1)
        shutil.copy(HOME / "7.bin", DISK / "before")
        (HOME / "7.bin").unlink()
        self.restored(self.repo())
        self.assertEqual((HOME / "7.bin").read_bytes(), (DISK / "before").read_bytes())


class TestTrouble(Case):
    """Harmful backups, disks that are full or taken away, and what an interrupted backup leaves."""

    def crafted(self, repo, *entries):
        """Make a backup of (name, text), (folder, mode), (link, "-> target") and (hard link, "= target"), in this order."""
        tar = HOME.parents[1] / "crafted.tar"
        with tarfile.open(tar, "w") as f:
            for name, what in entries:
                m = tarfile.TarInfo(name)
                if isinstance(what, int):
                    m.type, m.mode = tarfile.DIRTYPE, what
                elif what.startswith("-> "):
                    m.type, m.linkname = tarfile.SYMTYPE, what[3:]
                elif what.startswith("= "):
                    m.type, m.linkname = tarfile.LNKTYPE, what[2:]
                else:
                    m.size = len(what)
                f.addfile(m, io.BytesIO(what.encode()) if m.isreg() else None)
        repo.run("import-tar", str(tar), archive="crafted")

    def test_a_harmful_backup_changes_nothing_outside(self):
        """Borg before 1.4.5 follows links and dots in a backup while it writes (CVE-2026-62268)."""
        outside = HOME.parents[1] / "outside"
        (outside / "folder").mkdir(parents=True)
        self.addCleanup(shutil.rmtree, outside)
        (outside / "secret.txt").write_text("secret")

        def state():
            return {p.name: (s.st_mode, s.st_ino, s.st_nlink, s.st_mtime_ns, p.is_file() and p.read_text())
                    for p in sorted(outside.rglob("*")) for s in [p.stat()]}
        before = state()
        home, dots = str(HOME).strip("/"), "x/" + "../" * 12 + str(outside).strip("/")
        for name, entries in {
                "a link": [("way", f"-> {outside}"), ("way/secret.txt", "harm"), ("way/new.txt", "harm"), ("way/folder", 0o777)],
                "dots": [(f"{dots}/secret.txt", "harm"), (f"{dots}/new.txt", "harm"), (f"{dots}/folder", 0o777)],
                "a hard link": [("way", f"-> {outside}"), ("taken.txt", f"= {home}/way/secret.txt"), ("taken 2.txt", f"= {home}/{dots}/secret.txt")],
                }.items():
            for new_folder in (True, False):
                with self.subTest(name, new_folder=new_folder):
                    self.setUp()
                    repo = self.repo()
                    repo.create_repository()
                    self.crafted(repo, *((f"{home}/{n}", what) for n, what in entries), (f"{home}/good.txt", "good"))
                    done = self.restored(repo, [], new_folder, home=str(HOME))
                    self.assertEqual(state(), before)
                    self.assertEqual((pathlib.Path(done["folder"]) / "good.txt").read_text(), "good")
                    self.assertFalse([p for p in HOME.rglob("*") if p.is_file() and not p.is_symlink() and p.read_bytes() == b"secret"])
                    self.assertTrue(done["warnings"])
        # Here Borg does nothing wrong. The links would harm when the two parts are put together in the new folder.
        for link, folder in (("", f"{home}/"), (f"{home}/", "")):
            self.setUp()
            repo = self.repo()
            repo.create_repository()
            self.crafted(repo, (f"{link}way", f"-> {outside}"), (f"{folder}way", 0o777), (f"{folder}way/secret.txt", "harm"),
                         (f"{folder}way/new.txt", "harm"), (f"{home}/good.txt", "good"))
            done = self.restored(repo, [], True, home=str(HOME))
            self.assertEqual((state(), done["failed"], done["warnings"]), (before, [], []))
            self.assertEqual(len(list(pathlib.Path(done["folder"]).rglob("new.txt"))), 1)

    def test_a_program_in_a_sandbox_leads_no_file_out(self):
        """A client's workspace, an app from the store and Firefox in Security mode can put links in their own folders."""
        outside = HOME / ".config/autostart"
        outside.mkdir(parents=True)
        folder = write("engagements/acme/home/tools/1.desktop", "harm").parent
        write(folder / "2.desktop", "harm")
        link, away = folder.with_name("link"), folder.with_name("away")
        repo, _ = self.backed_up()
        restore.remove(folder)
        folder.symlink_to(outside)
        done = self.restored(repo)
        self.assertEqual((list(outside.iterdir()), os.readlink(folder), done["failed"]), ([], str(outside), []))
        self.assertEqual([sorted(os.listdir(p)) for p in done["beside"]], [["1.desktop", "2.desktop"]])

        # A program that still runs puts the link there at the worst moment: after the check, or between two files.
        check, put = restore.link_of_the_user, restore.put

        def swap():
            folder.rename(away)
            link.rename(folder)

        def check_and_swap(path):
            found = check(path)
            if path.name == folder.name:
                swap()
            return found

        def swap_and_put(source, *rest):
            if source.name == "2.desktop":
                swap()
            put(source, *rest)
        for name, function, failed, came in (("link_of_the_user", check_and_swap, [f"{folder}: Not a directory"], []),
                                             ("put", swap_and_put, [], ["1.desktop", "2.desktop"])):
            folder.unlink()
            shutil.rmtree(away, ignore_errors=True)
            folder.mkdir()
            link.symlink_to(outside)
            with mock.patch.object(restore, name, function):
                done = self.restored(repo)
            self.assertEqual((list(outside.iterdir()), done["failed"], sorted(os.listdir(away))), ([], failed, came))

    def test_nothing_is_restored_if_borg_cannot_be_shut_in(self):
        write("a.txt", "a")
        repo, _ = self.backed_up()
        self.program("bwrap", "echo 'bwrap: No permissions to create new namespace' >&2; exit 1")
        with self.assertRaisesRegex(borg.BorgError, "No permissions"):
            self.restored(repo)

    def test_borg_has_no_network_while_it_restores_from_a_disk(self):
        write("a.txt", "a")
        repo, _ = self.backed_up()
        with mock.patch.object(borg, "cage", wraps=borg.cage) as cage:
            done = self.restored(repo, new_folder=True)
        self.assertEqual((pathlib.Path(done["folder"]) / "a.txt").read_text(), "a")
        self.assertEqual([call.kwargs for call in cage.call_args_list], [{"network": False}])
        mine = os.readlink("/proc/self/ns/net")
        for network in (False, True):
            inside = subprocess.run([*borg.cage(HOME, network=network), "readlink", "/proc/self/ns/net"], capture_output=True, text=True, check=True)
            self.assertEqual(inside.stdout.strip() == mine, network)
        # A server is reached through the network.
        far = self.repo(address=places.Address("ssh://backup@server.example/./valcon", "ssh"))
        with mock.patch.object(far, "run", return_value=[]) as run:
            far.extract("one", [], pathlib.Path(tempfile.mkdtemp(dir=HOME)))
        self.assertNotIn("--unshare-net", run.call_args.kwargs["within"])
        self.assertIn("--unshare-net", borg.cage(HOME, network=False))

    def program(self, name, script):
        """Put a program of this name before the real one."""
        folder = HOME.parents[1] / "programs"
        folder.mkdir(exist_ok=True)
        (folder / name).write_text(f"#!/bin/sh\n{script}\n")
        (folder / name).chmod(0o755)
        p = mock.patch.dict(os.environ, PATH=f"{folder}:{os.environ['PATH']}")
        p.start()
        self.addCleanup(shutil.rmtree, folder)
        self.addCleanup(p.stop)

    def test_stop_ends_a_restore_at_once(self):
        for n in range(80):
            write(f"{n}.bin", "").write_bytes(os.urandom(1 << 20))
        repo, _ = self.backed_up()
        came, remove = [], restore.remove

        def count(folder):
            came.append(len(list(folder.rglob("*.bin"))))
            remove(folder)
        with mock.patch.object(restore, "remove", count), self.assertRaises(borg.Stopped):
            restore.restore(repo, repo.archives()[0], [], True, lambda m: repo.stop())
        self.assertLess(came[0], 80)
        self.assertFalse([*HOME.glob(".valcon-restore-*"), *HOME.glob("Restored*"), *(DISK / places.FOLDER).glob("lock.*")])

    def test_what_was_left_by_a_restore_that_was_cut_off(self):
        write("a.txt", "a")
        repo, _ = self.backed_up()
        old, used = HOME / ".valcon-restore-old", HOME / ".valcon-restore-used"
        write(old / "files/big.bin", "x").parent.chmod(0o500)
        used.mkdir()
        with restore.hold(used) as free:
            self.assertTrue(free)
            self.restored(repo)
        self.assertEqual((old.exists(), used.exists()), (False, True))

    def test_locks_that_were_left_do_not_matter(self):
        repo, c = self.backed_up()
        repo.patience = 2
        cache = next((HOME / ".cache/borg").glob("*/config")).parent

        def leave():
            for place in (DISK / places.FOLDER, cache):
                (place / "lock.exclusive").mkdir()
                (place / "lock.exclusive/valcon-backup.1-0").touch()   # there is always a program with the number 1
                (place / "lock.roster").write_text('{"exclusive": [["valcon-backup", 1, 0]]}')
        leave()
        with mock.patch.object(borg, "borg_runs", lambda: False):
            worker.back_up(repo, c)
        self.assertEqual(len(repo.archives()), 2)
        leave()
        with mock.patch.object(borg, "borg_runs", lambda: True), self.assertRaisesRegex(borg.BorgError, "in use"):
            worker.back_up(repo, c)
        seen = []
        shutil.rmtree(DISK / places.FOLDER)
        shutil.rmtree(cache.parent)
        write("a.txt", "a")
        repo.create_repository()
        repo.create("x", [str(HOME)], [], "{}", lambda m: seen.append(borg.borg_runs()))
        self.assertTrue(any(seen), seen)    # on a slow computer the last messages are read after Borg has ended

    def test_notes_on_this_computer_that_a_power_cut_damaged(self):
        repo, c = self.backed_up()
        for name in ("config", "chunks", "files", "README"):
            for empty in (b"", bytes(3000)):     # what is left of a file that was not written out
                for f in (HOME / ".cache/borg").glob(f"*/{name}*"):
                    if f.is_file():
                        f.write_bytes(empty)
                repo.archives()
                worker.back_up(repo, c)
        self.assertEqual(self.restored(repo)["failed"], [])
        self.assertTrue(repo.archives())

    def test_a_full_disk_ends_the_backup_at_once(self):
        repo, c = self.backed_up()
        said = json.dumps({"type": "log_message", "levelname": "WARNING", "msgid": "BackupOSError",
                           "message": "/home/a/x.bin: read: [Errno 28] No space left on device"})
        self.program("borg", f"echo '{said}' >&2\nexec sleep 40")
        start = time.monotonic()
        with self.assertRaisesRegex(borg.BorgError, "not enough free space"):
            repo.create("x", c["folders"], [], "{}")
        self.assertLess(time.monotonic() - start, 20)
        for text, kind in (("/a: read: [Errno 2] No such file or directory: '/run/user/1000/valcon-backup/disk-1/Valcon Backup/data/0/7'", "Disk"),
                           ("/a: read: [Errno 30] Read-only file system", "Denied"), ("/a: read: [Errno 5] Input/output error", None),
                           ("/a: open: [Errno 2] No such file or directory: 'a'", None),
                           ("/a: read: [Errno 28] b: file changed while we backed it up", None),
                           ("/a: read: [Errno 28] b: open: [Errno 13] Permission denied: '/a: read: [Errno 28] b'", None)):
            self.assertEqual(getattr(repo._hopeless("create", text), "kind", None), kind, text)
        self.assertEqual(repo._hopeless("extract", "a: write: [Errno 28] No space left on device").kind, "NoSpace")
        restore.remove(DISK)
        self.assertEqual(repo._hopeless("create", "/a: read: [Errno 5] Input/output error").kind, "Disk")

    def test_the_disk_is_taken_away(self):
        for n in range(80):
            write(f"{n}.bin", "").write_bytes(os.urandom(1 << 20))
        repo, c = self.repo(), settings.new_config(TARGET, "day")
        repo.create_repository()
        away, real = DISK.with_name("away"), borg.Repo.create
        self.addCleanup(lambda: away.exists() and shutil.rmtree(away))

        def create(repo, *a):
            return real(repo, *a[:-1], lambda m: DISK.is_dir() and DISK.rename(away))
        with mock.patch.object(borg.Repo, "create", create):
            self.assertEqual(worker.do(c, "backup", GOOD, False), 1)
        self.assertEqual(settings.state()["error"], "The disk was disconnected before the end. Connect it again, and a new backup starts.")
        self.assertEqual(self.told, ["The backup failed"])
        with self.assertRaisesRegex(borg.BorgError, "disconnected"), mock.patch.object(repo, "gone", lambda: True):
            repo.archives()
        away.rename(DISK)
        self.assertEqual(worker.do(c, "backup", GOOD, False), 0, settings.state())
        self.assertEqual((settings.state()["error"], settings.state()["files"]), ("", 80))


class TestVaults(Case):
    def vault(self, folder="Vaults"):
        (HOME / folder).mkdir(parents=True)
        vault = store.Vault.create(HOME / folder / "Northwind", GOOD)
        entry = vault.add("Admin login")
        vault.write(entry["id"], "Admin login", "no rate limit")
        vault.attach_bytes(entry["id"], "shot.png", b"p" * 3_000_000)
        return vault, entry["id"]

    def test_a_vault_opens_after_it_was_restored(self):
        vault, entry = self.vault()   # still open while it is copied
        repo, _ = self.backed_up()
        vault.close()
        shutil.rmtree(HOME / "Vaults")
        self.restored(repo)
        again = store.Vault.open(HOME / "Vaults/Northwind", GOOD)
        self.assertEqual(again.text(entry), "no rate limit")
        self.assertEqual(again.check(), [])
        again.close()

    def test_a_vault_that_changes_meanwhile_is_copied_again(self):
        real = borg.Repo.create
        for folder in ("Vaults", "engagements/acme/vaults"):   # the second belongs to one client
            self.setUp()
            vault, entry = self.vault(folder)
            count = []

            def create(repo, *a, **k):
                done = real(repo, *a, **k)
                if not count:
                    vault.write(entry, "Admin login", "changed meanwhile")
                count.append(1)
                return done
            with mock.patch.object(borg.Repo, "create", create):
                repo, _ = self.backed_up()
            vault.close()
            self.assertEqual((len(count), len(repo.archives())), (2, 1), folder)
            shutil.rmtree(HOME / folder)
            self.restored(repo)
            again = store.Vault.open(HOME / folder / "Northwind", GOOD)
            self.assertEqual(again.text(entry), "changed meanwhile")
            again.close()

    def test_other_files_named_vault_json(self):
        """HashiCorp's Vault has such files. Neither the home folder nor a project with one is a vault."""
        for name in ("vault.json", "data/a.txt", "project/vault.json", "project/b.txt"):
            write(name, "first")
        repo, _ = self.backed_up()
        (HOME / "data/a.txt").unlink()
        write("project/b.txt", "second")
        done = self.restored(repo)
        self.assertEqual([(HOME / name).read_text() for name in ("data/a.txt", "project/b.txt")], ["first", "first"])
        self.assertEqual((done["failed"], [pathlib.Path(p).read_text() for p in done["beside"]]), ([], ["second"]))

    def test_two_states_of_a_vault_are_never_mixed(self):
        vault, entry = self.vault()
        repo, _ = self.backed_up()
        for text in ("newer", "newest"):
            vault.write(entry, "Admin login", text)
        vault.close()
        done = self.restored(repo)
        self.assertEqual(len(done["beside"]), 1)
        for folder, text in ((HOME / "Vaults/Northwind", "newest"), (done["beside"][0], "no rate limit")):
            v = store.Vault.open(folder, GOOD)
            self.assertEqual(v.text(entry), text)
            self.assertEqual(v.check(), [])
            v.close()


class TestSchedule(Case):
    def test_when_a_backup_is_due(self):
        now, hour = 2_000_000_000, 3600
        for when, last, due in (("day", now - 17 * hour, True), ("day", now - 12 * hour, False), ("week", now - 100 * hour, False),
                                ("week", now - 160 * hour, True), ("hand", 0, False), ("day", now + 50 * hour, True), ("day", 0, True)):
            self.assertEqual(settings.due({"when": when}, {"last": last}, now), due, (when, last))

    def test_the_worker_does_only_what_is_due(self):
        write("a.txt", "a")
        repo, c = self.backed_up()
        settings.save_config(c)
        settings.keep_passphrase(GOOD)
        self.assertEqual((settings.CONFIG / "passphrase").stat().st_mode & 0o777, 0o600)
        with mock.patch.object(worker, "CALM", 0):
            with mock.patch.object(borg.subprocess, "Popen", side_effect=AssertionError("Borg was started")):
                self.assertEqual(worker.main(), 0)
            settings.update_state(last=0)
            away = DISK.rename(DISK.with_name("away"))
            for _ in range(3):
                self.assertEqual(worker.main(), 0)
            self.assertEqual(self.told, ["A backup is due"])   # said once, not each time
            self.assertTrue(settings.state()["waiting"])
            away.rename(DISK)
            with mock.patch.object(worker, "CALM", 1e9):   # right after login
                self.assertEqual(worker.main(), 0)
            with mock.patch.object(settings, "systemctl", return_value=mock.Mock(stdout="active\n")):   # a game runs
                self.assertEqual(worker.main(), 0)
            self.assertEqual(len(repo.archives()), 1)
            self.assertEqual(worker.main(), 0, settings.state())
            self.assertGreater(settings.state()["last"], 0)
            self.assertFalse(settings.state()["waiting"])
            self.assertEqual(len(repo.archives()), 2)
            # The user asks for something just when a backup that was due is running
            real = worker.back_up
            for what, tested in (("backup", False), ("test", True)):
                settings.update_state(last=0)

                def meanwhile(*a, what=what):
                    settings.ask(what, GOOD)
                    real(*a)
                with mock.patch.object(worker, "back_up", meanwhile):
                    self.assertEqual(worker.main(), 0, settings.state())
                self.assertFalse(settings.asked())
                self.assertEqual("tested" in settings.state(), tested)
        self.assertEqual(len(repo.archives()), 4)

    def test_the_notification_of_a_failure_goes_away(self):
        calls, owner = [], [":1.5"]

        def call(name, *args):
            calls.append(args)
            return owner[0] if args[0] == "GetNameOwner" else "7"
        with mock.patch.object(worker, "call", call):
            for urgent, same, closed in ((True, True, True), (True, False, False), (False, True, False)):
                calls.clear()
                owner[0] = ":1.5"
                TELL("The backup failed", "a <b> & c", urgent)
                self.assertIn("a &lt;b&gt; &amp; c", calls[0])
                owner[0] = ":1.5" if same else ":1.9"   # the desktop crashed, so the number can be another app's now
                worker.take_back()
                worker.take_back()
                self.assertEqual(calls.count(("CloseNotification", "u", "7")), closed, (urgent, same))

    def test_systemd_waits_for_the_disk(self):
        calls = []
        with mock.patch.object(settings, "systemctl", lambda *a: calls.append(a) or mock.Mock(returncode=0)):
            c = settings.new_config(TARGET, "day")
            settings.schedule(c)
            link = settings.UNITS / "dev-disk-by\\x2duuid-1234\\x2dABCD.device.wants/valcon-backup.service"
            self.assertTrue(link.is_symlink())
            settings.schedule(c | {"when": "hand"})
            self.assertFalse(link.is_symlink())
        self.assertEqual([c[0] for c in calls], ["daemon-reload", "enable", "daemon-reload", "disable"])


class TestPlaces(Case):
    def test_only_plain_server_names_pass(self):
        self.assertEqual(places.address(places.server_target("anna@backup.example.org", 22, "my/backup")), "ssh://anna@backup.example.org:22/./my/backup")
        self.assertEqual(places.address(places.server_target("anna@[::1]", 2222, "/srv/b")), "ssh://anna@[::1]:2222/srv/b")
        for bad in ("backup.example.org", "-oProxyCommand=x@host", "anna@-oX", "anna@host;id", "anna@host/x", "a b@host"):
            with self.assertRaises(places.PlaceError):
                places.server_target(bad, 22, "b")
        for bad in ("", "../x", "a b", "$(id)", "a//b", "-x/../y"):
            with self.assertRaises(places.PlaceError):
                places.server_target("anna@host", 22, bad)

    def test_disks_of_the_system_are_not_offered(self):
        self.assertTrue(places.usable(VOLUME))
        for change in ({"system": True}, {"fstype": "iso9660"}, {"fstype": "crypto_LUKS"}, {"ro": True}, {"outside": False, "mounts": []},
                       {"parttypename": "EFI System"}, {"size": 1 << 20}):
            self.assertFalse(places.usable(VOLUME | change), change)

        def disk(name, uuid=None, fstype=None, mount=None, *children, **more):
            return {"path": f"/dev/{name}", "uuid": uuid, "label": uuid and f"label {uuid}", "fstype": fstype, "size": 64 << 30, "fsavail": None,
                    "mountpoints": [mount], "hotplug": False, "tran": None, "model": None, "ro": False, "parttypename": None,
                    "children": list(children)} | more
        tree = [disk("sda", None, None, None, disk("sda1", "1", "vfat", "/boot/efi"), disk("sda2", "2", "ext4"),
                     disk("sda3", "3", "crypto_LUKS", None, disk("mapper/root", "4", "btrfs", "/")), tran="sata"),
                disk("sdb", None, None, None, disk("sdb1", "5", "iso9660", "/run/live/medium"), disk("sdb3", "6", "exfat"), tran="usb", hotplug=True),
                disk("sdc", None, None, None, disk("sdc1", "7", "ntfs"), disk("sdc2", "8", "ext4", "/media/anna/x"), tran="usb", hotplug=True, model="Elements "),
                disk("nvme1n1", None, None, None, disk("nvme1n1p1", "9", "ext4", "/mnt/data"), disk("nvme1n1p2", "10", "btrfs"), tran="nvme"),
                disk("sdd", "11", "exfat", tran="usb")]
        with mock.patch.object(places, "run", return_value=mock.Mock(stdout=json.dumps({"blockdevices": tree}))):
            found = [v for v in real_volumes() if places.usable(v)]
        self.assertEqual([v["uuid"] for v in found], ["7", "8", "9", "11"])
        self.assertEqual((found[0]["tran"], found[0]["model"], found[0]["mounts"], found[1]["mounts"]), ("usb", "Elements", [], ["/media/anna/x"]))
        with mock.patch.object(places, "run", return_value=mock.Mock(stdout="")):
            self.assertEqual(real_volumes(), [])

    def test_the_last_one_unmounts_the_disk(self):
        mounted = [False]

        def run(*argv):
            busy = any(os.path.realpath(f) == str(DISK) for f in pathlib.Path("/proc/self/fd").glob("*"))
            done = not mounted[0] if argv[1] == "mount" else mounted[0] and not busy
            mounted[0] ^= done
            return mock.Mock(returncode=0 if done else 1, stderr="")
        for name, new in (("run", run), ("volumes", lambda: [VOLUME | {"mounts": [str(DISK)] if mounted[0] else []}])):
            p = mock.patch.object(places, name, new)
            p.start()
            self.addCleanup(p.stop)
        for first in (0, 1):   # the window and the worker, in both orders
            both = [places.ready(TARGET), places.ready(TARGET)]
            addresses = [b.__enter__() for b in both]
            both[first].__exit__(None, None, None)
            self.assertTrue(mounted[0])
            both[1 - first].__exit__(None, None, None)
            self.assertFalse(mounted[0])
            self.assertEqual((addresses[first].unplug, addresses[1 - first].unplug), (False, True))
        with places.ready(TARGET) as address:
            opened = os.open(DISK, os.O_RDONLY)   # by the user, in the meantime
        os.close(opened)
        self.assertEqual((mounted[0], address.unplug), (True, False))
        with places.ready(TARGET) as address:   # so it stays mounted from now on
            pass
        self.assertEqual((mounted[0], address.unplug), (True, False))

    def test_a_firewall_of_this_computer_is_not_the_server(self):
        """With IPv6, ssh says "Permission denied" for it too. Then a backup is tried again later, and nobody has to allow this computer."""
        ssh = "sh -c 'echo ssh: connect to host nas port 22: Permission denied >&2; exit 255' ssh"
        with self.assertRaises(borg.BorgError) as e:
            self.repo("", places.Address("ssh://anna@nas:22/./backup", ssh)).exists()
        self.assertTrue(e.exception.kind.startswith("ConnectionClosed"), str(e.exception))

    def test_ssh_ended_before_borg_spoke(self):
        """Borg then calls the connection broken, not closed. Only ssh knows whether it ever got there."""
        folder = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / "borg").write_text("""#!/bin/sh
echo '{"type": "log_message", "levelname": "ERROR", "msgid": "ConnectionBrokenWithHint", "message": "Broken Pipe"}' >&2
exit 87
""")
        (folder / "borg").chmod(0o755)
        for says, kind in (("ssh: connect to host nas port 22: Permission denied", "ConnectionClosed"),
                           ("anna@nas: Permission denied (publickey).", borg.NOT_ALLOWED), ("", "ConnectionBrokenWithHint")):
            ssh = f"sh -c 'echo \"{says}\" >&2; exit 255' ssh"
            with self.subTest(says), mock.patch.dict(os.environ, PATH=f"{folder}:{os.environ['PATH']}"), self.assertRaises(borg.BorgError) as e:
                self.repo("", places.Address("ssh://anna@nas:22/./backup", ssh)).exists()
            self.assertEqual(e.exception.kind, kind, str(e.exception))

    @unittest.skipUnless(os.path.exists("/usr/sbin/sshd"), "no SSH server here")
    def test_over_ssh(self):
        etc = HOME.parents[1] / "sshd"
        etc.mkdir(exist_ok=True)
        port = 20000 + os.getpid() % 20000
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(etc / "host")], check=True)
        user = subprocess.run(["id", "-un"], capture_output=True, text=True).stdout.strip()
        server = subprocess.Popen(["/usr/sbin/sshd", "-D", "-e", "-f", "/dev/null", "-p", str(port), "-h", str(etc / "host"), "-o", "ListenAddress=127.0.0.1",
                                   "-o", f"AuthorizedKeysFile={etc}/allowed", "-o", "StrictModes=no", "-o", "PidFile=none", "-o", "UsePAM=no"],
                                  stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait)
        self.addCleanup(server.kill)
        time.sleep(1)
        target = places.server_target(f"{user}@127.0.0.1", port, str(etc / "backup"))
        self.assertEqual(places.connect_command(target)[-1], f"{user}@127.0.0.1")
        # This key may use the one folder and nothing else on the server
        (etc / "allowed").write_text(f'command="borg serve --restrict-to-path {etc}/backup",restrict ' + pathlib.Path(f"{places.KEY}.pub").read_text())
        known = etc / "known"
        real = places.ssh(target)
        self.assertIn("StrictHostKeyChecking=yes", real)
        with mock.patch.object(places, "ssh", lambda _t: f"{real} -o UserKnownHostsFile={known} -o GlobalKnownHostsFile=/dev/null"):
            host, ours, allowed = f"[127.0.0.1]:{port} ", pathlib.Path(f"{places.KEY}.pub").read_text(), (etc / "allowed").read_text()
            for trusted, keys, message in ((None, allowed, "does not know the server"), (ours, allowed, "ssh-keygen -f .*known. -R "),
                                           ((etc / "host.pub").read_text(), "", "does not let this computer in"),
                                           (None, 'command="PATH=/none; borg serve" ' + ours, "not installed on the server")):
                if trusted:
                    known.write_text(host + trusted)
                (etc / "allowed").write_text(keys)
                with places.ready(target) as address, self.assertRaisesRegex(borg.BorgError, message):
                    self.repo("", address).exists()
            (etc / "allowed").write_text(allowed)
            write("a.txt", "over ssh")
            with places.ready(target | {"folder": str(etc / "other")}) as address, self.assertRaisesRegex(borg.BorgError, "does not allow"):
                self.repo("", address).exists()
            with places.ready(target) as address:
                repo = self.repo(address=address)
                self.assertFalse(repo.exists())
                repo.create_repository()
                repo.check_access()
                worker.back_up(repo, settings.new_config(target, "day"))
                (HOME / "a.txt").unlink()
                self.restored(repo)
        self.assertEqual((HOME / "a.txt").read_text(), "over ssh")

    def test_changed_key_that_borg_heard_only_in_part(self):
        """Borg stops listening when the connection ends, so the command that accepts the new key can be missing."""
        ssh, asked = HOME / "ssh", HOME / "asked"
        ssh.write_text(f"""#!/bin/sh
echo "@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @" >&2
[ ! -e {asked} ] || echo "  ssh-keygen -f '/known' -R '[server]:22'" >&2
touch {asked}
sleep .2
exit 255
""")
        ssh.chmod(0o755)
        with mock.patch.object(places, "ssh", lambda _t: str(ssh)), places.ready(places.server_target("me@server", 22, "/backup")) as address, \
                self.assertRaisesRegex(borg.BorgError, "ssh-keygen -f '/known' -R"):
            self.repo("", address).exists()


class TestWindow(Case):
    def setUp(self):
        super().setUp()
        self.workers, self.said = [], []
        for thing, name, new in ((settings, "systemctl", self.systemctl), (ui, "tell", lambda *a: self.said.append(a[1])), (ui, "ask", lambda *a, **k: True),
                                 (window.QDesktopServices, "openUrl", lambda url: self.said.append(url.toLocalFile()))):
            p = mock.patch.object(thing, name, new)
            p.start()
            self.addCleanup(p.stop)
        write("Documents/report.txt", "first version")
        write("Pictures/photo.jpg", "p" * 40000)
        store.Vault.create(HOME / "Vaults/Northwind", GOOD).close()
        self.w = window.Window()
        self.w.show()
        self.addCleanup(self.close)

    def systemctl(self, *args):
        """Stands in for systemd: starts and stops the real worker."""
        if args[0] == "start":
            self.workers.append(subprocess.Popen([sys.executable, __file__, "--work"]))
        elif args[0] == "stop":
            self.workers[-1].terminate()
        return mock.Mock(returncode=0, stdout="activating" if any(p.poll() is None for p in self.workers) else "inactive")

    def close(self):
        self.wait()
        self.w.close()

    def wait(self, seconds=.1):
        end = time.time() + seconds
        while time.time() < end or self.w.job or any(p.poll() is None for p in self.workers):
            app.processEvents()
            time.sleep(.005)
        end = time.time() + .2     # the file system's messages arrive a little later
        while time.time() < end:
            app.processEvents()

    def shot(self, name):
        self.wait(.3)
        if SHOTS:
            SHOTS.mkdir(exist_ok=True)
            self.w.grab().save(str(SHOTS / f"{name}.png"))

    def set_up(self):
        w = self.w
        w.places.setCurrentRow(0)
        w.check_place()
        self.wait()
        self.assertEqual(w.pages.currentIndex(), 1)
        w.first.setText(GOOD)
        w.second.setText(GOOD)
        w.kept.setChecked(True)
        w.set_up()
        self.wait()

    def test_set_up_back_up_and_restore(self):
        w = self.w
        self.shot("1-place")
        w.places.setCurrentRow(1)
        self.shot("1-server")
        w.server.setText("nonsense")
        w.check_place()
        self.assertIn("name@address", w.place_note.text())
        w.places.setCurrentRow(0)
        w.check_place()
        self.wait()
        w.suggest()
        self.shot("2-passphrase")
        for first, second, kept, part in (("short", "short", True, "at least 12"), ("password2026", "password2026", True, "passphrase is too easy"),
                                          (GOOD, GOOD + "x", True, "not the same"), (GOOD, GOOD, False, "Confirm")):
            w.first.setText(first)
            w.second.setText(second)
            w.kept.setChecked(kept)
            w.set_up()
            self.assertIn(part, w.secret_note.text())
        self.assertFalse(any(DISK.iterdir()))
        w.kept.setChecked(True)
        w.set_up()
        self.wait()
        self.assertEqual(w.pages.currentIndex(), 2)
        self.assertTrue(w.status.text().startswith("Backed up today at"), w.status.text() + w.problem.text())
        self.assertFalse(w.problem_card.isVisible())
        self.assertEqual(settings.passphrase(), GOOD)
        self.shot("3-overview")
        w.ask_worker("test")
        self.wait()
        self.assertIn("Tested today", w.detail.text())
        # One changed file, one deleted
        write("Documents/report.txt", "second version")
        (HOME / "Pictures/photo.jpg").unlink()
        w.show_restore()
        self.wait()
        self.assertEqual(w.archives.count(), 1)
        w.tree.topLevelItem(0).child(0)
        self.shot("4-restore")
        self.assertTrue(w.tree.isColumnHidden(3))
        w.search.setText("PHOTO")
        self.wait(.5)
        self.assertFalse(w.tree.isColumnHidden(3))
        found = [w.tree.topLevelItem(i) for i in range(w.tree.topLevelItemCount())]
        self.assertEqual([(i.text(0), i.text(3)) for i in found], [("photo.jpg", "Pictures")])
        self.shot("4-search")
        w.tree.topLevelItem(0).setSelected(True)
        w.bring_back(False)
        self.wait()
        self.assertTrue((HOME / "Pictures/photo.jpg").exists(), w.restore_note.text())
        w.search.setText("")
        self.wait(.5)
        w.tree.selectAll()
        w.bring_back(True)
        self.wait()
        self.assertEqual((pathlib.Path(self.said[-1]) / "Documents/report.txt").read_text(), "first version")
        self.assertEqual((HOME / "Documents/report.txt").read_text(), "second version")
        self.shot("5-restored")
        # A second backup, then each of the two is deleted
        w.leave_restore()
        w.ask_worker("backup")
        self.wait()
        w.show_restore()
        self.wait()
        self.assertEqual(w.archives.count(), 2)
        older = w.archives.item(1).data(window.DATA)["name"]
        with mock.patch.object(ui, "ask", return_value=False):
            w.delete_archive()
        self.assertIsNone(w.job)
        with mock.patch.object(ui, "ask", return_value=True) as asked:
            w.delete_archive()
            self.wait()
            self.assertIn("gone for good", asked.call_args[0][2])
            self.assertEqual([w.archives.item(i).data(window.DATA)["name"] for i in range(w.archives.count())], [older])
            self.assertEqual(w.archive["name"], older)
            w.tree.selectAll()
            w.bring_back(True)      # it is still complete
            self.wait()
            self.assertEqual((pathlib.Path(self.said[-1]) / "Documents/report.txt").read_text(), "first version")
            self.assertEqual(settings.state()["last"], datetime.datetime.fromisoformat(w.archive["time"]).timestamp())
            self.shot("6-delete")
            w.delete_archive()
            self.wait()
        self.assertEqual((w.archives.count(), w.delete_button.isEnabled()), (0, False))
        self.assertIn("no backup yet", w.restore_note.text())
        w.leave_restore()
        self.assertEqual(w.status.text(), "No backup yet")

    def test_a_server_with_the_keyboard(self):
        restore.remove(DISK)
        w = self.w
        w.list_disks()
        w.places.setCurrentRow(0, QItemSelectionModel.SelectionFlag.NoUpdate)   # what the list does when it gets the focus
        self.assertFalse(w.server_card.isVisible())
        w.places.itemActivated.emit(w.places.item(0))
        self.assertTrue(w.server_card.isVisible())
        self.assertIs(w.focusWidget(), w.server)
        self.assertNotIn("name@address", w.place_note.text())
        w.server.setText("anna@127.0.0.1")
        w.port.setValue(1)
        w.place_button.setFocus()
        w.check_place()
        self.wait()
        self.assertIn("did not answer", w.place_note.text())
        self.assertIs(w.focusWidget(), w.place_button)

    def test_a_vault_is_chosen_as_a_whole(self):
        write("vault.json", "of another program")
        write("data/a.txt", "a")
        self.set_up()
        self.w.show_restore()
        self.wait()
        tree = self.w.tree
        home = tree.topLevelItem(0)
        vaults = next(home.child(i) for i in range(home.childCount()) if home.child(i).text(0) == "Vaults")
        vaults.setExpanded(True)
        self.assertIn("as a whole", vaults.child(0).text(0))
        self.assertEqual(vaults.child(0).childCount(), 0)
        self.w.search.setText("index")
        self.wait(.5)
        self.assertEqual(tree.topLevelItemCount(), 0)

    def test_a_place_that_could_not_be_saved_leaves_the_old_history(self):
        self.set_up()
        settings.update_state(last=1234, changed=5)
        before, old = settings.state(), settings.STATE / "state.json.before"
        for failing in ("save_config", "keep_passphrase"):
            old.write_text('{"last": 1}')   # left by a power cut
            self.w.places.setCurrentRow(0)
            self.w.check_place()
            self.wait()
            self.w.first.setText(GOOD)
            with mock.patch.object(settings, failing, side_effect=OSError(28, "No space left on device")):
                self.w.set_up()
                self.wait()
            self.assertIn("could not be saved", self.w.secret_note.text())
            self.assertEqual((settings.state(), old.exists()), (before, False))

    def test_an_existing_backup_on_a_new_computer(self):
        self.set_up()
        self.w.close()
        restore.remove(HOME)
        HOME.mkdir()
        self.w = w = window.Window()
        w.show()
        w.places.setCurrentRow(0)
        w.check_place()
        self.wait()
        self.assertFalse(w.second.isVisible())
        w.first.setText("wrong passphrase")
        w.set_up()
        self.wait()
        self.assertIn("does not open", w.secret_note.text())
        w.first.setText(GOOD)
        w.automatic.setChecked(False)
        w.set_up()
        self.wait()
        self.assertIsNone(settings.passphrase())
        w.show_restore()
        self.wait()
        w.tree.selectAll()
        w.bring_back(False)
        self.wait()
        self.assertEqual((HOME / "Documents/report.txt").read_text(), "first version", w.restore_note.text())
        store.Vault.open(HOME / "Vaults/Northwind", GOOD).close()

    def test_a_full_disk_says_so(self):
        w, full = self.w, mock.patch.object(settings, "write", side_effect=OSError(28, "No space left on device"))
        with full:
            self.set_up()
            self.assertEqual(w.pages.currentIndex(), 1)
            self.assertIn("could not be saved on this computer", w.secret_note.text())
            self.assertEqual(settings.config(), {})
        w.set_up()    # the backup is already there, and the passphrase still typed in
        self.wait()
        self.assertEqual(w.pages.currentIndex(), 2, w.secret_note.text())
        before = settings.config()
        with full:
            with mock.patch.object(window.QFileDialog, "getExistingDirectory", return_value="/etc"):
                w.add_folder("leave_out")
            w.when.show_value("week")
            w.change_when()
        self.assertEqual(self.said[-2:], ["That could not be saved"] * 2)
        self.assertEqual((w.config, settings.config(), w.when.value()), (before, before, "day"))
        with full:    # the plan needs the passphrase for as long as it stays
            w.when.show_value("hand")
            w.change_when()
        self.assertEqual((settings.config(), settings.passphrase()), (before, GOOD))
        w.when.show_value("hand")
        w.change_when()
        self.assertEqual((settings.config()["when"], settings.passphrase()), ("hand", None))
        with mock.patch.object(settings, "save_config", side_effect=OSError(28, "No space left on device")):
            w.when.show_value("day")
            w.change_when()
        self.assertEqual((settings.config()["when"], settings.passphrase()), ("hand", None))

    def test_why_a_backup_does_not_open_stays_on_the_screen(self):
        self.set_up()
        w = self.w
        w.show_restore()
        self.wait()
        with mock.patch.object(borg.Repo, "files", side_effect=borg.BorgError("This backup is damaged.")):
            w.open_archive(w.archives.item(0).data(window.DATA))
            w.search.setText("report")
            self.wait(.5)
            w.search.clear()
        w.search_timer.stop()
        with mock.patch.object(borg.Repo, "files", side_effect=borg.BorgError("This backup is damaged.")):
            w.open_archive(w.archives.item(0).data(window.DATA))
            self.wait()
        self.assertEqual(w.restore_note.text(), "This backup is damaged.")

    def test_without_the_disk(self):
        self.set_up()
        away = DISK.rename(DISK.with_name("away"))
        self.addCleanup(lambda: away.exists() and shutil.rmtree(away))
        self.w.ask_worker("backup")
        self.wait()
        self.assertIn("Connect the disk", self.w.problem.text())
        self.shot("6-no-disk")

    def test_light_theme(self):
        old = app.palette()
        self.addCleanup(app.setPalette, old)
        p = QPalette(QColor("#F4F5F7"))
        app.setPalette(p)
        self.set_up()
        self.shot("7-light")


if __name__ == "__main__":
    unittest.main()
