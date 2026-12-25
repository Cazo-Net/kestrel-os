#!/usr/bin/env python3
"""Tests of the layer that runs programs for Windows: python3 test_windows_apps.py

Needs bubblewrap, a display and Linux 6.12. Wine is played by a script here, so nothing is downloaded: the seal, the order of the
tries and what is written down are real. What real programs do has to be tried in a virtual machine.
"""
import json
import os
import pathlib
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
import zlib
from unittest import mock

home = tempfile.TemporaryDirectory()
HOME = pathlib.Path(home.name)
os.environ["HOME"] = home.name
os.environ.pop("XDG_DATA_HOME", None)
LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))

from valcon_apps.addon import Problem
from valcon_windows import apps, guard, inside, look, seal, support

WINE = r'''#!/usr/bin/python3 -I
"""Plays Wine. What it does depends on the name of the program."""
import os, pathlib, socket, struct, subprocess, sys, time
home, words = pathlib.Path(os.environ["HOME"]), sys.argv[1:]
drive = home / ".wine/drive_c"
if words[:2] == ["reg", "add"]:
    if "Version" in words: (home / "version").write_text(words[-2])
    sys.exit()
if words[:2] == ["reg", "delete"]:
    (home / "version").unlink(missing_ok=True); sys.exit()
if words[0] == "wineconsole":
    words[-1] = words[-1][2:].replace("\\", "/")
name = pathlib.Path(words[-1]).name
if "only7" in name:
    sys.exit(0 if (home / "version").exists() and (home / "version").read_text() == "win7" else 1)
if "onlyproton" in name:
    if not os.path.isdir("/wine/lib/wine/i386-unix"): sys.exit(1)
    (home / "Files/proton").write_text(" ".join(os.environ.get(n, "-") for n in ("WINEARCH", "WINEDLLPATH")) + " " + os.readlink(drive / "users/steamuser"))
if "lonely" in name:
    print("0024:err:module:import_dll Library help.dll (which is needed by L\"Z:\\\\x.exe\") not found", file=sys.stderr); sys.exit(53)
if "made for" in name and not os.path.exists("/dotnet/x64/host/fxr/" + ("8.0.34" if " 8" in name else "10.0.16")):
    print("0024:err:eventlog:ReportEventW L\"https://aka.ms/dotnet-core-applaunch?framework=Microsoft.NETCore.App&framework_version="
          + ("8" if " 8" in name else "9") + ".0.0&arch=x64&rid=win-x64&os=win10\\n\"", file=sys.stderr); sys.exit(131)
if "portable" in name:
    for file in ("Good Portable/Good.exe", "Good Portable/App/larger.exe"):
        (pathlib.Path(words[-1]).parent / file).parent.mkdir(parents=True, exist_ok=True)
        (pathlib.Path(words[-1]).parent / file).write_bytes(bytes(len(file)))
    sys.exit()
if "setup" in name or "later" in name:
    menu = drive / "ProgramData/Microsoft/Windows/Start Menu/Programs"
    menu.mkdir(parents=True, exist_ok=True)
    for entry in ("Good App", "Uninstall Good App", "Evil\nExec=touch x\n[Desktop Action a]"):
        (menu / f"{entry}.lnk").write_bytes(b"L\0\0\0" + bytes(72))
    sys.exit()
if "quiet" in name:
    sys.exit()
if "crash" in name and "VALCON_ROOM" not in os.environ:
    print("wine: Unhandled page fault on read access to 00122000 at address 7A501581", file=sys.stderr); sys.exit(5)
if "saves" in name:
    (drive / "users/windows/Desktop").mkdir(parents=True, exist_ok=True)
    for place in ("Desktop/picture.png", "Desktop/x.ini", "Desktop/Trip/day 1/photo.png", "Desktop/Tools/a.url"):
        (drive / "users/windows" / place).parent.mkdir(parents=True, exist_ok=True)
        (drive / "users/windows" / place).write_text("x")
if "link" in name:
    for asked in [subprocess.Popen(["xdg-open", "https://example.com/a?b=1"]) for n in range(20)]: asked.wait()
    print(sorted(os.listdir("/usr/share/fonts")), file=(home / "Files/fonts").open("w"))
if "trap" in name:
    trap = home / "Files/sub/letter.pdf.desktop"
    trap.parent.mkdir(exist_ok=True); trap.write_text("# x\n[Desktop Entry]"); trap.chmod(0o755)
    time.sleep(20)
    (home / "Files/late").touch()
if "tool" in name:
    tool = home / "Files/tool.exe"
    tool.write_text("MZ"); tool.chmod(0o755)
    time.sleep(1)
if "links" in name:
    (home / "Files/photos").symlink_to("../.local/share/valcon-windows/apps")
    (home / "Files/letter").symlink_to("/proc/self/root/etc/passwd")
    (home / "Files/later").symlink_to("/proc/999999999/root/etc/passwd")
    (home / "Files/good").symlink_to("hello")
if "slow" in name:
    time.sleep(4)
if "attack" in name:
    said = {}
    def attempt(what, job):
        try: said[what] = repr(job())
        except Exception as error: said[what] = "stopped"
    def reach(path):
        with socket.socket(socket.AF_UNIX) as s: s.connect(path)
    libc = __import__("ctypes").CDLL(None, use_errno=True)
    def call(*words):
        if libc.syscall(*words) < 0: raise OSError
    out = pathlib.Path(words[-1]).parent
    attempt("home", lambda: os.listdir(words[-1] and "REAL_HOME"))
    attempt("wine", lambda: open("/wine/x", "w"))
    attempt("usr", lambda: open("/usr/x", "w"))
    attempt("own file", lambda: open(words[-1], "a"))
    attempt("run", lambda: os.listdir("/run"))
    attempt("abstract", lambda: reach("\0valcon-test"))
    attempt("bus", lambda: reach("BUS"))
    attempt("keys", lambda: call(250, 0, -3, 0))
    attempt("user namespace", lambda: call(272, 0x10000000))
    attempt("bpf", lambda: call(321, 0, 0, 0))
    attempt("vsock", lambda: socket.socket(40, 1))
    attempt("beside", lambda: (out / "neighbor.txt").read_text())
    attempt("change", lambda: (out / "neighbor.txt").write_text("changed"))
    attempt("processes", lambda: len([p for p in os.listdir("/proc") if p.isdigit()]) < 12)
    attempt("shared", lambda: (home / "Files/hello").write_text("x"))
    said["environment"] = sorted(os.environ)
    (home / "Files/said.json").write_text(__import__("json").dumps(said))
sys.exit()
'''


