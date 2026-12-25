#!/usr/bin/env python3
"""Tests of pyside-start with a copy of Qt for Python's own files: python3 test_pyside_start.py.

Needs PySide6, but no root and no screen. Nothing on the system changes.
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

try:
    import PySide6
    import shiboken6
except ImportError as e:
    raise unittest.SkipTest(f"PySide6 is not installed: {e}")

sys.dont_write_bytecode = True
PROGRAM = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps/pyside-start"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-apps/pyside-start")
loader = importlib.machinery.SourceFileLoader("pyside_start", str(PROGRAM))
pyside_start = importlib.util.module_from_spec(importlib.util.spec_from_loader("pyside_start", loader))
loader.exec_module(pyside_start)

ASK = """
import PySide6.QtCore
print(sys.modules["shibokensupport"].__file__)
print("shibokensupport.signature.lib.pyi_generator" in sys.modules)
"""


class Start(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.packages = pathlib.Path(folder.name)
        self.home = self.packages / "shiboken6"
        shutil.copytree(pathlib.Path(shiboken6.__file__).parent, self.home, ignore=shutil.ignore_patterns("files.*", "__pycache__"))
        (self.packages / "PySide6").symlink_to(pathlib.Path(PySide6.__file__).parent)
        self.folder = self.home / "files.dir"
        self.library = next(self.home.glob("libshiboken6*.so*"))
        self.real_run, self.started = subprocess.run, 0
        for patch in (mock.patch.object(pyside_start, "HOME", self.home), mock.patch.object(pyside_start.subprocess, "run", self.run_here)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_here(self, command, **options):
        """Start Python as the program does, but with the copy."""
        self.started += 1
        python, alone, c, text, *rest = command
        return self.real_run([python, alone, "-B", c, f"import sys\nsys.path.insert(0, {str(self.packages)!r})\n{text}", *rest], **options)

    def renew(self):
        """Returns the return code and what it said. main() keeps its lock until the program ends, so this goes past it."""
        with contextlib.redirect_stderr(io.StringIO()) as said:
            return pyside_start.renew(), said.getvalue()

    def library_changes(self):
        with self.library.open("ab") as file:
            file.write(b"\0")

    def opened(self):
        """What a program finds now: where its files come from, and whether the generator is loaded."""
        return self.run_here([sys.executable, "-I", "-c", ASK], check=True, capture_output=True, text=True).stdout.split()

    def check_folder(self):
        self.assertEqual((self.folder / "made-from").read_text(), pyside_start.made_from())
        self.assertEqual(self.opened(), [str(self.folder / "shibokensupport/__init__.py"), "False"])
        self.assertTrue(list(self.folder.glob("shibokensupport/__pycache__/feature.*.pyc")))
        self.check_nothing_left()

    def check_debians_way(self):
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.opened(), ["shibokensupport/__init__.py", "True"])
        self.check_nothing_left()

    def check_nothing_left(self):
        self.assertEqual([p.name for p in self.home.glob("files.*") if p != self.folder], [])

    def test_programs_read_the_folder(self):
        self.check_debians_way()
        self.assertEqual(self.renew(), (0, ""))
        self.check_folder()

    def test_a_second_run_does_nothing(self):
        self.renew()
        before, self.started = self.folder.stat(), 0
        self.assertEqual(self.renew(), (0, ""))
        self.assertEqual((self.started, self.folder.stat()), (0, before))

    def test_a_changed_library_renews_the_folder(self):
        self.renew()
        before = self.folder.stat().st_ino, (self.folder / "made-from").read_text()
        self.library_changes()
        self.assertEqual(self.renew(), (0, ""))
        after = self.folder.stat().st_ino, (self.folder / "made-from").read_text()
        self.assertNotEqual(before[0], after[0])
        self.assertNotEqual(before[1], after[1])
        self.check_folder()

    def test_unknown_contents_leave_debians_way(self):
        self.renew()
        self.library_changes()
        with mock.patch.object(pyside_start, "CHANGES", (("feature.py", "what an older version had\n", None),)):
            code, said = self.renew()
        self.assertEqual(code, 1)
        self.assertIn("feature.py is not as expected", said)
        self.check_debians_way()

    def test_files_that_do_not_start_leave_debians_way(self):
        name, text, _before = pyside_start.CHANGES[0]
        with mock.patch.object(pyside_start, "CHANGES", ((name, text, "    raise RuntimeError\n"),)), \
                mock.patch.object(self, "real_run", lambda *a, real=self.real_run, **k: real(*a, **k, stderr=subprocess.DEVNULL)):
            code, said = self.renew()
        self.assertEqual(code, 1)
        self.assertIn("start as on Debian", said)
        self.check_debians_way()

    def test_an_interrupted_run_is_repaired(self):
        # The program starts Python twice: to unpack the files, and to try them once the folder is there.
        for last, there in ((1, False), (2, True)):
            with self.subTest(last):
                shutil.rmtree(self.folder, ignore_errors=True)
                child = os.fork()
                if not child:
                    self.started = 0
                    pyside_start.subprocess.run = lambda *a, **k: os._exit(9) if self.started == last - 1 else self.run_here(*a, **k)
                    try:
                        self.renew()
                    finally:
                        os._exit(1)
                self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), 9)
                self.assertEqual(self.folder.exists(), there)
                self.assertTrue(there or list(self.home.glob("files.new-*")))
                self.assertFalse((self.folder / "made-from").exists())
                self.assertEqual(self.renew(), (0, ""))
                self.check_folder()

    def test_the_folder_goes_with_the_library(self):
        self.renew()
        self.library.unlink()
        self.assertEqual(self.renew(), (0, ""))
        self.assertFalse(self.folder.exists())
        self.check_nothing_left()


if __name__ == "__main__":
    unittest.main(verbosity=2)
