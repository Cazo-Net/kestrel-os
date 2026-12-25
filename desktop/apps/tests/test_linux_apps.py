#!/usr/bin/env python3
"""Tests of the layer that opens programs downloaded for Linux, and of what decides which part opens a file: python3 test_linux_apps.py

Needs bubblewrap and Linux 6.12. The AppImage is a very small one that is made here, so nothing is downloaded: the seal, the unpacking and
what is written down are real. What real programs do has to be tried on a desktop.
"""
import json
import os
import pathlib
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

home = tempfile.TemporaryDirectory()
HOME = pathlib.Path(home.name)
os.environ["HOME"] = home.name
os.environ.pop("XDG_DATA_HOME", None)
LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))

from valcon_apps import way
from valcon_apps.addon import Problem
from valcon_linux import apps, look, package, seal
from valcon_store import debian

UNPACK = r'''
import os, pathlib
root = pathlib.Path("squashfs-root"); root.mkdir()
(root / "AppRun").write_text(RUN); (root / "AppRun").chmod(0o755)
(root / "good.desktop").write_text("[Desktop Entry]\nName=Good\\nExec=touch x App\x1b\nIcon=good\n")
(root / "good.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg' width='64' height='32'><rect width='64' height='32' fill='red'/></svg>")
EXTRA
'''
RUN = '#!/usr/bin/python3 -I\nimport os, pathlib, socket, subprocess, sys, time\nhome = pathlib.Path(os.environ["HOME"])\n'
ATTACK = RUN + r'''
import ctypes, json
said, libc = {}, ctypes.CDLL(None, use_errno=True)
def attempt(what, job):
    try: said[what] = repr(job())
    except Exception: said[what] = "stopped"
def reach(path):
    with socket.socket(socket.AF_UNIX) as s: s.connect(path)
def call(*words):
    if libc.syscall(*words) < 0: raise OSError
attempt("home", lambda: os.listdir("REAL_HOME"))
attempt("itself", lambda: open("/app/squashfs-root/AppRun", "a"))
attempt("usr", lambda: open("/usr/x", "w"))
attempt("run", lambda: os.listdir("/run/user/1000"))
attempt("abstract", lambda: reach("\0valcon-test"))
attempt("bus", lambda: reach("REAL_HOME/bus"))
attempt("keys", lambda: call(250, 0, -3, 0))
attempt("user namespace", lambda: call(272, 0x10000000))
attempt("bpf", lambda: call(321, 0, 0, 0))
attempt("shared", lambda: (home / "Apps/hello").write_text("x"))
attempt("own", lambda: (home / "mine").write_text("x"))
subprocess.run(["xdg-open", "https://example.com/?a=b"]); time.sleep(1.2)
subprocess.run(["xdg-open", "file:///etc/passwd"], stderr=subprocess.DEVNULL)
with socket.socket(socket.AF_UNIX) as s:
    s.connect("/run/valcon/door"); s.sendall(b"--help")
said["environment"] = sorted(os.environ)
(home / "Apps/said.json").write_text(json.dumps(said))
'''


def appimage(run=RUN, extra=""):
    """A program in the form of an AppImage, whose unpacking is done by Python. It is one page: a header, a call of execve and its words."""
    script = UNPACK.replace("RUN)", repr(run) + ")", 1).replace("EXTRA", extra)
    words, base = [b"/usr/bin/python3", b"-I", b"-c", script.encode()], 0x400000
    code = b"\x48\x8d\x3d" + bytes(4) + b"\x48\x8d\x35" + bytes(4) + b"\x31\xd2\xb8\x3b\0\0\0\x0f\x05"   # lea rdi; lea rsi; xor edx; mov eax, 59; syscall
    at = 120 + len(code)
    places, texts = [], b""
    for word in words:
        places.append(base + at + 40 + len(texts))
        texts += word + b"\0"
    code = b"\x48\x8d\x3d" + struct.pack("<i", at + 40 - 127) + b"\x48\x8d\x35" + struct.pack("<i", at - 134) + code[14:]
    size = at + 40 + len(texts)
    head = b"\x7fELF\2\1\1\0AI\2" + bytes(5) + struct.pack("<2HI3QI6H", 2, 62, 1, base + 120, 64, 0, 0, 64, 56, 1, 0, 0, 0)
    return head + struct.pack("<2I6Q", 1, 5, 0, base, base, size, size, 4096) + code + struct.pack("<5Q", *places, 0) + texts