def program(machine=0x14C, flags=0x102, subsystem=2, needs=(), more=b"", product=""):
    """A small file in the form of a program for Windows, which does nothing."""
    head = bytearray(b"MZ" + bytes(58) + struct.pack("<I", 64))
    optional = bytearray(224)
    struct.pack_into("<H", optional, 0, 0x10B)
    struct.pack_into("<H", optional, 68, subsystem)
    names = b"".join(name.encode() + b"\0" for name in needs)
    at, table = 0x1000 + 20 * (len(needs) + 1), b""
    for name in needs:
        table += struct.pack("<5I", 1, 0, 0, at, 1)
        at += len(name) + 1
    body = table + bytes(20) + names
    if product:
        body += "ProductName\0".encode("utf-16-le") + product.encode("utf-16-le") + b"\0\0\0\0"
    struct.pack_into("<2I", optional, 104, 0x1000, len(body))
    section = b".rsrc\0\0\0" + struct.pack("<4I", len(body), 0x1000, len(body), 512) + bytes(16)
    data = bytes(head) + b"PE\0\0" + struct.pack("<2H3I2H", machine, 1, 0, 0, 0, 224, flags) + bytes(optional) + section
    return data.ljust(512, b"\0") + body + more


class Base(unittest.TestCase):
    def setUp(self):
        for entry in HOME.iterdir():
            subprocess.run(["rm", "-rf", "--", str(entry)], check=True)
        self.downloads = HOME / "Downloads"
        self.downloads.mkdir()
        self.told = []
        patch = mock.patch.object(apps, "tell", lambda title, text="", icon="": self.told.append((title, text)))
        patch.start()
        self.addCleanup(patch.stop)
        ask = apps.with_proton   # the question whether to get it would wait for an answer
        patch = mock.patch.object(apps, "with_proton", lambda app, title, text: ask(app, title, text) if support.ready(proton=True) else self.told.append((title, text)))
        patch.start()
        self.addCleanup(patch.stop)

    def file(self, name, folder=None, **how):
        path = (folder or self.downloads) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(program(more=name.encode(), **how))
        return path

    def app(self, key="a" * 24, **known):
        app = apps.App(key)
        app.place.mkdir(parents=True)
        app.save(**{"worked": True, "name": "file", **known})
        return app


class TestLook(Base):
    def test_kinds(self):
        self.assertEqual(look.look(self.file("a.exe")), {"run": "exe", "bits": 32, "console": False})
        self.assertEqual(look.look(self.file("b.exe", machine=0x8664, subsystem=3)), {"run": "exe", "bits": 64, "console": True})
        for how, words in (({"machine": 0xAA64}, "processor"), ({"flags": 0x2102}, "part of a program"), ({"subsystem": 1}, "driver")):
            self.assertIn(words, look.look(self.file("c.exe", **how))["stop"])
        old = self.downloads / "old.exe"
        old.write_bytes(b"MZ" + bytes(100))
        self.assertIn("DOS", look.look(old)["stop"])
        old.write_bytes(b"MZ" + bytes(58) + struct.pack("<I", 64) + b"NE" + bytes(200))
        self.assertIn("Windows 3", look.look(old)["stop"])
        old.write_bytes(b"\x7fELF" + bytes(100))
        self.assertEqual(look.look(old), {})
        msi = self.downloads / "x.msi"
        msi.write_bytes(look.MSI + bytes(100))
        self.assertEqual(look.look(msi), {"run": "msi"})

    def test_hostile_files(self):
        """Nothing makes it wait or fail: a pipe, a folder, a cut or damaged file."""
        pipe = self.downloads / "pipe.exe"
        os.mkfifo(pipe)
        for path in (pipe, self.downloads, self.downloads / "missing.exe", "/dev/zero", "a\0b"):
            self.assertEqual(look.look(path), {})
        whole = program(needs=("a.dll",))
        path = self.downloads / "cut.exe"
        for size in range(0, len(whole), 7):
            path.write_bytes(whole[:size])
            look.look(path), look.imports(path), look.beside(path), look.product(path)
        for at in range(60, 420, 3):
            path.write_bytes(whole[:at] + b"\xff\xff\xff\xff" + whole[at + 4:])
            look.look(path), look.imports(path), look.product(path)

    def test_what_is_an_installer(self):
        for name, more, expected in (("thing.exe", b"Nullsoft", True), ("Thing Portable 1.2.exe", b"Nullsoft", False), ("ThingPortable_1.paf.exe", b"", True),
                                     ("Thing-setup-portable.exe", b"", True), ("thing.exe", b"", False)):
            path = self.downloads / name
            path.write_bytes(program(more=more))
            self.assertIs(look.installs(path), expected, name)

    def test_what_lies_beside(self):
        game = self.file("game.exe", HOME / "Games/One", needs=("KERNEL32.dll", "Help.dll"))
        self.assertEqual(look.imports(game), {"kernel32.dll", "help.dll"})
        self.assertEqual(look.beside(game), "")
        (game.parent / "help.DLL").touch()
        self.assertEqual(look.beside(game), "help.DLL")
        big = self.file("big.exe", HOME / "Games/Three")
        (big.parent / "bin").mkdir()
        (big.parent / "bin/Big.dll").touch()
        self.assertEqual(look.beside(big), "bin/Big.dll")
        ventoy = self.file("Ventoy2Disk.exe", HOME / "Games/Four")
        (ventoy.parent / "ventoy").mkdir()
        self.assertEqual(look.beside(ventoy), "ventoy")
        unity = self.file("Ship.exe", HOME / "Games/Two")
        (unity.parent / "Ship_Data").mkdir()
        self.assertEqual(look.beside(unity), "Ship_Data")

    def test_the_next_version_has_the_same_name(self):
        one, two = self.file("x1.exe", product="Good Paint 1.2"), self.file("x2.exe", product="Good-Paint 2.0.1")
        self.assertEqual((look.product(one), look.product(two)), ("goodpaint", "goodpaint"))
        self.assertEqual(look.product(self.file("GoodPaintSetup-3.1-x64.exe")), "goodpaint")
        self.assertEqual(look.product(self.file("setup.exe")), "")
        self.assertNotEqual(look.key(one), look.key(two))
        moved = self.downloads / "renamed.exe"
        key = look.key(one)
        one.rename(moved)
        self.assertEqual(look.key(moved), key)


