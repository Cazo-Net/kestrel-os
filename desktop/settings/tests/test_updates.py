#!/usr/bin/env python3
"""Looking for updates and installing them while another program uses apt."""
import fcntl
import os
import pathlib
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path.insert(0, str(PROGRAM))
sys.path.insert(1, "/usr/lib/valcon")   # the shared look
sys.dont_write_bytecode = True
from pages import updates  # noqa: E402

# What apt 3.0 says
TAKEN = ("E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), is another process using it?",
         "E: Could not get lock /var/lib/apt/lists/lock. It is held by process 32140\nE: Unable to lock directory /var/lib/apt/lists/",
         "E: Could not get lock /var/cache/apt/archives/lock. It is held by process 32167\nE: Unable to lock directory /var/cache/apt/archives/")


class Waiting(unittest.TestCase):
    def setUp(self):
        with mock.patch.dict(os.environ):   # the program empties its environment
            self.admin = runpy.run_path(str(PROGRAM / "admin"))
        self.clock, self.asked = 0, 0

    def apt(self, *answers):
        """Run "updates install" with these answers of apt; the last one repeats."""
        def run(*command, **_more):
            answer = answers[min(self.asked, len(answers) - 1)]
            self.asked += 1
            return subprocess.CompletedProcess(command, 100 if answer else 0, "", answer)

        def sleep(seconds):
            self.clock += seconds
        time = mock.Mock(monotonic=lambda: self.clock, sleep=sleep)
        with mock.patch.dict(self.admin["updates"].__globals__, run=run, time=time):
            self.admin["updates"]("install")

    def test_waits_for_each_lock(self):
        self.apt(*TAKEN, "")
        self.assertEqual((self.asked, self.clock), (4, 15))

    def test_gives_up_in_plain_words(self):
        with self.assertRaisesRegex(SystemExit, "^Another program is still installing something"):
            self.apt(TAKEN[0])
        self.assertGreater(self.clock, self.admin["PATIENCE"])

    def test_other_errors_show_at_once(self):
        with self.assertRaisesRegex(SystemExit, "^E: Unable to fetch"):
            self.apt("E: Failed to fetch x\nE: Unable to fetch some archives")
        self.assertEqual((self.asked, self.clock), (1, 0))

    def test_page_sees_a_lock_that_it_may_not_open(self):
        with tempfile.NamedTemporaryFile() as lock, mock.patch.object(updates, "LOCKS", (pathlib.Path(lock.name), pathlib.Path("/none"))):
            self.assertFalse(updates.in_use())
            fcntl.lockf(lock, fcntl.LOCK_EX)
            self.assertTrue(updates.in_use())


if __name__ == "__main__":
    unittest.main()
