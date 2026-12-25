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
        self.admin["updates"].__globals__["OLDER_LINUX"] = "/none"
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

    def test_the_older_linux_comes_after_the_updates(self):
        self.admin["updates"].__globals__["OLDER_LINUX"] = "/bin/true"
        self.apt("", "E: Something about 6.12")      # its trouble is no reason to call the updates failed
        self.assertEqual(self.asked, 2)

    def test_the_older_linux_comes_after_a_failed_update_too(self):
        self.admin["updates"].__globals__["OLDER_LINUX"] = "/bin/true"     # it may make room for the next try
        with self.assertRaisesRegex(SystemExit, "^E: No space left"):
            self.apt("E: No space left", "")
        self.assertEqual(self.asked, 2)

    def test_an_update_that_was_cut_off_is_finished_first(self):
        with tempfile.TemporaryDirectory() as journal:
            self.admin["updates"].__globals__.update(JOURNAL=journal, OLDER_LINUX="/nothing")
            self.apt("")
            self.assertEqual(self.asked, 1)
            pathlib.Path(journal, "0003").touch()
            self.apt("", "")     # dpkg --configure and apt
            self.assertEqual(self.asked, 3)

    def test_gives_up_in_plain_words(self):
        with self.assertRaisesRegex(SystemExit, "^Another program is still installing something"):
            self.apt(TAKEN[0])
        self.assertGreater(self.clock, self.admin["PATIENCE"])

    def test_other_errors_show_at_once(self):
        with self.assertRaisesRegex(SystemExit, "^E: Not enough space"):
            self.apt("W: Something\nE: Not enough space")
        self.assertEqual((self.asked, self.clock), (1, 0))

    def test_names_the_download_that_failed(self):
        with self.assertRaises(SystemExit) as end:
            self.apt("E: Failed to fetch https://host/apt/pool/a_1.0~x%2B1_all.deb?Signature=a%2Fb&c=d  403  Forbidden [IP: 1.2.3.4 443]\n"
                     "E: Failed to fetch http://deb.debian.org/debian/pool/b_2_amd64.deb  Unable to connect to deb.debian.org:80:\n"
                     "E: Unable to fetch some archives, maybe run apt-get update or try with --fix-missing?")
        self.assertEqual(end.exception.code, "a_1.0~x+1_all.deb could not be downloaded: 403  Forbidden [IP: 1.2.3.4 443]. 1 more failed too.")

    def test_page_sees_a_lock_that_it_may_not_open(self):
        with tempfile.NamedTemporaryFile() as lock, mock.patch.object(updates, "LOCKS", (pathlib.Path(lock.name), pathlib.Path("/none"))):
            self.assertFalse(updates.in_use())
            fcntl.lockf(lock, fcntl.LOCK_EX)
            self.assertTrue(updates.in_use())


class Restart(unittest.TestCase):
    def test_a_library_that_is_newer_than_the_start(self):
        with tempfile.TemporaryDirectory() as folder:
            info, asked = pathlib.Path(folder), pathlib.Path(folder) / "reboot-required"
            with mock.patch.multiple(updates, INFO=info, RESTART=asked):
                self.assertFalse(updates.restart())
                (info / "tree.list").touch()             # a program that needs no restart
                library = info / "libssl3t64:amd64.list"
                library.touch()
                self.assertTrue(updates.restart())
                os.utime(library, (0, 0))                # from before this start
                self.assertFalse(updates.restart())
                os.utime(library, (2 ** 32, 2 ** 32))    # the clock was wrong then
                self.assertFalse(updates.restart())
                asked.touch()                            # a new Linux
                self.assertTrue(updates.restart())


if __name__ == "__main__":
    unittest.main()
