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
import package_titles  # noqa: E402
from pages import updates  # noqa: E402

TOOLS = HERE.parents[2] / "tools"     # the lists that the package valcon-tools brings

# What apt 3.0 says
TAKEN = ("E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), is another process using it?",
         "E: Could not get lock /var/lib/apt/lists/lock. It is held by process 32140\nE: Unable to lock directory /var/lib/apt/lists/",
         "E: Could not get lock /var/cache/apt/archives/lock. It is held by process 32167\nE: Unable to lock directory /var/cache/apt/archives/")


class Waiting(unittest.TestCase):
    def setUp(self):
        with mock.patch.dict(os.environ):   # the program empties its environment
            self.admin = runpy.run_path(str(PROGRAM / "admin"))
        self.admin["updates"].__globals__.update(OLDER_LINUX="/none", OLD_NAMES=pathlib.Path("/none"))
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


@unittest.skipUnless(TOOLS.is_dir(), "needs the tools' lists from the repository")
class Names(unittest.TestCase):
    """A person reads the tool's own name, and the empty packages with the old names go away again."""

    def test_the_list_shows_what_a_package_is(self):
        said = "Listing...\n" + "".join(f"{name}/{suite} {version} amd64 [upgradable from: 1]\n" for name, suite, version in (
            ("katana", "trixie", "1.9.0-2"), ("libssl3t64", "trixie-security", "3.5.1-2"), ("metasploit-framework", "trixie", "6.5.15-2"),
            ("testssl.sh", "trixie", "3.2.2"), ("valcon-ai-runtime", "trixie", "2"), ("valcon-katana", "trixie", "1.9.0-2"),
            ("valcon-msfconsole", "trixie", "6.5.15-2"), ("valcon-system", "trixie", "0.2+4")))
        with mock.patch.object(package_titles, "TOOLS", TOOLS), mock.patch.object(updates, "run", return_value=said):
            found = updates._ask_apt()
        self.assertEqual(found, [("Katana", "1.9.0-2", False), ("libssl3t64", "3.5.1-2", True), ("Metasploit", "6.5.15-2", False),
                                 ("testssl.sh", "3.2.2", False), ("llama.cpp", "2", False), ("Valcon's apps and settings", "0.2+4", False)])

    def test_every_package_of_a_tool_has_a_name(self):
        known = package_titles.known(TOOLS)
        lists = {name: [line.split("|") for line in (TOOLS / name).read_text().splitlines() if line and line[0] != "#"]
                 for name in ("tools.list", "names.list", "packaging.list")}
        for _command, package, _revision, old, moved, _debian in lists["packaging.list"]:
            self.assertEqual(known[package], known[old])
            self.assertNotIn("valcon", known[package].lower())
            self.assertFalse(package.startswith("valcon-"))
            self.assertTrue(old.startswith("valcon-") and moved)
        built = {line[1] for line in lists["tools.list"] if line[2] != "debian"} - {"sharphound"}
        self.assertEqual(built, {line[0] for line in lists["packaging.list"]})
        self.assertEqual({line[1] for line in lists["tools.list"]} - {"sharphound"}, {line[0] for line in lists["names.list"]})
        self.assertEqual(package_titles.known(pathlib.Path("/none")), package_titles.OWN)     # a Valcon without the tools

    def old_names(self, *installed):
        """Run the removal on a computer with these packages, as (name, version, section, state, needs). Returns what dpkg is told."""
        told = []

        def run(*command, **_more):
            out = ""
            if command[:2] == ("dpkg-query", "-W"):
                out = "".join("\t".join(package[:4]) + f"\t, {package[4]}\n" for package in installed)
            elif command[:2] == ("dpkg-query", "-L"):
                out = "/.\n/usr\n/usr/bin\n/usr/bin/katana\n" if command[2] == "valcon-full" else "/.\n"
            else:
                told.append(command)
            return subprocess.CompletedProcess(command, 0, out, "")
        with mock.patch.dict(os.environ):
            admin = runpy.run_path(str(PROGRAM / "admin"))
        with tempfile.TemporaryDirectory() as folder:
            listed = pathlib.Path(folder, "packaging.list")
            listed.write_text((TOOLS / "packaging.list").read_text() + "full|full|2|valcon-full|1-2|-\n")
            admin["old_names"].__globals__.update(run=run, OLD_NAMES=listed)
            admin["old_names"]()
        return told

    def test_only_the_empty_packages_with_old_names_go(self):
        tools = ("valcon-tools", "0.2+4", "admin", "ii ", "katana (>= 1.9.0-2), nmap, valcon-opencl-icd")
        told = self.old_names(
            tools, ("katana", "1.9.0-2", "net", "ii ", "libc6"), ("valcon-katana", "1.9.0-2", "oldlibs", "ii ", "katana (>= 1.9.0-2)"),
            ("valcon-nuclei", "3.11.1-2", "oldlibs", "ii ", "nuclei (>= 3.11.1-2)"),
            ("valcon-gau", "2.2.4-1", "net", "ii ", "libc6"),                       # the real one, from before the new names
            ("valcon-dnsx", "1.3.1-3", "oldlibs", "ii ", "dnsx"),                   # another version than the one that marks it
            ("valcon-httpx", "1.13.1-2", "net", "ii ", "httpx"),                    # not in the section that marks it
            ("valcon-ffuf", "2.3.0-2", "oldlibs", "iU ", "ffuf"),                   # not set up yet
            ("valcon-sqlmap", "1.10.12-2", "oldlibs", "rc ", ""),                   # gone already
            ("valcon-full", "1-2", "oldlibs", "ii ", "full"),                       # it has files
            ("valcon-opencl-icd", "1.0", "libs", "ii ", "ocl-icd-libopencl1"), ("libold1", "1", "oldlibs", "ii ", ""),
            ("valcon-system", "0.2+4", "admin", "ii ", "python3"))
        self.assertEqual(told, [("dpkg", "--purge", "valcon-katana", "valcon-nuclei")])

    def test_an_old_name_that_something_needs_stays(self):
        for needs in ("valcon-katana", "nmap, valcon-katana (>= 1.9.0-1) | katana", "x | valcon-katana:any"):
            self.assertEqual(self.old_names(("valcon-katana", "1.9.0-2", "oldlibs", "ii ", "katana"), ("other", "1", "net", "ii ", needs)), [], needs)
        gone = ("other", "1", "net", "rc ", "valcon-katana")     # removed, only its settings are left
        self.assertEqual(self.old_names(("valcon-katana", "1.9.0-2", "oldlibs", "ii ", "katana"), gone), [("dpkg", "--purge", "valcon-katana")])

    def test_nothing_goes_without_the_list(self):
        with mock.patch.dict(os.environ):
            admin = runpy.run_path(str(PROGRAM / "admin"))
        admin["old_names"].__globals__.update(run=mock.Mock(side_effect=AssertionError), OLD_NAMES=pathlib.Path("/none"))
        admin["old_names"]()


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
