"""Tests for the "valcon" command with Valcon's real programs, real sudo and real apt.

It changes the system, so it runs only in the throwaway container of tests/checks/run.py.
"""
import os
import pathlib
import pty
import re
import runpy
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
VALCON = "/usr/bin/valcon"


def sh(script, **more):
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, **more)


def root(script):
    done = sh(f"sudo bash -ec '{script}'")
    assert not done.returncode, done.stderr
    return done.stdout


def valcon(*args, **more):
    return subprocess.run([VALCON, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120, **more)


def package(version, wait=0):
    """A package that says who installs it, in a repository of this computer."""
    root(f"""mkdir -p /srv/repo /tmp/p/DEBIAN; cd /tmp/p
        printf "Package: valcon-test\\nVersion: {version}\\nArchitecture: all\\nMaintainer: x <x@example.com>\\nDescription: x\\n" > DEBIAN/control
        printf "#!/bin/sh\\nsleep {wait}\\n" > DEBIAN/postinst; chmod 755 DEBIAN/postinst
        dpkg-deb -b . /srv/repo/valcon-test.deb >/dev/null; cd /srv/repo
        (dpkg-deb -f valcon-test.deb; echo Filename: ./valcon-test.deb; echo Size: $(stat -c %s valcon-test.deb)
         echo SHA256: $(sha256sum valcon-test.deb | cut -d" " -f1)) > Packages""")


def installed():
    return sh("dpkg-query -W -f '${db:Status-Abbrev}${Version}' valcon-test").stdout


def press_stop(after, *args, times=1, when=None):
    """Start valcon in a terminal and press Ctrl+C there once it has said something. Returns its exit code and all that it said."""
    pid, terminal = pty.fork()
    if not pid:
        signal.signal(signal.SIGINT, signal.SIG_DFL)
        os.execv(VALCON, [VALCON, *args])
    text = b""
    try:
        while part := os.read(terminal, 4096):
            text += part
            if times and after in text:
                if when:
                    when()
                for _ in range(times):
                    time.sleep(1)
                    os.write(terminal, b"\x03")
                times = 0
    except OSError:
        pass
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), text


class Names(unittest.TestCase):
    """What the updates are called. It changes nothing, so it runs everywhere."""

    def test_updates_show_what_a_package_is(self):
        program = runpy.run_path(str(HERE.parent / "valcon"))
        waiting, places, before = program["waiting"], program["waiting"].__globals__, list(sys.path)
        listed = "Listing...\n" + "".join(f"{name}/{suite} 2 amd64 [upgradable from: 1]\n" for name, suite in (
            ("katana", "trixie"), ("libssl3t64", "trixie-security"), ("valcon-katana", "trixie"), ("valcon-msfconsole", "trixie"), ("valcon-system", "trixie")))
        names = ["katana", "libssl3t64", "valcon-katana", "valcon-msfconsole", "valcon-system"]
        with mock.patch.dict(sys.modules, {"package_titles": None}):     # without its own list of names, it still says what waits
            self.assertEqual(waiting(listed), list(zip(names, (False, True, False, False, False))))
        desktop = HERE.parents[1] / "desktop"
        places["PARTS"] = str(desktop / "settings/includes/usr/lib/valcon-settings")     # install.sh copies the list from there
        self.assertEqual(waiting(listed)[-1], ("Valcon's apps and settings", False))
        with mock.patch.object(sys.modules["package_titles"], "TOOLS", desktop / "tools"):
            self.assertEqual(waiting(listed), [("Katana", False), ("libssl3t64", True), ("Metasploit", False), ("Valcon's apps and settings", False)])
        self.assertEqual(sys.path, before)