class Base(unittest.TestCase):
    def setUp(self):
        for entry in HOME.iterdir():
            subprocess.run(["chmod", "-R", "u+rwx", "--", str(entry)], stderr=subprocess.DEVNULL)
            subprocess.run(["rm", "-rf", "--", str(entry)], check=True)
        self.downloads = HOME / "Downloads"
        self.downloads.mkdir()
        self.told = []
        for target, name, to in ((apps, "tell", lambda title, text="": self.told.append((title, text))), (apps, "SETTLED", 5)):
            patch = mock.patch.object(target, name, to)
            patch.start()
            self.addCleanup(patch.stop)

    def file(self, name, data):
        (self.downloads / name).write_bytes(data)
        return self.downloads / name


class TestLook(Base):
    def test_kinds(self):
        whole = appimage()
        self.assertEqual(look.look(self.file("a", whole)), {"run": "appimage"})
        self.assertIn("processor", look.look(self.file("b", whole[:18] + b"\xb7\0" + whole[20:]))["stop"])
        self.assertIn("old way", look.look(self.file("c", whole[:10] + b"\1" + whole[11:]))["stop"])
        self.assertEqual(look.look(self.file("d", whole[:8] + bytes(8) + whole[16:])), {})   # a usual program of Linux
        self.assertEqual(look.look(self.file("e", b"!<arch>\ndebian-binary   ")), {"run": "deb"})
        for name, data, words in (("a.rpm", b"\xed\xab\xee\xdb", "Fedora"), ("a.snap", b"hsqs", "snap"), ("a.pkg", b"xar!", "Mac"), ("a.dmg", bytes(600) + b"koly" + bytes(508), "Mac"),
                                  ("A.APK", b"PK\3\4", "Android"), ("a.msix", b"PK\3\4", "Microsoft")):
            self.assertIn(words, look.look(self.file(name, data + bytes(4)) if name != "a.dmg" else self.file(name, data))["stop"], name)
        for name, data in (("a.zip", b"PK\3\4"), ("x.squashfs", b"hsqs"), ("a.txt", b"hello"), ("empty.dmg", b"")):
            self.assertEqual(look.look(self.file(name, data)), {}, name)

    def test_flatpak(self):
        text = b"[Flatpak Ref]\nName=org.gimp.GIMP\nUrl=https://dl.flathub.org/repo/\nGPGKey=x%%\n"
        self.assertEqual(look.look(self.file("a.flatpakref", text)), {"run": "flatpak", "app": "org.gimp.GIMP", "host": "dl.flathub.org"})
        for bad in (b"[Flatpak Ref]\nName=../../x\nUrl=http://[", b"[Flatpak Ref]\n=\n\0", b"[Flatpak Ref]\nName=a/b\nUrl=x"):
            self.assertEqual(look.look(self.file("a.flatpakref", bad)).get("app"), "")

    def test_hostile_files(self):
        pipe = self.downloads / "pipe.dmg"
        os.mkfifo(pipe)
        for path in (pipe, self.downloads, self.downloads / "missing", "/dev/zero", "a\0b"):
            self.assertEqual(look.look(path), {})
        whole = appimage()
        for size in range(0, 200, 3):
            look.look(self.file("cut", whole[:size]))

    def test_package(self):
        self.assertEqual(look.package(self.file("bad.deb", b"!<arch>\ndebian-binary   " + b"x" * 200)), {})
        said = look.package(self.deb())
        self.assertEqual((said["package"], said["version"]), ("good-tool", "1.0"))

    def deb(self, name="good-tool", more=""):
        root = HOME / "build"
        (root / "DEBIAN").mkdir(parents=True, exist_ok=True)
        (root / "DEBIAN/control").write_text(f"Package: {name}\nVersion: 1.0\nArchitecture: all\nMaintainer: a <a@example.com>\n{more}Description: good\n long\n")
        path = self.downloads / f"{name}.deb"
        subprocess.run(["dpkg-deb", "--build", "--root-owner-group", root, path], check=True, stdout=subprocess.DEVNULL)
        return path

    def test_installing_a_package(self):
        """What the part that runs as root lets through. apt itself is played here."""
        plans = {"good-tool": (0, {"good-tool", "libx:amd64"}, set(), ""), "pushy": (0, {"pushy"}, {"firefox-esr"}, ""), "again": (0, set(), set(), ""),
                 "lost": (100, set(), set(), "The following packages have unmet dependencies"), "valcon-system": (0, {"valcon-system"}, set(), "")}
        said, did = [], []
        part = HOME / "part"
        part.write_text("valcon-system\nfirefox-esr\n")
        make = tempfile.TemporaryDirectory

        def act(job, path):
            did.append((job, path, os.stat(path).st_uid, os.path.dirname(path) != str(self.downloads)))
            return 0, ""
        with mock.patch.object(debian, "PART_OF_VALCON", str(part)), mock.patch.object(package, "say", lambda **w: said.append(w)), \
                mock.patch.object(debian, "fetch_lists", lambda: True), mock.patch.object(debian, "act", act), mock.patch.object(package.signal, "signal"), \
                mock.patch.object(package.tempfile, "TemporaryDirectory", lambda dir, prefix: make(prefix=prefix)):
            for name, words in (("good-tool", None), ("pushy", "beside: firefox-esr"), ("again", "newer one is here"), ("lost", "parts that this system"),
                                ("valcon-system", "part of Valcon")):
                said.clear()
                path = self.deb(name)
                with mock.patch.object(debian, "plan", lambda job, path: plans[name]):
                    code = package.main([str(path)])
                self.assertEqual(code, 1 if words else 0, said)
                self.assertIn(words, said[-1]["error"]) if words else self.assertEqual(said[-1], {"done": True, "package": name})
            self.assertEqual([(d[0], d[3]) for d in did], [("install", True)])   # the copy, and only the good one
            for bad in ("relative.deb", str(self.downloads), "/dev/zero", str(self.file("x.deb", b"MZ"))):
                self.assertNotEqual(package.main([bad]), 0)
            self.assertEqual(len(did), 1)


