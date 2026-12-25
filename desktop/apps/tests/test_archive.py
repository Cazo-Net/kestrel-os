#!/usr/bin/env python3
"""Tests of what unpacks an archive for the hub: python3 test_archive.py. Needs bubblewrap, 7zip, unar, and Valcon's own unar in /usr/local/bin.

The archives are made here. Some are as a careless or a hostile person would make them.
"""
import binascii
import io
import json
import os
import pathlib
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))

from valcon_store import archive

HOME = pathlib.Path(home.name)
GAME = {"Good Game/bin/game.exe": b"MZ" + b"g" * 300_000, "Good Game/data/level 1.dat": os.urandom(200_000), "Good Game/readme.txt": b"hello\n"}


def zipped(path, files, modes=()):
    """A .zip with these files. modes: what an archive from Unix says about them, which can be a link or a pipe too."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as new:
        for name, data in files.items():
            about = zipfile.ZipInfo("x")
            about.filename, about.create_system, about.external_attr = name, 3, dict(modes).get(name, 0o100644) << 16
            new.writestr(about, data)
    return path


def seven(path, files, *words):
    """The same with 7-Zip, by the ending of the name: .7z or .zip."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as place:
        for name, data in files.items():
            (pathlib.Path(place) / name).parent.mkdir(parents=True, exist_ok=True)
            (pathlib.Path(place) / name).write_bytes(data)
        subprocess.run(["7z", "a", "-bd", "-mx=1", *words, str(path), "."], cwd=place, check=True, stdout=subprocess.DEVNULL)
    return path