@unittest.skipUnless(os.path.exists("/.dockerenv"), "changes the system, so only in tests/checks/run.py")
class Valcon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root(f"sh {HERE.parent}/install.sh /")
        root("""rm -f /etc/apt/sources.list /etc/apt/sources.list.d/*; echo "deb [trusted=yes] file:/srv/repo ./" > /etc/apt/sources.list
            mkdir -p /usr/share/valcon-store; echo bash > /usr/share/valcon-store/part-of-valcon
            sqlite3 /usr/share/valcon-store/catalog.db "CREATE TABLE offer (source, ref)"
            echo 127.0.0.1 $(hostname) >> /etc/hosts""")

    # What it shows

    def test_overview_shows_only_what_is_here(self):
        shown = valcon()
        self.assertEqual((shown.returncode, valcon("--help").stdout, valcon("help").stdout), (0, shown.stdout, shown.stdout))
        self.assertRegex(shown.stdout, r"(?m)^  undo +go back")
        words = valcon("--words").stdout.split()
        for word in words[1:]:
            self.assertRegex(shown.stdout, rf"(?m)^  {word} ")
        self.assertLessEqual(max(map(len, shown.stdout.splitlines())), 100)
        root("mv /usr/bin/valcon-undo /tmp/")
        self.addCleanup(root, "mv /tmp/valcon-undo /usr/bin/")
        self.assertNotIn("undo", valcon("--words").stdout.split())
        self.assertEqual(valcon("undo").returncode, 2)

    def test_wrong_words(self):
        wrong = valcon("undoo")
        self.assertEqual(wrong.returncode, 2)
        self.assertIn("Did you mean: valcon undo", wrong.stderr)
        for word in ("../../bin/sh", "Undo", "\x1b[31mx", "-x", "--", "undo;id"):
            wrong = valcon(word)
            self.assertEqual((wrong.returncode, wrong.stdout), (2, ""), word)
            self.assertNotIn("\x1b", wrong.stderr)

    def test_help_opens_no_window_and_needs_no_password(self):
        for word in valcon("--words").stdout.split()[1:]:
            done = valcon("help", word, env={"PATH": "/usr/bin:/bin", "HOME": "/home/worker"})
            # Some answer a wrong command line with their help, and --help is one for them.
            self.assertEqual(done.returncode, {"windows": 2, "open": 2, "desktop": 1, "terminal": 1}.get(word, 0), (word, done.stderr))
            self.assertIn(word, done.stdout + done.stderr)
            self.assertNotIn("administrator:", done.stderr)

    def test_help_starts_no_program_outside_the_table(self):
        root("printf \"#!/bin/sh\\ntouch /tmp/shout-started\\n\" > /usr/bin/valcon-shout; chmod 755 /usr/bin/valcon-shout")
        self.addCleanup(root, "rm -f /usr/bin/valcon-shout /tmp/shout-started")
        table = valcon("--words").stdout.split()
        others = sorted({name.removeprefix("valcon-") for name in os.listdir("/usr/bin") if name.startswith("valcon-")} - set(table))
        self.assertIn("shout", others)
        self.assertIn("monitor", others)     # a window, like most of them
        for word in others:
            if not os.access(f"/usr/bin/valcon-{word}", os.X_OK):
                continue
            done = subprocess.run([VALCON, "help", word], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20)   # a window would stay open for longer
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, f"valcon {word}: starts the program valcon-{word}\n", ""))
        self.assertFalse(os.path.exists("/tmp/shout-started"))
        self.assertEqual(valcon("shout").returncode, 0)
        self.assertTrue(os.path.exists("/tmp/shout-started"))

    def test_status(self):
        began = time.monotonic()
        done = valcon("status")
        self.assertEqual(done.returncode, 0, done.stderr)
        for label in ("Running", "Memory", "Disk", "Updates", "Firewall"):
            self.assertRegex(done.stdout, rf"(?m)^  {label} +\S")
        self.assertRegex(done.stdout, r"Firewall +OFF")      # nothing runs in this container
        self.assertEqual(done.stderr, "")
        self.assertLess(time.monotonic() - began, 10)

    def test_a_pipe_that_closes(self):
        done = sh(f"set -o pipefail; {VALCON} | head -1")
        self.assertEqual(done.stderr, "")

    def test_the_tab_key(self):
        done = sh(". /usr/share/bash-completion/completions/valcon; COMP_WORDS=(valcon un); COMP_CWORD=1; _valcon; echo ${COMPREPLY[*]}")
        self.assertEqual(done.stdout.split(), ["undo"])

    # Administrator rights

    def record(self, word):
        """Put a program in place of one of Valcon's that says who runs it, and with what."""
        path = f"/usr/bin/valcon-{word}"
        root(f"cp {path} /tmp/real-{word}; printf \"#!/bin/sh\\necho \\$(id -u) \\\"\\$@\\\"\\n\" > {path}")
        self.addCleanup(root, f"cp /tmp/real-{word} {path}; rm /tmp/real-{word}")

    def test_root_only_for_what_needs_it(self):
        me = str(os.getuid())
        for word, args, expected in (
                ("undo", [], f"{me} list"), ("undo", ["back", "3"], "0 back 3"), ("undo", ["back", "--help"], f"{me} back --help"),
                ("security", [], "0 check"), ("security", ["info"], f"{me} info"), ("security", ["on"], "0 on"),
                ("gaming", [], f"{me} status"), ("gaming", ["install"], "0 install"), ("gaming", ["--progress", "remove"], "0 --progress remove"),
                ("gaming", ["steam"], f"{me} steam"), ("graphics", ["install", "nvidia"], "0 install nvidia"),
                ("graphics", ["install", "blender"], f"{me} install blender"), ("privacy", ["on"], f"{me} on"),
                ("windows", [], f"{me} list"), ("inspect", ["a b;id"], f"{me} a b;id"), ("vault", ["--folder", "x"], f"{me} --folder x")):
            with self.subTest(word=word, args=args):
                self.record(word)
                done = valcon(word, *args)
                self.assertEqual(done.stdout.strip(), expected, done.stderr)
                self.assertEqual("needs an administrator" in done.stderr, expected.startswith("0 "))
                self.doCleanups()

    def test_every_admin_action_is_real(self):
        """An action that a program renames must not stay in the table."""
        text = pathlib.Path(VALCON).read_text()
        for word in ("undo", "security", "gaming", "graphics"):
            listed = re.search(rf'"{word}": Tool\((.*?)\),\n', text, re.S)[1]
            for action in re.findall(r'"([a-z-]+)"', listed.rsplit("[", 1)[1]):
                done = sh(f"/usr/bin/valcon-{word} {action} --help")
                self.assertEqual(done.returncode, 0, (word, action, done.stderr))

    def test_programs_of_one_person_never_run_as_root(self):
        self.record("windows")
        done = sh(f"sudo {VALCON} windows list")
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("without sudo", done.stderr)

    def test_the_callers_folder_and_path_change_nothing(self):
        folder = pathlib.Path("/tmp/trap")
        folder.mkdir(exist_ok=True)
        for name in ("json.py", "sudo", "valcon-undo", "python3"):
            (folder / name).write_text("#!/bin/sh\necho TRAPPED\n")
            (folder / name).chmod(0o755)
        self.record("undo")
        done = valcon("undo", "save", cwd=folder, env={"PATH": f"{folder}:/usr/bin:/bin", "PYTHONPATH": str(folder), "HOME": "/home/worker"})
        self.assertEqual(done.stdout.strip(), "0 save")

    def test_a_refused_password_changes_nothing(self):
        package("1")
        root("mv /etc/sudoers.d/worker /root/; (sleep 8; mv /root/worker /etc/sudoers.d/) >/dev/null 2>&1 &")
        self.assertNotEqual(sh("sudo -n true").returncode, 0)
        for args in (["update"], ["install", "valcon-test"], ["undo", "save"]):
            done = valcon(*args)
            self.assertNotEqual(done.returncode, 0, args)
        self.assertNotEqual(sh("sudo -n true").returncode, 0)      # so it was refused all the time
        time.sleep(9)
        self.assertEqual(sh("sudo id -u").stdout.strip(), "0")
        self.assertNotIn("ii", installed())

    # Apps and updates

    def test_install_update_remove(self):
        package("1")
        root("apt-get update")
        done = valcon("install", "Valcon-Test")
        self.assertEqual((done.returncode, done.stdout), (0, "valcon-test is installed.\n"), done.stderr)
        self.assertIn("ii", installed())
        self.assertIn("up to date", valcon("update").stdout)

        package("2")
        done = valcon("update")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Installing 1 update: valcon-test.", done.stderr)
        self.assertEqual(installed().split()[-1], "2")

        package("3", wait=4)
        root("apt-get update")
        self.assertRegex(valcon("status").stdout, r"Updates +1 to install[\s\S]*valcon update")
        self.stop_halfway()
        self.assertEqual(installed(), "ii 3")

        for reply in ("", "n"):      # in a terminal it asks first
            done = sh(f"script -qec '{VALCON} remove valcon-test' /dev/null <<< '{reply}'")
            self.assertIn("Nothing was changed", done.stdout)
        self.assertEqual(installed(), "ii 3")
        self.assertEqual(valcon("remove", "valcon-test").returncode, 0)
        self.assertNotIn("ii", installed())

    def test_debians_updates_do_not_wait_for_valcons_server(self):
        package("1")
        root("apt-get update; apt-get install -y valcon-test")
        self.addCleanup(root, "rm -f /etc/apt/sources.list.d/valcon.sources; apt-get purge -y valcon-test; apt-get update")
        root('printf "Types: deb\\nURIs: file:/nowhere/apt/2\\nSuites: ./\\nTrusted: yes\\n" > /etc/apt/sources.list.d/valcon.sources')
        package("2")
        done = valcon("update")
        self.assertEqual((done.returncode, installed()), (0, "ii 2"), done.stderr)
        self.assertIn("Valcon's own list of updates could not be checked", done.stderr)
        self.assertIn("Everything else is up to date now.", done.stdout)
        self.assertEqual(valcon("update").stdout, "Everything else is up to date.\n")

    def stop_halfway(self):
        """Ctrl+C while a package is being installed must not leave it half installed."""
        code, text = press_stop(b"Installing", "update", times=4)
        self.assertEqual(code, 0, text)

    def test_stop_while_it_looks_for_updates(self):
        """Nothing is being changed then, and another program can hold apt's lists for a long time."""
        with subprocess.Popen(["sudo", "python3", "-c", "import fcntl, time; f = open('/var/lib/apt/lists/lock', 'w'); fcntl.lockf(f, fcntl.LOCK_EX); "
                               "print(flush=True); time.sleep(40)"], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL) as holder:
            holder.stdout.readline()
            began = time.monotonic()
            code, text = press_stop(b"Looking for updates", "update")
            took = time.monotonic() - began
            root("pkill -f [f]cntl.LOCK_EX")
        self.assertEqual(code, 130, text)
        self.assertNotIn(b"Traceback", text)
        self.assertLess(took, 20)

    def test_powershell_leaves_nothing_behind(self):
        """Stopped while Microsoft's server is slow, and removed when apt never knew it."""
        files = ["/etc/apt/sources.list.d/valcon-powershell.sources", "/etc/apt/preferences.d/valcon-powershell", "/etc/profile.d/valcon-powershell.sh"]
        root("""cp /etc/hosts /tmp/hosts; echo 127.0.0.1 packages.microsoft.com >> /etc/hosts
            echo "Acquire::https::Proxy::packages.microsoft.com DIRECT;" > /etc/apt/apt.conf.d/99direct""")
        self.addCleanup(root, "cat /tmp/hosts > /etc/hosts; rm /etc/apt/apt.conf.d/99direct")
        silent = "import socket, time; s = socket.create_server((\"127.0.0.1\", 443)); s.settimeout(30); print(flush=True); c = s.accept(); print(flush=True); time.sleep(60)"
        with subprocess.Popen(["sudo", "python3", "-c", silent], stdout=subprocess.PIPE, stdin=subprocess.DEVNULL) as server:
            server.stdout.readline()
            code, text = press_stop(b"", "install", "powershell", when=server.stdout.readline)
            root("pkill -f [c]reate_server || true")
        self.assertNotEqual(code, 0)
        self.assertIn(b"PowerShell was not installed", text)
        self.assertEqual([f for f in files if os.path.exists(f)], [])
        for file in files:
            root(f"touch {file}")
        done = valcon("remove", "powershell")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([f for f in files if os.path.exists(f)], [])

    def test_what_install_refuses(self):
        for args in ([], ["a", "b"], ["--force"], ["-y"], ["a;id"], ["../x"]):
            self.assertEqual(valcon("install", *args).returncode, 1, args)
        self.assertIn("part of Valcon itself", valcon("remove", "bash").stderr)
        self.assertIn("no app named", valcon("install", "not-there").stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
