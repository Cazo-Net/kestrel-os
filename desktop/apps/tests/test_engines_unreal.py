#!/usr/bin/env python3
"""Tests of adding Unreal Engine from Epic Games' zip file: python3 test_engines_unreal.py

Epic gives the real file only to people who signed in. The ones here are small and made with its layout, so they say nothing
about how the real editor runs.
"""
import concurrent.futures
import json
import os
import pathlib
import resource
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))

from valcon_apps.addon import Problem
from valcon_engines import unreal

ELF = pathlib.Path("/bin/sleep").read_bytes()
BUILD = "Engine/Binaries/ThirdParty/DotNet/8.0.300/linux-x64/dotnet"


def entry(name, mode=0o644, kind=stat.S_IFREG):
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = (kind | mode) << 16 or 0x20  # as Windows writes it
    info.compress_type = zipfile.ZIP_DEFLATED
    return info


def make(path, version="5.9.0", top="", extra=(), modes=True, program=ELF, mode="w"):
    """A stand-in for Epic's zip file, with links, permissions and files of all sizes."""
    major, minor, patch = map(int, version.split("."))
    with zipfile.ZipFile(path, mode) as archive:
        for name, data, right in (
                (unreal.PROGRAM, program, 0o755), (BUILD, ELF, 0o755),
                ("Engine/Build/Build.version", json.dumps({"MajorVersion": major, "MinorVersion": minor, "PatchVersion": patch}), 0o644),
                ("Engine/Build/BatchFiles/RunUAT.sh", "#!/bin/sh\n", 0o755), (unreal.LOGO, "<svg/>", 0o644),
                ("Templates/TP_Blank/TP_Blank.uproject", "{}", 0o644), ("Engine/Content/Big.uasset", os.urandom(1 << 20) * 40, 0o644),
                *((f"Engine/Content/Small/{n}.uasset", str(n), 0o644) for n in range(500))):
            archive.writestr(entry(top + name, right if modes else 0, stat.S_IFREG if modes else 0), data)
        archive.writestr(entry(top + "Engine/Saved/", 0o755, stat.S_IFDIR), "")
        archive.writestr(entry(top + "Engine/Binaries/Linux/libtbb.so", 0o777, stat.S_IFLNK), "libtbb.so.12")
        for info, data in extra:
            archive.writestr(info, data)
    return path