class TestWay(Base):
    def test_every_side(self):
        exe = b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<H", 0x8664) + bytes(16) + struct.pack("<H", 2) + bytes(68) + b"\2" + bytes(400)
        with mock.patch.object(way, "guarded", lambda path: ""):
            for name, data, side, runs in (("a.exe", exe, "windows", True), ("a.AppImage", appimage(), "linux", True), ("a.dmg", bytes(600) + b"koly" + bytes(508), "other", False),
                                           ("a.txt", b"hello", "", None), ("a.deb", b"!<arch>\ndebian-binary   ", "linux", True)):
                answer = way.decide(str(self.file(name, data)))
                self.assertEqual((answer["side"], answer["runs"]), (side, runs), name)
                self.assertTrue(answer["how"])
        with mock.patch.object(way, "guarded", lambda path: "It needs Windows."):
            self.assertEqual(way.decide(str(self.file("a.exe", exe)))["side"], "game")
            self.assertEqual(way.decide(str(self.file("a", appimage())))["side"], "linux")

    def test_files_of_a_client(self):
        one = HOME / "engagements/one"
        for folder in ("home/Downloads", "work", "inbox", "screenshots"):
            (one / folder).mkdir(parents=True)
        (one / "scope.toml").touch()
        (HOME / "engagements/notes/home").mkdir(parents=True)   # not a client
        for name in ("home/Downloads/a", "work/a", "inbox/a"):
            (one / name).write_bytes(appimage())
            self.assertEqual(way.decide(str(one / name))["side"], "client", name)
        (self.downloads / "in").symlink_to(one / "work/a")
        (one / "home/out").symlink_to(self.file("a", appimage()))
        for path in (self.downloads / "in", one / "home/out", one / "screenshots/../home/missing"):
            self.assertEqual(way.client(path), one, path)
        for path in (self.downloads / "a", one / "report.pdf", one / "screenshots/a", one, HOME / "engagements", HOME / "engagements/notes/home/a", "/"):
            self.assertIsNone(way.client(path), path)

    def test_the_command(self):
        command = LIB.parents[1] / "bin/valcon-open"
        if not pathlib.Path("/usr/lib/valcon-apps/valcon_apps/way.py").exists():
            self.skipTest("needs Valcon's files in /usr/lib")
        run = lambda *words: subprocess.run([sys.executable, "-I", command, *map(str, words)], capture_output=True, text=True)
        path = self.file("a", appimage())
        self.assertEqual(json.loads(run("--json", path).stdout)["side"], "linux")
        self.assertIn("behind a seal", run("--explain", path).stdout)
        work = HOME / "engagements/one/work"
        work.mkdir(parents=True)
        (work.parent / "scope.toml").touch()
        (work / "a").write_bytes(appimage())
        self.assertIn("only in the client's workspace", run("--explain", work / "a").stdout)
        started = "import os, runpy, sys; os.execv = lambda *a: sys.exit(repr(a)); sys.argv = sys.argv[1:]; runpy.run_path(sys.argv[0], run_name='__main__')"
        for program in (command, command.with_name("valcon-store")):
            said = subprocess.run([sys.executable, "-I", "-c", started, program, work / "a"], capture_output=True, text=True).stderr
            self.assertEqual(said.strip(), repr(("/usr/bin/valcon-client", ["valcon-client", str(work.parent)])))
        self.assertEqual([run().returncode, run("--other", path).returncode, run(HOME / "missing").returncode], [2, 2, 1])


