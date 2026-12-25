#!/usr/bin/env python3
"""Looking for updates and installing them: while another program uses apt, and when a download or an install fails."""
import fcntl
import os
import pathlib
import re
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


GONE = ("Err:1 https://host/apt trixie/main amd64 a all 1.0\n  404  Not Found [IP: 1.2.3.4 443]\n"
        "E: Failed to fetch https://host/apt/pool/a_1.0~x%2B1_all.deb?Signature=a%2Fb&c=d  404  Not Found [IP: 1.2.3.4 443]\n"
        "E: Unable to fetch some archives, maybe run apt-get update or try with --fix-missing?")
RAW = re.compile(r"\bE: |apt-get|--fix-missing|\[IP|https?://|dpkg|Err:")     # words of apt that the owner must never read


class Waiting(unittest.TestCase):
    def setUp(self):
        with mock.patch.dict(os.environ):   # the program empties its environment
            self.admin = runpy.run_path(str(PROGRAM / "admin"))
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.log = pathlib.Path(self.folder.name, "log/updates.log")
        self.ready, self.archives, self.power = (pathlib.Path(self.folder.name, name) for name in ("ready", "archives", "power"))
        self.archives.mkdir()
        self.admin["updates"].__globals__.update(whole=lambda package: "damaged" not in package.name, OLDER_LINUX="/none", LOG=self.log, READY=self.ready, ARCHIVES=self.archives, POWER=self.power,
                                                 OLD_NAMES=pathlib.Path("/none"))
        self.clock, self.ran = 0, []

    def apt(self, what="install", **answers):
        """Run "updates WHAT". Each kind of command gets its answers in turn, and the last one repeats. No answer is success."""
        def run(*command, **_more):
            kind = ("clean" if "clean" in command else "list" if "update" in command else "finish" if "--configure" in command else "repair" if "--fix-broken" in command else
                    "download" if "-d" in command else "install" if "upgrade" in command else command[0])
            given = answers.get(kind, [""])
            answer = given[min(self.ran.count(kind), len(given) - 1)]
            self.ran.append(kind)
            if kind in ("apt-config", "busctl"):     # these answer on success
                return subprocess.CompletedProcess(command, 0, answer, "")
            return subprocess.CompletedProcess(command, 100 if answer else 0, "", answer)

        def sleep(seconds):
            self.clock += seconds
        time = mock.Mock(monotonic=lambda: self.clock, sleep=sleep, strftime=lambda form: "now")
        with mock.patch.dict(self.admin["updates"].__globals__, run=run, time=time):
            self.admin["updates"](what)

    def failed(self, **answers):
        with self.assertRaises(SystemExit) as end:
            self.apt(**answers)
        self.assertNotRegex(end.exception.code, RAW)
        self.assertNotIn("\n", end.exception.code)     # Settings shows the last line
        return end.exception.code

    def test_the_newest_list_then_all_downloads_then_the_install(self):
        self.apt()
        self.assertEqual(self.ran, ["list", "download", "install"])
        self.assertFalse(self.log.exists())

    def test_waits_for_each_lock(self):
        self.apt(list=[*TAKEN, ""], download=[TAKEN[2], ""], install=[TAKEN[0], ""])
        self.assertEqual((self.ran.count("list"), self.ran.count("download"), self.ran.count("install"), self.clock), (4, 2, 2, 25))

    def test_the_older_linux_comes_after_the_updates(self):
        self.admin["updates"].__globals__["OLDER_LINUX"] = "/bin/true"
        self.apt(**{"/bin/true": ["E: Something about 6.12"]})      # its trouble is no reason to call the updates failed
        self.assertEqual(self.ran[-2:], ["install", "/bin/true"])

    def test_the_older_linux_comes_after_a_failed_update_too(self):
        self.admin["updates"].__globals__["OLDER_LINUX"] = "/bin/true"     # it may make room for the next try
        self.assertRegex(self.failed(install=["E: Write error - write (28: No space left on device)"]), "^The disk is too full")
        self.assertEqual(self.ran[-1], "/bin/true")

    def test_an_update_that_was_cut_off_is_finished_first(self):
        with tempfile.TemporaryDirectory() as journal:
            self.admin["updates"].__globals__.update(JOURNAL=journal)
            self.apt()
            self.assertNotIn("finish", self.ran)
            pathlib.Path(journal, "0003").touch()
            self.ran.clear()
            self.apt()
            self.assertEqual(self.ran, ["finish", "list", "download", "install"])

    def test_gives_up_in_plain_words(self):
        self.assertRegex(self.failed(list=[TAKEN[0]]), "^Another program is still installing something")
        self.assertGreater(self.clock, self.admin["PATIENCE"])

    def test_a_failed_download_is_tried_again_by_itself(self):
        self.apt(download=[GONE, GONE, ""])
        self.assertEqual(self.ran, ["list", "download", "list", "download", "list", "download", "install"])     # an old list names files that are gone
        self.assertEqual(self.clock, 25)
        self.assertIn("404  Not Found", self.log.read_text())     # for the problem report

    def test_a_server_that_stays_broken_changes_nothing(self):
        self.assertEqual(self.failed(download=[GONE]), "The update server did not send everything, also after several tries. Nothing was changed. Try again later.")
        self.assertEqual((self.ran.count("download"), self.ran.count("install")), (1 + len(self.admin["PAUSES"]), 0))

    def test_no_connection(self):
        gone = "E: Failed to fetch http://deb.debian.org/debian/dists/trixie/InRelease  Temporary failure resolving 'deb.debian.org'\nE: Some index files failed to download."
        self.assertRegex(self.failed(list=[gone], download=[gone.replace("dists/trixie/InRelease", "pool/b_2_amd64.deb")]), "^This computer has no connection")
        with self.assertRaises(SystemExit) as end:
            self.apt("check", list=[gone])
        self.assertRegex(end.exception.code, "^This computer has no connection")

    def test_looking_for_updates_tries_again_too(self):
        self.apt("check", list=["E: Failed to fetch https://host/apt/dists/trixie/InRelease  503  Service Unavailable\nE: Some index files failed to download.", ""])
        self.assertEqual((self.ran, self.clock), (["list", "list"], 5))

    def test_without_a_connection_it_says_so_at_once(self):
        with self.assertRaises(SystemExit):
            self.apt("check", list=["E: Failed to fetch http://deb.debian.org/debian/dists/trixie/InRelease  Temporary failure resolving 'deb.debian.org'"])
        self.assertEqual((self.ran, self.clock), (["list"], 0))

    def test_more_tries_are_no_help_for_a_full_disk(self):
        self.assertRegex(self.failed(download=["E: You don't have enough free space in /var/cache/apt/archives/."]), "^The disk is too full.*Nothing was changed")
        self.assertEqual((self.ran.count("download"), self.clock), (1, 0))

    def test_a_list_that_is_not_genuine(self):
        bad = ("E: The repository 'https://host/apt trixie InRelease' is not signed.\n"
               "W: GPG error: https://host/apt trixie InRelease: The following signatures were invalid: BADSIG 2905B3530A40AD90")
        with self.assertRaises(SystemExit) as end:
            self.apt("check", list=[bad])
        self.assertRegex(end.exception.code, "^The list of updates could not be checked as genuine")
        self.assertEqual(self.ran, ["list"])

    def test_an_install_that_stops_halfway_is_repaired(self):
        broke = "E: Sub-process /usr/lib/valcon-undo/dpkg returned an error code (1)"
        for name in ("good", "damaged"):
            (self.archives / f"{name}_2_all.deb").write_text(name)
        (self.archives / "folder.deb").mkdir()
        self.apt(install=[broke, ""])
        self.assertEqual(self.ran, ["list", "download", "install", "finish", "repair", "install"])
        self.assertEqual(sorted(path.name for path in self.archives.iterdir()), ["folder.deb", "good_2_all.deb"])     # a damaged download goes, the others stay
        self.assertRegex(self.failed(install=[broke]), "^One update could not be finished, also after a repair. Some updates may be installed already.")

    def test_words_that_valcon_does_not_know(self):
        self.assertEqual(self.failed(install=["E: Something new"]), "The updates could not be installed this time. Some updates may be installed already. "
                         "The details are in the problem report under About.")
        self.assertIn("E: Something new", self.log.read_text())

    def background(self, auto='APT::Periodic::Unattended-Upgrade "1";', plan="u 4", live="/none", **answers):
        self.admin["updates"].__globals__["LIVE"] = pathlib.Path(live)
        self.apt("fetch", **{"apt-config": [auto], "busctl": [plan]}, **answers)
        return [kind for kind in self.ran if kind not in ("apt-config", "busctl")]

    def test_in_the_background_only_downloads(self):
        self.assertEqual(self.background(), ["list", "download"])
        self.assertEqual(self.clock, 0)

    def test_the_background_waits_on_a_limited_data_plan(self):
        self.assertEqual(self.background(plan="u 1"), [])
        self.assertEqual(self.background(plan="u 3"), [])
        self.assertEqual(self.background(plan=""), ["list", "download"])     # no NetworkManager: a cable

    def test_the_background_respects_the_owner(self):
        self.assertEqual(self.background(auto='APT::Periodic::Unattended-Upgrade "0";'), [])
        self.assertEqual(self.background(auto=""), [])
        self.assertEqual(self.background(live="/"), [])     # from a stick, where downloads are gone after a restart

    def cable(self, plugged):
        for name, kind, state in (("AC", "Mains", plugged), ("BAT0", "Battery", "1")):
            (self.power / name).mkdir(parents=True, exist_ok=True)
            (self.power / name / "type").write_text(kind + "\n")
            (self.power / name / "online").write_text(state + "\n")

    def test_the_background_waits_on_battery(self):
        self.cable("0")
        self.assertEqual(self.background(), [])
        self.cable("1")
        self.assertEqual(self.background(), ["list", "download"])

    def test_the_install_takes_what_the_background_downloaded(self):
        self.background()
        (self.ready / "a_2_all.deb").write_text("package")
        (self.ready / "damaged_2_all.deb").write_text("damaged")
        (self.ready / "partial/b_2_all.deb").write_text("half")
        (self.ready / "0.deb").mkdir()     # nothing that stops the others
        self.apt()
        self.assertEqual(sorted(path.name for path in self.archives.iterdir()), ["a_2_all.deb"])
        self.assertEqual(sorted(path.name for path in self.ready.iterdir()), ["0.deb", "partial"])

    def test_the_background_never_waits_and_never_speaks(self):
        self.assertEqual(self.background(list=[TAKEN[1]]), ["list"])
        self.assertFalse(self.log.exists())     # someone else installs: no fault
        self.ran.clear()
        self.assertEqual(self.background(download=[GONE]), ["list", "download"])
        self.assertIn("404  Not Found", self.log.read_text())
        self.assertEqual(self.clock, 0)

    def test_the_log_stays_small(self):
        self.admin["updates"].__globals__["LOG_SIZE"] = 1000
        for _ in range(5):
            self.failed(download=[GONE])
        self.assertLess(len(self.log.read_text()), 1000 + 9000)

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