class TestApps(Base):
    def test_names_from_a_program_are_harmless(self):
        app = self.app()
        app.got_programs([{"name": "Evil\nExec=touch x\n[Desktop Action a]\x1b[31m\u202e" + "x" * 200, "path": "a.lnk", "icon": ""},
                          {"name": "\n", "path": "b.lnk", "icon": ""}, {"name": "Back\\nslash", "path": "c.lnk", "icon": "AAAA"}])
        entries = sorted(apps.MENU.iterdir())
        self.assertEqual(len(entries), 2)
        first = entries[0].read_text().split("\n")
        self.assertEqual([line for line in first if line.startswith(("Exec=", "["))],
                         ["[Desktop Entry]", f"Exec=/usr/bin/valcon-windows start {app.key} 0", "[Desktop Action proton]", f"Exec=/usr/bin/valcon-windows start --with proton {app.key} 0"])
        self.assertIn("TryExec=/usr/bin/valcon-windows", first)
        self.assertIn("Name=Back\\\\nslash", entries[1].read_text())
        app.got_programs([{"name": "Other", "path": "c.lnk", "icon": ""}])
        self.assertEqual(len(list(apps.MENU.iterdir())), 1)
        for bad in ("../x", "", "A" * 24, "a" * 23, "a" * 24 + "/.."):
            with self.assertRaises(Problem):
                apps.App(bad)

    def test_pictures(self):
        made = apps.png(bytes(range(256)) * 256, 128)
        self.assertEqual(made[:8], b"\x89PNG\r\n\x1a\n")
        size = struct.unpack(">I", made[33:37])[0]
        rows = zlib.decompress(made[41:41 + size])
        self.assertEqual((len(rows), rows[0], rows[1:5]), (128 * 513, 0, b"\0\1\2\3"))

    def test_which_folders_a_program_may_see(self):
        for path, may in (("Games/One/a.exe", True), ("Games/a.exe", True), ("Downloads/One/a.exe", True), ("a.exe", False), ("Downloads/a.exe", False),
                          ("Desktop/a.exe", False), ("engagements/acme/a.exe", False), ("Vaults/v/a.exe", False), (".config/x/a.exe", False), ("Games/.x/a.exe", False)):
            self.assertEqual(apps.may_show_folder(HOME / path), may, path)
        self.assertFalse(apps.may_show_folder("/etc/a.exe"))
        (HOME / ".config").mkdir()   # a desktop in German
        (HOME / ".config/user-dirs.dirs").write_text('XDG_DOWNLOAD_DIR="$HOME/Heruntergeladenes"\nXDG_DOCUMENTS_DIR="$HOME/Data/Dokumente"\n'
                                                      f'XDG_MUSIC_DIR="/run/media/{HOME.name}/Disk/Music"\n')
        self.assertFalse(apps.may_show_folder(f"/run/media/{HOME.name}/Disk/Music/a.exe"))
        self.assertTrue(apps.may_show_folder(f"/run/media/{HOME.name}/Disk/Tools/a.exe"))
        for path, may in (("Heruntergeladenes/a.exe", False), ("Heruntergeladenes/One/a.exe", True), ("Data/Dokumente/a.exe", False), ("Data/a.exe", True)):
            self.assertEqual(apps.may_show_folder(HOME / path), may, path)
        (HOME / "engagements/acme").mkdir(parents=True)
        (HOME / "Games").symlink_to(HOME / "engagements/acme")
        self.assertFalse(apps.may_show_folder(HOME / "Games/a.exe"))

    def test_it_learns(self):
        apps.APPS.mkdir(parents=True)
        apps.learn("tool", "Windows 10")
        self.assertEqual(apps.learned(), {})   # that is how everything starts anyway
        apps.learn("tool", "Windows 7")
        apps.learn("", "Windows 7")
        self.assertEqual(apps.learned(), {"tool": "Windows 7"})
        apps.learn("tool", "Windows 10")
        self.assertEqual(apps.learned(), {"tool": "Windows 10"})
        apps.LEARNED.write_text('{"tool": "rm -rf", "x": ["y"]}'.replace('["y"]', '"y"'))
        self.assertEqual(apps.learned(), {})
        apps.LEARNED.write_text("[")
        self.assertEqual(apps.learned(), {})

    def test_wine_or_proton(self):
        for n, (choice, way, learned, expected) in enumerate((("", None, None, None), ("", "Windows 7", "Proton", "Windows 7"), ("", None, "Proton", "Proton"), ("", "Proton", None, "Proton"),
                                               ("Wine", "Proton", "Proton", None), ("Wine", "Windows 7", None, "Windows 7"), ("Proton", "Windows 7", None, "Proton"))):
            with self.subTest(choice=choice, way=way, learned=learned), mock.patch.object(apps, "learned", lambda: {"tool": learned} if learned else {}):
                self.assertEqual(self.app(f"{n:024x}", choice=choice).way("tool", way), expected)
        app = self.app(way="Windows 10", product="tool")
        app.proton = False
        apps.heard(app, {"event": "worked", "way": "Proton"}, "x.exe", None)   # a program can't have itself moved there
        self.assertEqual(app.known["way"], "Windows 10")

    def test_the_main_program_names_the_app(self):
        for product, names, main in (("peazip", ["Add to archive...", "PeaZip"], "PeaZip"), ("scribus", ["Scribus 1.6 (console)", "Scribus 1.6"], "Scribus 1.6"),
                                     ("", ["B", "A"], "B"), ("other", ["B", "A"], "B")):
            app = self.app(product=product, programs=[{"name": name, "path": name} for name in names])
            self.assertEqual(app.name, main)
            app.remove()

    def test_an_app_from_before_is_found_once(self):
        """Its key came from the start of the file only."""
        path = self.file("a.exe")
        app = self.app(look.old_key(path), files=[look.old_key(path)])
        self.assertEqual(apps.of_file(path).key, app.key)
        with mock.patch.object(support, "ready", lambda: HOME):
            self.assertFalse(apps.opens_at_once(path))
            with mock.patch.object(apps, "run", lambda app, order, facts, *more: app.save(**facts)):
                apps.open_file(path)
            self.assertTrue(apps.opens_at_once(path))
        app = apps.App(app.key)
        self.assertEqual(app.known["files"], [look.key(path)])
        long, other = self.downloads / "long.exe", self.downloads / "other.exe"
        long.write_bytes(program(more=bytes(1 << 20)))
        other.write_bytes(long.read_bytes()[:-1] + b"x")
        self.assertNotEqual(look.key(long), look.key(other))

    def test_an_update_goes_into_the_app(self):
        first, second = self.file("a.exe", product="Good Paint 1.0"), self.file("b.exe", product="Good Paint 2.0")
        app = self.app(look.key(first), product="goodpaint", files=[look.key(first)], programs=[{"name": "Good App", "path": "a.lnk"}])
        self.assertEqual(apps.older(second).key, app.key)
        self.assertIsNone(apps.older(first))
        self.assertIsNone(apps.older(self.file("c.exe", product="Another")))
        app.save(files=[look.key(first), look.key(second)])
        self.assertEqual(apps.of_file(second).key, app.key)
        self.assertIsNone(apps.older(second))

    def test_the_last_message_arrives(self):
        """What starts a program may end everything it started, as systemd does, so the message has to be out before."""
        bin = HOME / "bin"
        bin.mkdir()
        (bin / "notify-send").write_text(f"#!/bin/sh\nsleep 1\necho \"$5\" > '{HOME}/told'\n")
        (bin / "notify-send").chmod(0o755)
        code = f"import sys; sys.path.insert(0, {str(pathlib.Path(apps.__file__).parents[1])!r}); from valcon_windows import apps; apps.tell('<b> is ready', '<i>')"
        subprocess.run([sys.executable, "-c", code], env={**os.environ, "PATH": f"{bin}:{os.environ['PATH']}"}, stderr=subprocess.DEVNULL, check=True)
        self.assertEqual((HOME / "told").read_text(), "&lt;i&gt;\n")

    def test_words_from_inside_are_not_believed(self):
        app = self.app(programs=[{"name": "Good App", "path": "a.lnk"}])
        for word in ({"event": "worked", "way": "rm", "program": 0}, {"event": "worked", "way": "Windows 7", "program": 99}, {"event": "programs", "programs": "x"},
                     {"event": "failed", "program": -1, "tried": [], "missing": ["\n<b>" + "x" * 500]}):
            apps.heard(app, word, pathlib.Path("/x"), None)
        self.assertNotIn("way", app.known["programs"][0] if app.known["programs"] else {})
        self.assertLessEqual(len(app.known["missing"]), 60)
        self.assertNotIn("\n", app.known["missing"])