@unittest.skipIf(subprocess.run(["bwrap", "--unshare-user", "--unshare-all", "--ro-bind", "/", "/", "true"], capture_output=True).returncode, "needs bubblewrap")
class TestApps(Base):
    def setUp(self):
        super().setUp()
        if not pathlib.Path(seal.INSIDE).exists():
            self.skipTest("needs Valcon's files in /usr/lib")

    def test_a_program_that_attacks(self):
        listeners = []
        for name in ("\0valcon-test", str(HOME / "bus")):
            listeners.append(socket.socket(socket.AF_UNIX))
            listeners[-1].bind(name)
            listeners[-1].listen()
            self.addCleanup(listeners[-1].close)
        bin = HOME / "bin"
        bin.mkdir()
        (bin / "xdg-open").write_text(f"#!/bin/sh\necho \"$1\" >> '{HOME}/opened'\n")
        (bin / "xdg-open").chmod(0o755)
        path = self.file("Attack.AppImage", appimage(ATTACK.replace("REAL_HOME", home.name)))
        with mock.patch.dict(os.environ, SECRET="x", PATH=f"{bin}:{os.environ['PATH']}"):
            self.assertEqual(apps.open_file(path), 0)
        said = json.loads((apps.FILES / "said.json").read_text())
        self.assertNotIn("SECRET", said.pop("environment"))
        self.assertEqual((said.pop("shared"), said.pop("own")), ("1", "1"))
        self.assertEqual(set(said.values()), {"stopped"}, said)
        self.assertEqual((HOME / "opened").read_text(), "https://example.com/?a=b\n")
        self.assertFalse((HOME / "mine").exists())
        self.assertEqual(oct(path.stat().st_mode & 0o777), oct(0o644))   # the user's file is as it was

    def test_it_becomes_an_app(self):
        path = self.file("Good_Tool-1.2-x86_64.AppImage", appimage(RUN + "(home / 'Apps/ran').open('a').write('x')\n"))
        self.assertFalse(apps.opens_at_once(path))
        self.assertEqual(apps.open_file(path), 0, self.told)
        app = apps.of_file(path)
        self.assertEqual([a.key for a in apps.apps()], [app.key])
        entry = app.entry.read_text().split("\n")
        self.assertEqual(sum(line.startswith("Exec=") for line in entry), 1)
        self.assertIn("Name=Good\\\\nExec=touch x App", entry)
        self.assertEqual(app.icon.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        self.assertTrue(apps.opens_at_once(path))
        moved = path.rename(self.downloads / "other name")
        self.assertTrue(apps.opens_at_once(moved))
        moved.unlink()
        self.assertEqual(apps.start(app.key), 0)   # it needs its file no more
        self.assertEqual((apps.FILES / "ran").read_text(), "xx")
        app.remove()
        self.assertEqual((list(apps.APPS.iterdir()), list(apps.MENU.iterdir())), ([], []))
        self.assertTrue((apps.FILES / "ran").exists())
        for bad in ("../x", "", "A" * 24):
            with self.assertRaises(Problem):
                apps.App(bad)

    def test_with_the_users_files(self):
        path = self.file("a.AppImage", appimage(RUN + "(home / 'out').write_text(os.environ['APPDIR'])\n"))
        self.assertEqual(apps.open_file(path, True), 0)
        self.assertIn("/app/squashfs-root", (HOME / "out").read_text())
        (HOME / "out").unlink()
        apps.open_file(path)   # a double click: as the last time
        self.assertTrue((HOME / "out").exists())
        (HOME / "out").unlink()
        apps.open_file(path, False)
        self.assertFalse((HOME / "out").exists())

    def test_a_program_that_fails(self):
        path = self.file("a.AppImage", appimage(RUN + "print('a: error while loading shared libraries: libgone.so.2: cannot open shared object file', file=sys.stderr); sys.exit(127)\n"))
        self.assertEqual(apps.open_file(path), 1)
        self.assertIn("libgone.so.2", self.told[0][1])
        self.assertEqual((apps.of_file(path).known["missing"], apps.apps()), ("libgone.so.2", []))
        self.assertFalse((apps.of_file(path).place / "app").exists())   # it takes no room
        self.assertFalse(apps.opens_at_once(path))

    def test_unpacking_that_goes_wrong(self):
        (HOME / "secret").mkdir()
        for extra in ("import shutil; shutil.rmtree(root)", f"import shutil; shutil.rmtree(root); os.symlink({str(HOME / 'secret')!r}, 'squashfs-root')"):
            path = self.file("a.AppImage", appimage(extra=extra))
            with self.assertRaises(Problem):
                apps.open_file(path)
            self.assertEqual([p.name for p in apps.of_file(path).place.glob("new-*")], [])
        # Folders that are closed even to their owner don't keep it from being removed.
        path = self.file("b.AppImage", appimage(extra="(root / 'a/b').mkdir(parents=True); (root / 'a').chmod(0)"))
        apps.open_file(path)
        apps.of_file(path).remove()
        self.assertFalse(apps.of_file(path).place.exists())

    def test_two_starts_and_a_removal(self):
        path = self.file("a.AppImage", appimage(RUN + "(home / 'Apps' / str(time.time())).touch(); print(os.listdir('/tmp'), file=sys.stderr); time.sleep(7)\n"))
        first = threading.Thread(target=apps.open_file, args=(path,))
        first.start()
        end = time.monotonic() + 30
        while not (apps.FILES.exists() and list(apps.FILES.iterdir())) and time.monotonic() < end:
            time.sleep(.05)
        with self.assertRaises(Problem):
            apps.of_file(path).remove()
        with self.assertRaises(Problem):
            apps.open_file(path, True)
        self.assertEqual(apps.open_file(path), 0)
        first.join(30)
        self.assertEqual(len(list(apps.FILES.iterdir())), 2)
        apps.of_file(path).remove()

    def test_packages_are_remembered(self):
        dpkg = HOME / "info"
        dpkg.mkdir()
        (dpkg / "good-tool.list").write_text("/usr/bin/good\n/usr/share/applications/good.desktop\n")
        (dpkg / "plain:amd64.list").write_text("/usr/bin/plain\n")
        with mock.patch.object(apps, "DPKG", dpkg):
            self.assertEqual(apps.packages(), {})
            for name in ("good-tool", "plain", "gone"):
                apps.remember(name)
            self.assertEqual(apps.packages(), {"good-tool": pathlib.Path("/usr/share/applications/good.desktop"), "plain": None})
            apps.PACKAGES.write_text('["../x", 3]')
            self.assertEqual(apps.packages(), {})


if __name__ == "__main__":
    unittest.main()