class Unreal(unittest.TestCase):
    def setUp(self):
        self.place = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.downloads = self.place / "Downloads"
        self.downloads.mkdir()
        data = self.place / "data"
        self.enterContext(mock.patch.multiple(
            unreal, HOME=data / "valcon-engines/unreal", ENTRY=data / "applications/unreal-engine.desktop", SPARE=0,
            ICON=data / "icons/unreal-engine.svg", KIND=data / "mime/packages/unreal-engine.xml", SETTINGS=self.place / "Epic",
            downloads=lambda: {self.downloads}))
        self.enterContext(mock.patch("os.geteuid", return_value=1000))
        self.zip = self.downloads / "Linux_Unreal_Engine_5.9.0.zip"

    def refused(self, why, *given):
        with self.assertRaisesRegex(Problem, why):
            unreal.install(*given)
        self.assertEqual(unreal.version(), "")
        self.assertEqual([*unreal.HOME.glob("*")] + [*unreal.HOME.glob(".*")] if unreal.HOME.exists() else [], [])

    def test_the_engine_is_added_replaced_and_removed(self):
        make(self.zip)
        self.assertEqual(unreal.install(), self.zip)
        engine = unreal.folder()
        self.assertEqual(unreal.version(), "5.9.0")
        for name, mode in ((unreal.PROGRAM, 0o755), (BUILD, 0o755), ("Engine/Content/Small/7.uasset", 0o644)):
            self.assertEqual(stat.S_IMODE((engine / name).stat().st_mode), mode, name)
        self.assertEqual((engine / unreal.PROGRAM).read_bytes(), ELF)
        self.assertEqual((engine / "Engine/Binaries/Linux/libtbb.so").readlink(), pathlib.Path("libtbb.so.12"))
        self.assertTrue((engine / "Engine/Saved").is_dir())
        self.assertIn("Icon=unreal-engine\n", unreal.ENTRY.read_text())
        self.assertIn("Exec=valcon-engines start unreal %f\n", unreal.ENTRY.read_text())
        self.assertTrue(self.zip.exists(), "the zip file goes only if the user says so")
        make(self.downloads / "Linux_Unreal_Engine_5.10.1.zip", "5.10.1", top="Linux_Unreal_Engine_5.10.1/")  # newer, although it sorts before
        unreal.install()
        self.assertEqual([path.name for path in unreal.HOME.iterdir()], ["unreal-5.10.1"])
        unreal.remove()
        self.assertEqual([path for path in (self.place / "data").rglob("*") if path.is_file() and "mime" not in path.parts], [])
        self.assertFalse(unreal.HOME.exists() or unreal.KIND.exists())

    def test_programs_stay_programs_without_permissions_in_the_zip_file(self):
        make(self.zip, modes=False)
        unreal.install()
        rights = [stat.S_IMODE((unreal.folder() / name).stat().st_mode)
                  for name in (unreal.PROGRAM, "Engine/Build/BatchFiles/RunUAT.sh", "Engine/Content/Big.uasset")]
        self.assertEqual(rights, [0o755, 0o755, 0o644])

    def test_a_file_beyond_4_gb(self):
        with self.zip.open("wb") as file:
            file.truncate(5 << 30)  # takes no space
        make(self.zip, mode="a")
        unreal.install()
        self.assertEqual((unreal.folder() / unreal.PROGRAM).read_bytes(), ELF)

    def test_without_a_finished_zip_file(self):
        (self.downloads / "Linux_Fab_5.9.0_0.0.14.zip").write_text("another one of Epic's files")
        with mock.patch("subprocess.run") as run:
            self.refused("sign in on https://www.unrealengine.com/linux")
        self.assertEqual(run.call_args.args[0], ["xdg-open", unreal.PAGE])
        self.zip.touch()
        (self.downloads / "Linux_Unreal_Engine_5.9.0.x1Y2.zip.part").write_text("Firefox")
        self.refused("still being downloaded")

    def test_what_is_not_the_engine_is_refused(self):
        make(self.zip)
        whole = self.zip.read_bytes()
        self.zip.write_bytes(whole[:len(whole) // 2])
        self.refused("damaged or not complete")
        middle = len(whole) // 2  # in the big file
        self.zip.write_bytes(whole[:middle] + bytes(1000) + whole[middle + 1000:])
        self.refused("damaged or not complete")
        make(self.zip, program=b"MZ")
        self.refused("not for this kind of computer")
        with zipfile.ZipFile(self.zip, "w") as archive:
            archive.writestr("Engine/Binaries/Win64/UnrealEditor.exe", "MZ")
        self.refused("not Unreal Engine for Linux")
        self.refused("could not be unpacked", self.place / "missing.zip")

    def test_nothing_lands_outside_the_folder(self):
        link = stat.S_IFLNK
        for extra in ([(entry("../../bad"), "x")], [(entry(f"{self.place}/bad"), "x")], [(entry("Engine/bad", 0o777, link), "/etc")],
                      [(entry("Engine/bad", 0o777, link), "../../../..")],
                      [(entry("Engine/here", 0o777, link), "."), (entry("Engine/bad", 0o777, link), "here/../../../..")]):
            make(self.zip, extra=extra)
            self.refused("not from Epic Games")
        make(self.zip, extra=[(entry("Engine/bad", 0o777, link), str(self.place)), (entry("Engine/bad/file"), "x")])
        self.refused("could not be unpacked")
        self.assertEqual(sorted(path.name for path in self.place.iterdir()), ["Downloads", "data"])

    def test_the_free_space_is_checked_first(self):
        make(self.zip)
        with mock.patch.object(unreal, "SPARE", 10**15), mock.patch.object(unreal, "unpack") as unpack:
            self.refused("needs 1000000 GB of free disk space")
        unpack.assert_not_called()

    def test_what_an_interruption_left_goes(self):
        make(self.zip)
        child = os.fork()
        if not child:
            real = unreal.begin
            unreal.begin = lambda *what: time.sleep(1) or real(*what)
            try:
                unreal.install()
            finally:
                os._exit(3)
        while not [*unreal.HOME.glob(".new-*/all/Engine")]:
            time.sleep(.01)
        os.kill(child, signal.SIGTERM)
        os.waitpid(child, 0)
        self.assertEqual([*unreal.HOME.iterdir()], [])
        (unreal.HOME / ".new-cut").mkdir()  # as after a power cut
        unreal.install()
        self.assertEqual([path.name for path in unreal.HOME.iterdir()], ["unreal-5.9.0"])
        (unreal.HOME / ".new-cut").mkdir()
        unreal.remove()
        self.assertFalse(unreal.HOME.exists())

    def test_an_interruption_that_python_ignores(self):
        """While a helper process starts, Python drops the exit that the signal raises."""
        make(self.zip)
        child = os.fork()
        if not child:
            def lost():
                try:
                    unreal.stop()
                except SystemExit:
                    pass
            pool = concurrent.futures.ProcessPoolExecutor
            try:
                with mock.patch.object(concurrent.futures, "ProcessPoolExecutor", side_effect=lambda *a: lost() or pool(*a)):
                    unreal.install()
            finally:
                os._exit(3)
        os.waitpid(child, 0)
        self.assertEqual([*unreal.HOME.iterdir()], [])

    def test_a_stop_while_a_newer_one_takes_the_place(self):
        """Never none of the two: the new one is in place before the old one goes."""
        make(self.zip)
        unreal.install()
        make(self.downloads / "Linux_Unreal_Engine_5.10.1.zip", "5.10.1")
        real, seen = pathlib.Path.rename, []

        def rename(path, target):
            if seen:
                raise SystemExit(1)
            seen.append(real(path, target))

        for moment in ("before the first", "between the two"):
            with self.subTest(moment), mock.patch.object(pathlib.Path, "rename", rename), self.assertRaises(SystemExit):
                seen[:] = [None] if moment == "before the first" else []
                unreal.install()
            self.assertEqual(unreal.version(), "5.9.0" if moment == "before the first" else "5.10.1")
            self.assertTrue((unreal.folder() / unreal.PROGRAM).is_file())
        unreal.install()  # nothing to do but to tidy up
        self.assertEqual([path.name for path in unreal.HOME.iterdir()], ["unreal-5.10.1"])

    def test_projects_of_the_user_are_never_removed(self):
        make(self.zip)
        unreal.install()
        mine = unreal.folder() / "Templates/Mine/Mine.uproject"
        mine.parent.mkdir()
        mine.write_text("{}")
        make(self.zip, "5.9.1")
        for change in (unreal.install, unreal.remove):
            with self.assertRaisesRegex(Problem, "Your project Mine is in the engine's own folder"):
                change()
        self.assertTrue(mine.exists() and unreal.ENTRY.exists())

    def test_nothing_changes_while_it_runs(self):
        make(self.zip)
        unreal.install()
        running = subprocess.Popen([unreal.folder() / unreal.PROGRAM, "60"])
        make(self.zip, "5.9.1")
        try:
            for change in (unreal.install, unreal.remove):
                with self.assertRaisesRegex(Problem, "Close Unreal Engine first"):
                    change()
        finally:
            running.kill()
            running.wait()

    def test_it_starts_with_all_it_needs(self):
        make(self.zip)
        unreal.install()
        before = resource.getrlimit(resource.RLIMIT_NOFILE)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, before)
        resource.setrlimit(resource.RLIMIT_NOFILE, (1024, before[1]))
        with mock.patch.object(unreal, "start_unit") as power, mock.patch("os.execvp") as start, mock.patch.dict(os.environ):
            os.environ.pop("SDL_VIDEODRIVER", None)
            unreal.start(["My Game.uproject", "-log"])
            self.assertEqual(os.environ["SDL_VIDEODRIVER"], "x11")
        power.assert_called_once_with("valcon-full-power", os.getpid())
        self.assertEqual(start.call_args.args[1][-3:],
                         [str(unreal.folder() / unreal.PROGRAM), os.path.abspath("My Game.uproject"), "-log"])
        self.assertEqual(resource.getrlimit(resource.RLIMIT_NOFILE)[0], before[1])


if __name__ == "__main__":
    unittest.main()