def rar(name, data, volumes=1):
    """The bytes of a .rar with one file that is not compressed, in so many parts. Nothing free makes these, so they are put together here."""
    def block(kind, flags, rest, packed=b""):
        head = struct.pack("<BHH", kind, flags, 7 + len(rest)) + rest
        return struct.pack("<H", binascii.crc32(head) & 0xFFFF) + head + packed
    made, size = [], -(-len(data) // volumes)
    for n in range(volumes):
        piece, last = data[n * size:(n + 1) * size], n == volumes - 1
        about = struct.pack("<IIBIIBBHI", len(piece), len(data), 2, binascii.crc32(data if last else piece), 0x5A21A000, 20, 0x30, len(name), 0x20) + name
        made.append(b"Rar!\x1a\x07\0" + block(0x73, 0x11 | (0x100 if not n else 0) if volumes > 1 else 0, bytes(6))
                    + block(0x74, 0x8000 | (1 if n else 0) | (0 if last else 2), about, piece) + block(0x7B, 0x4000 | (0 if last else 1), b""))
    return made


def held(folder):
    """All that is in a folder: {name: content of a file, or what else it is}."""
    found = {}
    for place, folders, files in os.walk(folder):
        for name in (*folders, *files):
            path = pathlib.Path(place, name)
            mode = path.lstat().st_mode
            found[str(path.relative_to(folder))] = path.read_bytes() if stat.S_ISREG(mode) else "folder" if stat.S_ISDIR(mode) else "other"
    return found


def files_of(folder):
    return {name: what for name, what in held(folder).items() if what != "folder"}


class TestArchive(unittest.TestCase):
    def setUp(self):
        self.place = pathlib.Path(tempfile.mkdtemp(dir=HOME, prefix="Games "))
        self.addCleanup(shutil.rmtree, self.place, True)
        stand_in = mock.patch.object(archive, "home_folder", lambda kind: {"DOWNLOAD": HOME / "Downloads"}[kind])
        stand_in.start()
        self.addCleanup(stand_in.stop)

    def run_it(self, path):
        """What the helper says about this archive, as the store hears it: how far it was, and its answer."""
        with mock.patch.object(archive.signal, "signal"), mock.patch("sys.stdout", io.StringIO()) as said:
            code = archive.main([str(path)])
        *steps, answer = map(json.loads, said.getvalue().splitlines())
        self.assertEqual(code, 0 if answer.get("done") else 1)
        self.assertTrue(all(set(step) == {"percent"} and 0 < step["percent"] < 100 for step in steps), steps)
        return answer

    def refused(self, path, title, words=""):
        """The helper can't unpack it, says why, and leaves nothing behind."""
        before = held(path.parent)
        answer = self.run_it(path)
        self.assertEqual((answer.get("title"), held(path.parent)), (title, before))
        self.assertIn(words, answer["error"])

    def test_what_is_one(self):
        good = zipped(self.place / "Good.ZIP", GAME)
        self.assertTrue(archive.is_one(good))
        for name, data in {"letter.docx": good.read_bytes(), "page.zip": b"<html>Not found", "empty.zip": b"", "part.7z.001": b"7z\xbc\xaf\x27\x1c", "x.rar": b"PK\3\4"}.items():
            (self.place / name).write_bytes(data)
            self.assertFalse(archive.is_one(self.place / name), name)
        os.mkfifo(self.place / "pipe.zip")
        self.assertFalse(archive.is_one(self.place / "pipe.zip") or archive.is_one(self.place) or archive.is_one("/nowhere/x.zip"))

    def test_all_kinds(self):
        """Each kind comes out whole in a folder beside it. Picked once more it is there already, and a newer archive of that name gets a folder of its own."""
        large = os.urandom(150_000)
        kinds = {"Good Game 1.2.zip": lambda path: zipped(path, GAME), "Good Game.7z": lambda path: seven(path, GAME),
                 "Shooter.rar": lambda path: path.write_bytes(rar(b"Shooter\\shooter.exe", large)[0])}
        for name, make in kinds.items():
            with self.subTest(name):
                path = self.place / name
                make(path)
                answer = self.run_it(path)
                folder = self.place / path.stem
                self.assertEqual(answer, {"done": True, "folder": str(folder), "new": True})
                self.assertEqual(files_of(folder), {"Shooter/shooter.exe": large} if path.suffix == ".rar" else GAME)
                self.assertEqual(self.run_it(path), {"done": True, "folder": str(folder), "new": False})
                shutil.rmtree(folder)   # the user has deleted it: then it is made again
                self.assertEqual(self.run_it(path)["new"], True)
                make(path)
                os.utime(path, (10**9, 10**9))
                self.assertEqual(self.run_it(path), {"done": True, "folder": f"{folder} 2", "new": True})
                self.assertEqual(self.run_it(path), {"done": True, "folder": f"{folder} 2", "new": False})
        self.assertFalse([name for name in os.listdir(self.place) if name.startswith(".")])

    def test_a_rar_in_parts(self):
        """Whichever part is picked. Without one of them it can't be unpacked."""
        data = os.urandom(400_000)
        for names in ([f"Big.Game.part{n}.rar" for n in (1, 2, 3)], ["Big.Game.rar", "Big.Game.r00", "Big.Game.r01"]):
            place = self.place / names[0]
            place.mkdir()
            for name, part in zip(names, rar(b"game.exe", data, 3)):
                (place / name).write_bytes(part)
            for name in ("Big.Game.part1.rar.txt", "Big Game.part4.rar", "Other.part2.rar", "Big.Game.r0"):   # which don't belong to it
                (place / name).write_bytes(b"x")
            for name in names if "part" in names[0] else names[:1]:
                with self.subTest(name):
                    self.assertEqual(self.run_it(place / name), {"done": True, "folder": str(place / "Big.Game"), "new": name == names[0]})
            self.assertEqual(files_of(place / "Big.Game"), {"game.exe": data})
            shutil.rmtree(place / "Big.Game")
            (place / names[1]).unlink()
            self.refused(place / names[0], "It can't be unpacked", "a part of it is missing")

    def test_names(self):
        """Names from Windows and in other alphabets come out as they were meant, and the folder's own name is a plain one."""
        name = "ゲーム\\戦闘.exe".encode("cp932").replace(b"\\", b"/")
        path = zipped(self.place / "x.zip", {"a" * len(name): b"MZ", "back/slash.txt": b"b"})
        path.write_bytes(path.read_bytes().replace(b"a" * len(name), name).replace(b"back/slash", b"back\\slash"))
        self.assertEqual(files_of(self.run_it(path)["folder"]), {"ゲーム/戦闘.exe": b"MZ", "back/slash.txt": b"b"})
        for name, called in {" .Hidden \x1b[31m\u202egame.zip": "Hidden [31m game", "-rf.zip": "-rf", "....zip": "Program", "Ünï “x” %s $(id).zip": "Ünï “x” %s $(id)"}.items():
            with self.subTest(name):
                self.assertEqual(self.run_it(zipped(self.place / name, {"-o/x.exe": b"MZ"})), {"done": True, "folder": str(self.place / called), "new": True})

    def test_an_archive_that_means_harm(self):
        """Links, pipes, ways out of the folder, files that run as somebody else, folders that nobody can open, and two files with one name."""
        secret = self.place / "secret.txt"
        secret.write_text("mine")
        files = {"game.exe": b"MZ", "link": str(secret).encode(), "out": str(self.place).encode(), "out/through.txt": b"x", "../up.txt": b"x", "/tmp/whole.txt": b"x",
                 f"{self.place}/whole.txt": b"x", "root": b"x", "closed/": b"", "closed/in.txt": b"in", "pipe": b"", "new\nline\x1b[31m.txt": b"x", "Same.txt": b"1"}
        modes = {"link": 0o120777, "out": 0o120777, "root": 0o104755, "closed/": 0o040000, "closed/in.txt": 0o100000, "pipe": 0o010644, "game.exe": 0o100755}
        for tools in archive.TOOLS[".zip"]:
            path = zipped(self.place / f"Bad {tools[0]}.zip", files, modes.items())
            with self.subTest(tools[0]), mock.patch.dict(archive.TOOLS, {".zip": (tools,)}):
                before = set(os.listdir(self.place))
                answer = self.run_it(path)
                left = set(os.listdir(self.place)) - before
                if not answer.get("done"):   # one tool may refuse all of it
                    self.assertEqual(left, set())
                    continue
                folder = pathlib.Path(answer["folder"])
                self.assertEqual((left, secret.read_text()), ({folder.name}, "mine"))
                inside = held(folder)
                self.assertNotIn("other", inside.values())
                self.assertEqual(inside["game.exe"], b"MZ")
                self.assertEqual({oct(stat.S_IMODE((folder / name).lstat().st_mode)) for name, what in inside.items() if what == "folder"}, {"0o755"})
                self.assertEqual({oct(stat.S_IMODE((folder / name).lstat().st_mode)) for name, what in inside.items() if what != "folder"}, {"0o644"})
        self.assertFalse(os.path.exists("/tmp/whole.txt"))

    def test_what_a_tool_can_reach(self):
        """A tool that an archive has taken over: it sees nothing of the user's, reaches no network, and nothing of it is left when it has ended."""
        path = zipped(self.place / "x.zip", {"x.exe": b"MZ"})
        script = f"""ls -A {HOME} /run /home >> seen 2>&1; env | grep -c . > names; ls /sys/class/net 2>/dev/null | grep -v lo >> seen; echo x >> /in/a.zip; ls /in >> files
                     ln -s {HOME} way; mkfifo pipe; (while :; do echo x; done) > late & setsid sh -c 'while :; do echo x; done' > later & sleep .3; chmod 0 .; exit 0"""
        with mock.patch.dict(archive.TOOLS, {".zip": (["sh", "-c", script],)}):
            folder = pathlib.Path(self.run_it(path)["folder"])
        size = [(folder / name).stat().st_size for name in ("late", "later")]
        time.sleep(.3)
        self.assertEqual([(folder / name).stat().st_size for name in ("late", "later")], size)
        self.assertEqual(sorted(os.listdir(folder)), ["files", "late", "later", "names", "seen"])
        self.assertEqual((folder / "files").read_text(), "a.zip\n")
        self.assertNotIn(self.place.name, (folder / "seen").read_text())
        self.assertEqual(zipfile.ZipFile(path).read("x.exe"), b"MZ")

    def test_passwords(self):
        for path in (seven(self.place / "a.zip", GAME, "-psecret"), seven(self.place / "b.7z", GAME, "-psecret"), seven(self.place / "c.7z", GAME, "-psecret", "-mhe=on")):
            with self.subTest(path.name):
                self.refused(path, "It is locked with a password", "choose its folder here")

    def test_no_program(self):
        self.refused(zipped(self.place / "photos.zip", {"a.jpg": b"x", "exe": b"x", "game.exe.txt": b"x"}), "No program in this archive", ".exe or .msi")

    def test_damaged(self):
        for path, last in ((zipped(self.place / "a.zip", GAME), 0.7), (seven(self.place / "b.7z", GAME), 0.99)):   # a .zip can lack its end and still be whole
            data = path.read_bytes()
            for size in (int(len(data) * last), len(data) // 2, 40):
                with self.subTest(path.name, size=size):
                    path.write_bytes(data[:size])
                    self.refused(path, "It can't be unpacked", "Download it again.")
        changed = bytearray(data)
        changed[1000] ^= 1   # complete, but not as it was made
        path.write_bytes(changed)
        self.refused(path, "It can't be unpacked", "Download it again.")
        self.refused(self.place / "gone.zip", "It can't be unpacked")
        late = zipped(self.place / "c.zip", {"large.dat": os.urandom(90_000), "game.exe": b"MZ"}), self.place / "d.rar"
        late[1].write_bytes(rar(b"large.dat", os.urandom(90_000))[0])
        for path in late:   # cut off in front of its program: that is not the same as having none
            path.write_bytes(path.read_bytes()[:50_000])
            self.refused(path, "It can't be unpacked", "Download it again.")

    def test_the_second_tool(self):
        """What the first one can't unpack, the other one gets an empty folder for."""
        path = zipped(self.place / "x.zip", GAME)
        with mock.patch.dict(archive.TOOLS, {".zip": (["sh", "-c", "echo x > half; mkdir closed; echo x > closed/x; chmod 0 closed; exit 1"], archive.SEVEN)}):
            self.assertEqual(files_of(self.run_it(path)["folder"]), GAME)

    def test_room_on_the_disk(self):
        """What doesn't fit is not begun, and a disk that runs full meanwhile gets all of it back."""
        path = zipped(self.place / "x.zip", {"x.exe": bytes(3_000_000)})
        with mock.patch.object(archive, "free", lambda folder: 400 * 10**6):
            self.refused(path, "There is not enough room on the disk", "It needs 503 MB, and 400 MB are free.")
        with mock.patch.object(archive, "free", mock.Mock(side_effect=[10**10, 10**7])):
            self.refused(path, "The disk is full", "This needs 503 MB.")

    def test_stopping(self):
        """The store ends it with a signal: the tool ends, and what is half unpacked goes. What a power cut has left goes the next time."""
        path = zipped(self.place / "x.zip", {"x.exe": bytes(10_000_000)})
        slow = "head -c 5000000 /dev/zero > half; mkdir -m 0 closed; while :; do echo x >> late; done"
        code = ("import sys; sys.path.insert(0, sys.argv.pop(1)); from valcon_store import archive; "
                "archive.TOOLS['.zip'] = (['sh', '-c', sys.argv.pop(1)],); sys.exit(archive.main(sys.argv[1:]))")
        for how, left in ((signal.SIGKILL, [archive.NEW, "x.zip"]), (signal.SIGTERM, ["x.zip"])):
            helper = subprocess.Popen([sys.executable, "-c", code, str(LIB), slow, str(path)], stdout=subprocess.PIPE, text=True)
            self.addCleanup(helper.stdout.close)
            self.assertIn(json.loads(helper.stdout.readline())["percent"], range(45, 60))
            helper.send_signal(how)
            helper.wait(20)
            time.sleep(.3)
            size = [(self.place / name).stat().st_size for name in left[-1:]]
            self.assertEqual((sorted(os.listdir(self.place)), helper.stdout.read()), (sorted(left), ""))
            self.assertEqual([(self.place / name).stat().st_size for name in left[-1:]], size)
        os.mkdir(self.place / archive.NEW)
        os.symlink(HOME, self.place / archive.NEW / "way")
        self.assertEqual(files_of(self.run_it(path)["folder"]), {"x.exe": bytes(10_000_000)})
        self.assertEqual(sorted(os.listdir(self.place)), ["x", "x.zip"])
        shutil.rmtree(self.place / "x")
        mine = self.place / "mine"   # and what stands there under that name is only taken away itself
        mine.mkdir()
        (mine / "file").write_text("x")
        os.symlink(mine, self.place / archive.NEW)
        self.run_it(path)
        self.assertEqual(files_of(mine), {"file": b"x"})

    def test_where_it_goes(self):
        """Beside the archive, if programs may see that place and only the user writes there. Else among the downloads."""
        downloads = HOME / "Downloads"
        for name, there in {"Downloads/a.zip": "Downloads/a", "b.zip": "b", "Games/deep/c.zip": "Games/deep/c", "Windows/d.zip": "Downloads/d", "Apps/e.zip": "Downloads/e",
                            ".cache/f.zip": "Downloads/f"}.items():
            with self.subTest(name):
                self.assertEqual(self.run_it(zipped(HOME / name, {"x.exe": b"MZ"}))["folder"], str(HOME / there))
        with tempfile.TemporaryDirectory() as stick:   # any place that is not the user's home
            self.assertEqual(self.run_it(zipped(pathlib.Path(stick) / "g.zip", {"x.exe": b"MZ"}))["folder"], str(downloads / "g"))
        closed = zipped(HOME / "Closed/h.zip", {"x.exe": b"MZ"})
        closed.parent.chmod(0o500)
        self.addCleanup(closed.parent.chmod, 0o700)
        self.assertEqual(self.run_it(closed)["folder"], str(downloads / "h"))
        for name in ("engagements/acme/report/i.zip", "Vaults/j.zip"):
            self.refused(zipped(HOME / name, {"x.exe": b"MZ"}), "Programs can't see this folder")
        # A link that stands among the downloads leads to somebody's archive: what is in that stays where it lies.
        os.symlink(zipped(HOME / "Documents/bank.zip", {"x.exe": b"MZ"}), downloads / "game.zip")
        self.assertEqual(self.run_it(downloads / "game.zip")["folder"], str(HOME / "Documents/bank"))


if __name__ == "__main__":
    unittest.main()