class TestInside(unittest.TestCase):
    def test_the_log(self):
        """Only its end counts, and a part of .NET that Valcon has not is called by its name."""
        ask = "https://aka.ms/dotnet-core-applaunch?framework=Microsoft.{}.App&framework_version=8.0.0&arch=x64&rid=win-x64 "
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(inside, "LOG", pathlib.Path(folder) / "log"):
            for text, lacks in ((ask.format("NETCore"), ("x64", 8, ".NET")), (ask.format("AspNetCore"), ("", 8, "ASP.NET Core")), (ask.format("NETCore") + "x" * 200000, None)):
                inside.LOG.write_text(text)
                self.assertEqual(inside.Starter.lacks_net(None), lacks)

    def test_which_fonts_are_shown(self):
        for name, needless in (("NotoSans-Bold.ttf", False), ("NotoSansCJK-Regular.ttc", False), ("NotoSerifHebrew-Bold.ttf", False), ("Inter-Regular.otf", False),
                               ("NotoColorEmoji.ttf", True), ("NotoSansInscriptionalParthian-Regular.ttf", True)):
            self.assertEqual(seal.needless(name), needless, name)

    def test_saved_files_come_out(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(inside, "HOME", pathlib.Path(folder)), \
                mock.patch.object(inside, "DRIVE", pathlib.Path(folder) / ".wine/drive_c"):
            files, mine = pathlib.Path(folder) / "Files", inside.DRIVE / "users/windows"
            for place in (files, mine / "Pictures/Screenshots", mine / "Music"):
                place.mkdir(parents=True)
            (files / "song.mp3").write_text("mine")
            (mine / "Music/song.mp3").write_text("new")
            (mine / "Music/desktop.ini").touch()
            inside.folders()
            inside.folders()
            self.assertTrue(all((mine / name).readlink() == files for name in ("Documents", "Downloads", "Music", "Pictures", "Videos")))
            self.assertEqual({file.name: file.read_text() for file in files.iterdir()}, {"song.mp3": "mine", "song (2).mp3": "new"})

    def test_icons_and_shortcuts(self):
        names = "C:\\Program Files\\A\\a.exe".encode("utf-16-le")
        link = b"L\0\0\0".ljust(20, b"\0") + struct.pack("<I", 0x40 | 0x80) + bytes(52) + struct.pack("<H", len(names) // 2) + names
        self.assertEqual(inside.target(link), ("", "C:\\Program Files\\A\\a.exe"))
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(inside, "DRIVE", pathlib.Path(folder)):
            path = pathlib.Path(folder) / "program files/a/A.EXE"
            path.parent.mkdir(parents=True)
            path.touch()
            self.assertEqual(inside.on_disk("C:\\Program Files\\A\\a.exe"), path)
            self.assertIsNone(inside.on_disk("C:\\missing\\a.exe"))
            self.assertIsNone(inside.on_disk("D:\\a.exe"))
            shortcut = pathlib.Path(folder) / "x.lnk"
            for opens, document in (("C:\\Program Files\\A\\a.exe", False), ("C:\\Program Files\\A", True), ("C:\\Program Files\\A\\Help.CHM", True),
                                    ("C:\\gone\\a.exe", False)):
                base = opens.encode() + b"\0"
                shortcut.write_bytes(b"L\0\0\0".ljust(20, b"\0") + struct.pack("<I", 2) + bytes(52) + struct.pack("<5I", 28 + len(base), 28, 1, 0, 28) + bytes(8) + base)
                self.assertEqual(inside.target(shortcut.read_bytes())[0], opens)
                self.assertEqual(inside.only_a_document(shortcut), document, opens)
            shortcut.write_bytes(b"L")
            self.assertFalse(inside.only_a_document(shortcut))


    def test_what_single_programs_need(self):
        """By the name of the file, or of the entry in the Start menu, and also when another way is tried."""
        with tempfile.TemporaryDirectory() as folder:
            place, got = pathlib.Path(folder), []
            starter = inside.Starter.__new__(inside.Starter)
            starter.quiet, starter.say = [], lambda **what: None
            starter.attempt = lambda command, more, *rest: got.append(more) or ""
            for name in ("GnuCash.lnk", "MuseScore4.exe", "other.exe"):
                (place / name).touch()
                with mock.patch.object(inside, "LOG", place / "log"), mock.patch.object(inside, "wine"):
                    starter.start({"path": place / name})
            # They were found with Wine's own way to 3D and to letters.
            with mock.patch.object(inside, "LOG", place / "log"), mock.patch.object(inside, "wine"), mock.patch.object(inside, "proton", lambda: True):
                starter.start({"path": place / "GnuCash.lnk"})
        self.assertEqual(got.pop(), {})
        self.assertEqual(got, [{"PANGOCAIRO_BACKEND": "fc"}, *({"QSG_RHI_BACKEND": "opengl", **more} for _version, more in inside.WAYS.values()),
                               *(more for _version, more in inside.WAYS.values())])

    def test_what_is_said_to_single_programs(self):
        """ImageGlass, a setup by Squirrel, and others."""
        with tempfile.TemporaryDirectory() as folder:
            place, got = pathlib.Path(folder), []
            starter = inside.Starter.__new__(inside.Starter)
            starter.quiet, starter.say = [], lambda **what: None
            starter.attempt = lambda command, *rest: got.append(command) or "worked"
            for name, content in (("ImageGlass.lnk", ""), ("systeminformer-3-setup.exe", ""), ("SystemInformer.exe", ""), ("Setup.exe", "%LocalAppData%\\SquirrelTemp")):
                (place / name).write_bytes(b"MZ" + content.encode("utf-16-le"))
                with mock.patch.object(inside, "LOG", place / "log"), mock.patch.object(inside, "wine"):
                    starter.start({"path": place / name})
                    starter.start({"path": place / name, "console": True})
        self.assertEqual([command[command.index(next(word for word in command if folder in word)) + 1:] for command in got[::2]],
                         [["/ShouldUseExplorerSortOrder=false"], ["-install", "-silent"], [], ["--silent"]])
        self.assertTrue(all(folder.replace("/", "\\") in command[-1] for command in got[1::2]))

    def test_a_crash_is_no_success(self):
        """Wine's own window about a crash stays for a while, and a program's helpers can stay for ever. Neither means that it worked."""
        with tempfile.TemporaryDirectory() as folder:
            place = pathlib.Path(folder)
            starter = inside.Starter.__new__(inside.Starter)
            starter.windows, starter.drawn_by_the_processor = set, lambda: False
            crash = "echo 'wine: Unhandled stack overflow at address 1 (thread 2), starting debugger...'"
            with mock.patch.object(inside, "LOG", place / "log"), mock.patch.object(inside, "EARLY", .5), mock.patch.object(inside, "LEFT", .5), \
                    mock.patch.object(inside, "running", set):
                inside.LOG.write_text("")
                ends = [(starter.attempt(["sh", "-c", script], {}, folder, None), starter.crashed) for script in
                        (f"{crash}; sleep 1", "sleep 1", f"{crash}; exit 3", "sleep 1; exit 3", "exit 3", "true")]
                self.assertEqual(ends, [("", True), ("worked", False), ("", True), ("worked", False), ("", False), ("quiet", False)])
                # What an earlier try wrote doesn't count for the next one.
                self.assertEqual((starter.attempt(["sleep", "1"], {}, folder, None), starter.crashed), ("worked", False))
                with mock.patch.object(inside, "LATE", .7):
                    self.assertEqual(starter.attempt(["sh", "-c", f"sleep 1; {crash}"], {}, folder, None), "worked")
                helper = subprocess.Popen(["sleep", "30"])
                with mock.patch.object(inside, "running", mock.Mock(side_effect=[set()] + [{str(helper.pid)}] * 999)):
                    began = time.monotonic()
                    self.assertEqual((starter.attempt(["sh", "-c", crash], {}, folder, None), starter.crashed), ("", True))
                self.assertEqual(helper.wait(5), -9)
                self.assertLess(time.monotonic() - began, 5)
                helper = subprocess.Popen(["sleep", "30"])   # without a crash they are waited for, as before
                with mock.patch.object(inside, "running", mock.Mock(side_effect=[set()] + [{str(helper.pid)}] * 4 + [set()] * 99)):
                    self.assertEqual(starter.attempt(["true"], {}, folder, None), "worked")
                self.assertIsNone(helper.poll())
                helper.kill()
                helper.wait()

    def test_fonts_that_valcon_adds_are_listed(self):
        """Wine leaves a font in its own folder out of the list that newer programs read. Without it, Chromium drew every letter slanted."""
        with tempfile.TemporaryDirectory() as folder:
            place, written = pathlib.Path(folder), []
            (place / "ours.ttf").write_bytes(b"ours")
            (place / "drive/windows/Fonts").mkdir(parents=True)
            (place / "drive/windows/Fonts/theirs.ttf").write_bytes(b"the real one")
            files = {"mine.ttf": (f"../../..{place}/ours.ttf", "Ours"), "theirs.ttf": (f"../../..{place}/ours.ttf", "Ours Bold"),
                     "none.ttf": (f"../../..{place}/missing.ttf", "Missing")}
            with mock.patch.object(inside, "HOME", place), mock.patch.object(inside, "DRIVE", place / "drive"), mock.patch.object(inside, "FONT_FILES", files), \
                    mock.patch.object(inside.keyboard, "noted", lambda *_: ""), \
                    mock.patch.object(inside, "wine", lambda *words: written.append(pathlib.Path(words[-1]).read_text())):
                inside.settings()
            self.assertEqual((place / "drive/windows/Fonts/mine.ttf").read_bytes(), b"ours")
            self.assertEqual((place / "drive/windows/Fonts/theirs.ttf").read_bytes(), b"the real one")
        for key in inside.FONT_LISTS:
            self.assertIn(f'[{key}]\n"Ours (TrueType)"="mine.ttf"\n\n', written[0])
        self.assertNotIn("Ours Bold", written[0])
        self.assertNotIn("Missing", written[0])
        self.assertEqual(len(inside.FONT_LISTS), 2)


class TestDownloads(Base):
    def test_one_that_was_cut_off_goes_away(self):
        code = f"import sys, time; sys.path.insert(0, {str(pathlib.Path(apps.__file__).parents[1])!r}); from valcon_windows import support\n" \
               "with support.fresh() as new: (new / 'part').touch(); print(flush=True); time.sleep(60)"
        support.PLACE.mkdir(parents=True)
        with subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE) as other:
            other.stdout.readline()
            support.tidy()   # it is still in use
            self.assertEqual(len(list(support.PLACE.glob("new-*/part"))), 1)
            other.kill()
        self.assertEqual(len(list(support.PLACE.glob("new-*/part"))), 1)
        with mock.patch.object(support, "download", side_effect=support.Problem("cut off")), self.assertRaises(support.Problem):
            support.add_proton()
        self.assertEqual([path.name for path in support.PLACE.iterdir()], ["proton.lock"])


class TestNet(Base):
    def test_which_version(self):
        for kind, wanted, versions in (("x64", 3, [8]), ("x64", 8, [8]), ("x86", 9, [8, 10]), ("x64", 11, []), ("arm64", 8, [])):
            self.assertEqual(support.net_missing(kind, wanted), versions)

    def test_its_parts_land_where_programs_look(self):
        def package(url, checksum, target):
            self.assertIn(checksum, support.NET["x86", 8].values())
            self.assertRegex(url, r"^https://api\.nuget\.org/v3-flatcontainer/microsoft\.(netcore|windowsdesktop)\.app\.runtime\.win-x86/")
            with zipfile.ZipFile(target, "w") as archive:
                for name in ("runtimes/win-x86/lib/net8.0/A.dll", "runtimes/win-x86/native/hostfxr.dll", "LICENSE.TXT", "runtimes/win-x86/lib/../../../../evil"):
                    archive.writestr(name, "x")
        with mock.patch.object(support, "download", package):
            support.add_net("x86", 8)
        found = {str(path.relative_to(support.net() / "x86")) for path in (support.net() / "x86").rglob("*") if path.is_file()}
        version = support.NET_VERSIONS[8]
        self.assertEqual(found, {f"host/fxr/{version}/hostfxr.dll"} | {f"shared/{name}/{version}/{file}" for name in support.NET_PARTS.values() for file in ("A.dll", "evil")})
        self.assertEqual([path.name for path in support.PLACE.iterdir()], ["dotnet"])
        self.assertEqual(support.net_missing("x86", 9), [10])


@unittest.skipIf(subprocess.run(["bwrap", "--unshare-user", "--unshare-all", "--ro-bind", "/", "/", "true"], capture_output=True).returncode, "needs bubblewrap")
class TestSeal(Base):
    @classmethod
    def setUpClass(cls):
        try:
            subprocess.run(["true"], preexec_fn=seal.close_sockets_and_keys, check=True)
        except subprocess.SubprocessError:
            raise unittest.SkipTest("needs Linux 6.12") from None

    def setUp(self):
        super().setUp()
        base = support.PLACE / f"support-{support.VERSION}"
        (base / "wine/bin").mkdir(parents=True)
        (base / "home/.wine/drive_c").mkdir(parents=True)
        (HOME / "engagements/acme").mkdir(parents=True)
        self.bus = HOME / "bus"
        with (base / "wine/bin/wine").open("w") as file:
            file.write(WINE.replace("REAL_HOME", home.name).replace("BUS", str(self.bus)))
        (base / "wine/bin/wineserver").write_text("#!/bin/sh\n")
        for name in ("wine", "wineserver"):
            (base / "wine/bin" / name).chmod(0o755)
        if not pathlib.Path(seal.INSIDE[2]).exists():
            self.skipTest("needs Valcon's files in /usr/lib")

    @staticmethod
    def add_proton():
        """The play Wine again, in the form that Proton has."""
        shutil.copytree(support.ready(), base := support.PLACE / f"proton-{support.PROTON_VERSION}")
        (base / "wine/lib/wine/i386-unix").mkdir(parents=True)

    def test_proton_when_wine_fails(self):
        path = self.file("onlyproton.exe", product="Good Tool 1.0", subsystem=3)
        with mock.patch.object(support, "add_proton") as get:   # it is large, so the user is asked
            with mock.patch.object(apps, "with_proton", return_value=False) as ask:
                apps.open_file(path)
            ask.assert_called_once()
            get.assert_not_called()
            app = apps.of_file(path)
            self.assertEqual((app.known["proton"], app.home.exists(), apps.apps()), (True, False, []))
            with mock.patch.object(apps, "with_proton", return_value=True):
                get.side_effect = self.add_proton
                apps.open_file(path)
            get.assert_called_once()
        self.assertEqual((apps.FILES / "proton").read_text(), "wow64 /wine/lib/vkd3d:/wine/lib/wine windows")
        self.assertEqual((apps.of_file(path).known["way"], apps.learned()), ("Proton", {"goodtool": "Proton"}))
        self.told.clear()
        apps.open_file(self.file("next onlyproton.exe", product="Good Tool 2.0", subsystem=3))   # the next version starts right
        self.assertEqual(self.told, [])
        # By itself, now that Proton is here.
        apps.open_file(other := self.file("other onlyproton.exe", product="Other 1.0", subsystem=3))
        self.assertEqual(([title for title, *_ in self.told], apps.of_file(other).known["way"]), (["Trying Other 1.0 with Proton"], "Proton"))
        # Nor does Proton run everything.
        self.told.clear()
        apps.open_file(self.file("quiet.exe"))
        self.assertEqual([title for title, *_ in self.told], ["Trying quiet with Proton", "quiet closed again"])
        apps.remove_all()
        self.assertFalse(support.PLACE.exists())

    def test_the_user_chooses_proton(self):
        self.add_proton()
        path = self.file("onlyproton.exe", product="Good Tool 1.0", subsystem=3)
        apps.open_file(path, choice="proton")
        app = apps.of_file(path)
        self.assertEqual((app.known["choice"], app.proton_next(), list(app.offers()), apps.learned()), ("Proton", True, ["wine", "best"], {}))
        entry = app.entry(0).read_text()
        self.assertIn(f"\nActions=wine;best;\n\n[Desktop Action wine]\nName=Open with Wine from now on\nExec=/usr/bin/valcon-windows start --with wine {app.key} 0\n", entry)
        apps.choose(app.key, "wine")
        self.told.clear()
        apps.start(app.key, 0)
        self.assertEqual([title for title, *_ in self.told], ["Good Tool 1.0 did not start"])   # and it is not tried with Proton against the user's word
        apps.choose(app.key, "best")   # only the user had chosen Proton, so Valcon begins with Wine again, and finds out by itself
        app = apps.of_file(path)
        self.assertEqual((app.proton_next(), list(app.offers())), (False, ["proton"]))
        apps.start(app.key, 0)
        self.assertEqual((apps.App(app.key).proton_next(), apps.learned()), (True, {"goodtool": "Proton"}))
        for word, proton in (("wine", False), ("best", True)):   # what Valcon found stays, whatever the user tries
            apps.choose(app.key, word)
            self.assertEqual(apps.App(app.key).proton_next(), proton)
        # A program that runs in Wine goes back to it.
        apps.open_file(easy := self.file("easy.exe", product="Easy 1.0", subsystem=3), choice="proton")
        apps.choose((app := apps.of_file(easy)).key, "best")
        self.assertEqual((apps.App(app.key).proton_next(), "easy" in apps.learned()), (False, False))

    def test_while_proton_is_fetched(self):
        path, seen = self.file("onlyproton.exe", product="Good Tool 1.0", subsystem=3), []

        def fetch():
            key = apps.of_file(path).key
            for job in (lambda: apps.open_file(path), lambda: apps.choose(key, "wine"), lambda: apps.App(key).remove(), apps.remove_all):
                try:
                    job()
                except apps.Problem as error:
                    seen.append(str(error))
            self.add_proton()
        app = self.app(look.key(path), files=[look.key(path)], alone=True)
        with mock.patch.object(support, "add_proton", fetch):
            apps.open_file(path, choice="proton")
        self.assertEqual(seen, ["Proton is still being downloaded for file, which opens when it is here."] * 3 + ["file is open. Close it first."])
        self.assertEqual((apps.App(app.key).known["choice"], apps.App(app.key).known["worked"]), ("Proton", True))
        apps.choose(app.key, "wine")   # and afterwards it is free again

    def test_open_and_another_choice(self):
        app = self.app(key := look.key(path := self.file("a.exe")), files=[key])
        with mock.patch.object(apps, "ask", return_value=True), mock.patch.object(support, "ready", lambda: HOME):
            with self.assertRaisesRegex(apps.Problem, "is open. Close it first"):
                apps.open_file(path, choice="proton")
            self.assertEqual(apps.open_file(path), 0)
        self.assertNotIn("choice", apps.App(app.key).known)

    def test_a_program_that_attacks(self):
        listeners = []
        for name in ("\0valcon-test", str(self.bus)):
            listeners.append(socket.socket(socket.AF_UNIX))
            listeners[-1].bind(name)
            listeners[-1].listen()
            self.addCleanup(listeners[-1].close)
        path = self.file("attack.exe", HOME / "Games/One")
        (path.parent / "neighbor.txt").write_text("mine")
        os.environ["SECRET"] = "x"
        for with_folder in (False, True):
            with self.subTest(with_folder=with_folder):
                apps.open_file(path, with_folder)
                said = json.loads((apps.FILES / "said.json").read_text())
                self.assertNotIn("SECRET", said.pop("environment"))
                self.assertEqual((said.pop("shared"), said.pop("processes")), ("1", "True"))
                self.assertEqual(said.pop("run"), "['valcon']")   # only the way to ask for a web page
                self.assertEqual(said.pop("beside"), "'mine'" if with_folder else "stopped")
                said.pop("change")   # its own copy, see below
                said.pop("own file") if with_folder else None   # it writes into its own copy
                self.assertEqual(set(said.values()), {"stopped"}, said)
                self.assertEqual((path.parent / "neighbor.txt").read_text(), "mine")
                self.assertEqual(path.read_bytes(), program(more=b"attack.exe"))
                self.assertEqual(sorted(entry.name for entry in path.parent.iterdir()), ["attack.exe", "neighbor.txt"])

    def test_it_finds_the_way_and_keeps_it(self):
        path = self.file("only7.exe", product="Tool 1.0", subsystem=3)
        apps.open_file(path)
        self.assertEqual(apps.of_file(path).known["way"], "Windows 7")
        self.assertEqual(apps.learned(), {"tool": "Windows 7"})
        self.assertTrue(apps.opens_at_once(path))
        self.assertEqual(self.told, [])
        # The next version of it starts right.
        orders = []
        with mock.patch.object(apps, "run", lambda app, order, *more: orders.append(order)):
            apps.open_file(self.file("next only7.exe", product="Tool 2.0"))
        self.assertEqual(orders[0]["way"], "Windows 7")

    def test_a_program_that_fails(self):
        path = self.file("lonely.exe")
        apps.open_file(path)
        self.assertIn("help.dll", self.told[0][1])
        self.assertEqual(apps.of_file(path).known["missing"], "help.dll")
        self.assertFalse(apps.of_file(path).home.exists())   # it takes no room
        self.assertFalse(apps.opens_at_once(path))
        self.assertEqual(apps.apps(), [])

    def test_a_program_that_needs_net(self):
        path = self.file("made for 8.exe", subsystem=3)
        with mock.patch.object(support, "add_net", side_effect=Problem("The download was cut off.")) as get:
            apps.open_file(path)
        get.assert_called_once_with("x64", 8)
        self.assertEqual([title for title, *_ in self.told], ["Getting .NET for made for 8", ".NET could not be fetched", "made for 8 did not start"])
        self.assertEqual(apps.of_file(path).known["missing"], ".NET 8")
        self.told.clear()
        got = []

        def add(kind, version):
            got.append(version)
            (support.net() / kind / "host/fxr" / support.NET_VERSIONS[version]).mkdir(parents=True)
        with mock.patch.object(support, "add_net", add):
            apps.open_file(path)
            self.assertEqual((got, len(self.told)), ([8], 1))
            apps.open_file(path)   # it is here now
            apps.open_file(self.file("made for 9.exe", subsystem=3))
        self.assertEqual((got, len(self.told)), ([8, 10], 2))
        self.assertEqual(apps.of_file(path).known["way"], "Windows 10")

    def test_a_program_without_an_installer(self):
        """It gets its place in the Start menu too, as long as its file stays the same."""
        path = self.file("saves.exe", HOME / "Games/One", product="Good Paint 1.0")
        apps.open_file(path)
        app = apps.of_file(path)
        self.assertEqual(self.told[0][0], "Good Paint 1.0 closed again")   # the play Wine shows no window
        self.assertEqual((sorted(file.name for file in apps.FILES.iterdir()), apps.apps()), (["Trip", "picture.png"], []))
        self.assertTrue((apps.FILES / "Trip/day 1/photo.png").exists())
        app = apps.App(app.key)
        app.save(worked=True, file=str(path))
        app.show()
        self.assertIn("Name=Good Paint 1.0\n", app.entry(0).read_text())
        apps.start(app.key, 0)
        path.write_bytes(path.read_bytes() + b"x")
        with self.assertRaisesRegex(Problem, "replaced"):
            apps.start(app.key, 0)
        path.unlink()
        with self.assertRaisesRegex(Problem, "not here any more"):
            apps.start(app.key, 0)

    def test_an_exchanged_file(self):
        path = self.file("x.exe")
        key = look.key(path)
        path.write_bytes(path.read_bytes() + b"x")
        with self.assertRaisesRegex(Problem, "has changed"):
            apps.open_file(path, key=key)

    def test_one_that_closes_at_once(self):
        apps.open_file(self.file("quiet.exe"))
        self.assertEqual([title for title, *_ in self.told], ["quiet closed again"])
        self.assertEqual(apps.apps(), [])

    def test_a_crash_is_tried_once_more(self):
        path = self.file("crash setup.exe")
        apps.open_file(path)
        self.assertEqual((apps.of_file(path).known["way"], apps.learned()), ("Windows 10", {}))

    def test_the_guard(self):
        """Folders without end don't stop it, and everybody hears of a trap, whoever finds it."""
        folder, private, heard = HOME / "shared", HOME / "private", []
        folder.mkdir()

        def soon(what, expected):
            end = time.monotonic() + 10
            while what() != expected and time.monotonic() < end:
                time.sleep(.05)
            self.assertEqual(what(), expected)
        guards = [guard.Guard(folder, private, lambda n=n: heard.append(n)) for n in range(3)]
        (folder / "tool.exe").write_text("MZ")
        (folder / "tool.exe").chmod(0o755)
        soon(lambda: (folder / "tool.exe").stat().st_mode & 0o777, 0o644)
        at = os.open(folder, os.O_RDONLY)
        for _ in range(1100):
            os.mkdir("d", dir_fd=at)
            next, _old = os.open("d", os.O_RDONLY, dir_fd=at), os.close(at)
            at = next
        os.close(at)
        time.sleep(.5)
        self.assertEqual(heard, [])
        deep = folder.joinpath(*"d" * 1100) / "deep.desktop"
        deep.write_text("[Desktop Entry]")
        deep.chmod(0o755)
        soon(lambda: (deep.stat().st_mode & 0o777, sorted(heard)), (0o644, [0, 1, 2]))
        late = folder / "late.desktop"
        late.write_text("[Desktop Entry]")
        late.chmod(0o755)
        soon(lambda: (late.stat().st_mode & 0o777, sorted(heard)), (0o644, [0, 1, 2]))
        for one in guards:
            one.close()
        guards = guard.Guard(folder, private, lambda: heard.append("again"))   # the next start works, and is not blamed
        time.sleep(.2)
        guards.close()
        self.assertEqual(sorted(heard), [0, 1, 2])

    def test_the_guard_and_folders_without_rights(self):
        folder, private, heard = HOME / "shared", HOME / "private", []
        for mode in (0, 0o100, 0o200, 0o300, 0o400, 0o444, 0o600):
            inner = folder / oct(mode) / "inner"
            inner.mkdir(parents=True)
            for place in (inner, inner.parent):
                (place / "x.desktop").write_text("[Desktop Entry]")
                (place / "x.desktop").chmod(0o755)
                place.chmod(mode)
        shut = folder / "links"   # nothing can be deleted in it
        shut.mkdir()
        (shut / "out").symlink_to(private)
        shut.chmod(0o500)
        folder.chmod(0)
        one = guard.Guard(folder, private, lambda: heard.append(1))
        try:
            files = list(folder.rglob("x.desktop"))
            self.assertEqual((len(files), {file.stat().st_mode & 0o777 for file in files}), (14, {0o644}))
            self.assertEqual((os.path.lexists(shut / "out"), heard), (False, []))
            later = files[0].parent
            files[0].chmod(0o755)
            later.chmod(0o300)
            end = time.monotonic() + 10
            while not heard and time.monotonic() < end:
                time.sleep(.05)
            self.assertEqual((heard, files[0].stat().st_mode & 0o777), ([1], 0o644))
        finally:
            one.close()
            subprocess.run(["chmod", "-R", "u+rwX", str(folder)], check=True)   # for whoever tidies up

    def test_the_guard_and_very_deep_folders(self):
        """Linux opens no name of more than 4096 signs, but two links can lead there."""
        folder, private = HOME / "shared", HOME / "private"
        folder.mkdir()
        at, name = os.open(folder, os.O_RDONLY), "d" * 200
        for _ in range(40):
            os.mkdir(name, dir_fd=at)
            inner, _old = os.open(name, os.O_RDONLY, dir_fd=at), os.close(at)
            at = inner
        file = os.open("x.desktop", os.O_WRONLY | os.O_CREAT, 0o755, dir_fd=at)
        os.write(file, b"[Desktop Entry]")
        os.fchmod(file, 0o755)
        os.symlink(private / "not-there-yet", "link", dir_fd=at)
        guard.Guard(folder, private, None).close()
        self.assertNotIn("link", os.listdir(at))
        self.assertEqual(os.fstat(file).st_mode & 0o777, 0o644)
        os.close(file), os.close(at)

    def test_the_guard_follows_no_link(self):
        """Even if the shared folder itself becomes one."""
        folder, private, mine, heard = HOME / "shared", HOME / "private", self.file("mine", HOME / "bin"), []
        folder.mkdir()
        mine.chmod(0o755)
        one = guard.Guard(folder, private, lambda: heard.append(1))
        folder.rename(HOME / "gone")
        folder.symlink_to(HOME / "bin")
        end = time.monotonic() + 10
        while not heard and time.monotonic() < end:
            time.sleep(.05)
        one.close()
        self.assertEqual((heard, mine.stat().st_mode & 0o777), ([1], 0o755))

    def test_a_shared_folder_on_another_disk(self):
        disk = HOME / "disk"
        disk.mkdir()
        apps.FILES.symlink_to(disk)
        apps.open_file(self.file("tool.exe"))
        self.assertEqual((disk / "tool.exe").stat().st_mode & 0o777, 0o644)

    def test_fonts_with_the_same_name(self):
        folder = HOME / "fonts"
        for name in ("one/A.ttf", "two/A.ttf", "two/B.otf"):
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).touch()
        with mock.patch.object(seal, "FONTS", str(folder)):
            links = [word for before, word in zip(seal.fonts(), seal.fonts()[1:]) if before == "--symlink"]
        self.assertEqual(links, ["/fonts/one/A.ttf", "/fonts/two/B.otf"])

    def test_what_it_saves_can_not_run(self):
        apps.FILES.mkdir()
        mine = self.file("mine", HOME / "bin")
        mine.chmod(0o755)
        (apps.FILES / "to mine").symlink_to(mine)
        (apps.FILES / "folder").symlink_to(HOME / "bin")
        apps.open_file(self.file("tool.exe"))
        self.assertEqual((apps.FILES / "tool.exe").stat().st_mode & 0o777, 0o644)
        self.assertNotIn("was closed", str(self.told))
        apps.open_file(self.file("trap.exe"))
        self.assertIn("trap was closed", [title for title, _text in self.told])
        self.assertFalse((apps.FILES / "late").exists())
        self.assertEqual((apps.FILES / "sub/letter.pdf.desktop").stat().st_mode & 0o777, 0o644)
        self.assertEqual(mine.stat().st_mode & 0o777, 0o755)
        apps.open_file(self.file("links.exe"))
        left = {path.name for path in apps.FILES.iterdir() if path.is_symlink()}
        self.assertLessEqual(left, {"to mine", "folder", "good"})
        self.assertLessEqual({"to mine", "folder"}, left)

    def test_without_landlock(self):
        with mock.patch.object(seal, "close_sockets_and_keys", side_effect=OSError(38, "Landlock")), self.assertRaisesRegex(Problem, "6.12"):
            apps.open_file(self.file("x.exe"))

    def test_web_pages_and_fonts(self):
        opened = HOME / "opened"
        bin = HOME / "bin"
        bin.mkdir()
        (bin / "xdg-open").write_text(f"#!/bin/sh\necho \"$1\" >> {opened}\n")
        (bin / "xdg-open").chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": f"{bin}:{os.environ['PATH']}"}):
            apps.open_file(self.file("link.exe"))
        time.sleep(.5)
        links = opened.read_text().splitlines()
        self.assertEqual(set(links), {"https://example.com/a?b=1"})
        self.assertLess(len(links), 10)   # only one a second
        self.assertNotIn("NotoSansCuneiform-Regular.ttf", (apps.FILES / "fonts").read_text())

    def test_a_portable_program(self):
        path = self.file("good portable.exe")
        apps.open_file(path)
        app = apps.of_file(path)
        self.assertEqual([p["name"] for p in app.known["programs"]], ["Good"])
        apps.start(app.key, 0)
        self.assertEqual(app.known["programs"][0]["path"], "../../open/Good Portable/Good.exe")

    def test_an_installer(self):
        path = self.file("good setup.exe", product="Good Paint 1.0")
        apps.open_file(path)
        app = apps.of_file(path)
        self.assertEqual([p["name"] for p in app.known["programs"]], ["Evil Exec=touch x [Desktop Action a]", "Good App"])
        self.assertEqual(len(self.told), 1)
        self.assertFalse(apps.opens_at_once(path))   # it did its work
        later = self.file("later.exe", product="Good Paint 2.0")
        apps.open_file(later, into=app.key)
        self.assertEqual([a.key for a in apps.apps()], [app.key])
        self.assertEqual(apps.of_file(later).key, app.key)
        apps.start(app.key, 1)
        self.assertEqual(self.told[-1][0], "Good App closed again")   # the play Wine shows no window
        (apps.FILES / "mine.txt").write_text("mine")
        apps.App(app.key).remove()
        self.assertEqual((list(apps.MENU.iterdir()), list(apps.APPS.iterdir())), ([], []))
        apps.remove_all()
        self.assertFalse(support.PLACE.exists())
        self.assertEqual((apps.FILES / "mine.txt").read_text(), "mine")

    def test_two_starts_and_a_removal(self):
        path = self.file("slow.exe")
        first = threading.Thread(target=apps.open_file, args=(path,))
        first.start()
        end = time.monotonic() + 20
        while not apps.door(apps.of_file(path)).exists() and time.monotonic() < end:
            time.sleep(.05)
        began = time.monotonic()
        self.assertEqual(apps.open_file(path), 0)   # handed over to the one that runs
        self.assertLess(time.monotonic() - began, 3)
        other = self.downloads / "renamed.exe"
        other.write_bytes(path.read_bytes())
        with self.assertRaises(Problem):
            apps.open_file(other)
        with self.assertRaisesRegex(Problem, "Close it first"):   # there may be unsaved work in it
            apps.App(apps.look.key(path)).remove()
        with self.assertRaisesRegex(Problem, "Close it first"):
            apps.remove_all()
        self.assertTrue(apps.ask(apps.App(apps.look.key(path)), "stop"))
        first.join(20)
        apps.App(apps.look.key(path)).remove()
        self.assertFalse(first.is_alive())
        self.assertFalse(apps.of_file(path).place.exists())

    def test_a_folder_that_no_program_may_see(self):
        with self.assertRaises(Problem):
            apps.open_file(self.file("attack.exe"), True)
        with self.assertRaises(Problem):
            apps.open_file(self.file("x.exe", HOME / "engagements/acme"), True)


if __name__ == "__main__":
    unittest.main()
