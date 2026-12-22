#!/usr/bin/env python3
"""Install and remove the Gaming add-on for real, and compare the system before and after.

It changes packages and accounts, so run it only in a throwaway Debian 13 container, as
root, with the add-on's files in place. tests/run.sh does that. Steam itself is not started.
"""
import json
import os
import pathlib
import pwd
import shutil
import subprocess
import unittest

TOOL = "/usr/bin/valcon-gaming"
STATE = pathlib.Path("/var/lib/valcon-gaming")


def sh(command, **options):
    return subprocess.run(command, shell=True, capture_output=True, text=True, **options)


def tool(*args, secret="", env=None):
    return subprocess.run([TOOL, *args], input=secret, capture_output=True, text=True, env=env)


def script(path, text):
    path.write_text("#!/bin/sh\n" + text)
    path.chmod(0o755)


def snapshot():
    """Everything the add-on may change, except apt's own logs and caches."""
    return {
        "packages": sh("dpkg-query -W -f '${binary:Package} ${Version} ${db:Status-Abbrev}\\n'").stdout,
        "manual": sh("apt-mark showmanual").stdout,
        "architectures": sh("dpkg --print-foreign-architectures").stdout,
        "accounts": sh("cat /etc/passwd /etc/group; ls /home").stdout,
        "etc": sh("find /etc /usr/local /var/lib/valcon-gaming -type f ! -name '*-' ! -name ld.so.cache"
                  " -exec sha256sum {} + | sort -k2").stdout,
    }


class Gaming(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        assert pathlib.Path("/.dockerenv").exists(), "run this only in a throwaway container"

    def tearDown(self):
        if STATE.exists():
            tool("remove", "--delete-games")

    def compare(self, before, after):
        for key in before:
            changed = set(before[key].splitlines()) ^ set(after[key].splitlines())
            self.assertEqual(changed, set(), key)

    def test_nothing_is_added_before_it_is_chosen(self):
        self.assertEqual(tool("status").stdout.strip(), "not installed")
        self.assertEqual(sh("dpkg --print-foreign-architectures").stdout, "")
        self.assertNotIn("contrib", sh("cat /etc/apt/sources.list /etc/apt/sources.list.d/*").stdout)
        self.assertIn("personal, non-commercial", tool("info").stdout)

    def test_install_then_remove_restores_the_system(self):
        os.chmod("/home/worker", 0o755)
        result = tool("install", secret="correct horse\n")
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)
        self.assertEqual(tool("status").stdout.strip(), "installed")
        self.assertEqual(sh("dpkg-query -W -f '${db:Status-Abbrev}' steam-installer").stdout, "ii ")
        self.assertEqual(sh("dpkg -s steam-devices").returncode, 1)
        # Nothing by Valve is on the disk yet: Debian's package only holds the downloader.
        self.assertEqual(sh("find / -xdev -name 'bootstraplinux*' -o -xdev -name 'steam_*.tar.gz'").stdout, "")
        # Only steam-installer can come from contrib.
        self.assertIn("Candidate: (none)", sh("apt-cache policy python3-stravalib").stdout)
        # The gaming account has a password, no extra groups, and cannot read the worker's files.
        self.assertEqual(sh("id -Gn gaming").stdout.strip(), "gaming")
        self.assertTrue(sh("getent shadow gaming").stdout.split(":")[1].startswith("$"))
        self.assertNotEqual(sh("runuser -u gaming -- cat /home/worker/client.txt").returncode, 0)
        self.assertEqual(sh("runuser -u worker -- cat /home/worker/client.txt").stdout, "secret\n")
        self.assertNotEqual(sh("runuser -u worker -- ls /home/gaming").returncode, 0)
        # It may not schedule jobs, which would run while it is logged out. Others still may.
        self.assertIn("not allowed", sh("runuser -u gaming -- crontab -l").stderr)
        self.assertIn("no crontab for worker", sh("runuser -u worker -- crontab -l").stderr)
        self.assertIn("already installed", tool("install", secret="correct horse\n").stderr)
        # A routine cleanup must not take libraries that Steam needs.
        self.assertEqual(sh("apt-get -s autoremove | grep ^Remv").stdout, "")

        # Removal must not depend on anything in the account's home folder, where a game can delete it.
        self.assertEqual(sh("runuser -u gaming -- find /home/gaming -mindepth 1 -delete").returncode, 0)
        result = tool("remove", "--delete-games")
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)
        self.compare(self.before, snapshot())

    def test_games_are_kept_unless_deletion_is_asked_for(self):
        pathlib.Path("/etc/cron.deny").write_text("someone\n")  # the user's own list, which must come back unchanged
        self.before = snapshot()
        self.assertEqual(tool("install", secret="correct horse\n").returncode, 0)
        save = pathlib.Path("/home/gaming/save.dat")
        save.write_text("level 9")
        self.assertEqual(tool("remove").returncode, 0)
        self.assertEqual(tool("status").stdout.strip(), "not installed, games kept")
        self.assertEqual(sh("getent shadow gaming").stdout.split(":")[7], "1")
        self.assertEqual(tool("install", secret="another password\n").returncode, 0)
        self.assertEqual(save.read_text(), "level 9")
        self.assertEqual(sh("getent shadow gaming").stdout.split(":")[7], "")
        self.assertEqual(tool("remove", "--delete-games").returncode, 0)
        self.compare(self.before, snapshot())

    def test_a_failed_install_is_undone(self):
        pathlib.Path("/usr/sbin/chpasswd").rename("/usr/sbin/chpasswd.off")
        try:
            result = tool("install", secret="correct horse\n")
        finally:
            pathlib.Path("/usr/sbin/chpasswd.off").rename("/usr/sbin/chpasswd")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Gaming was not added", result.stderr)
        self.compare(self.before, snapshot())

    def test_an_interrupted_install_can_be_removed(self):
        process = subprocess.Popen([TOOL, "install"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                   start_new_session=True)
        process.stdin.write("correct horse\n")
        process.stdin.close()
        unpacked = 0
        for line in process.stdout:
            unpacked += line.startswith("Unpacking")
            if unpacked == 10:
                os.killpg(process.pid, 9)
                break
        process.wait()
        self.assertIn("incomplete", tool("status").stdout)
        self.assertNotEqual(sh("dpkg --audit").stdout, "")
        self.assertIn("cut short", tool("install", secret="correct horse\n").stderr)
        result = tool("remove", "--delete-games")
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)
        self.compare(self.before, snapshot())

    def test_software_the_user_added_later_survives(self):
        self.assertEqual(tool("install", secret="correct horse\n").returncode, 0)
        self.assertEqual(sh("apt-get install -y --no-install-recommends mesa-utils-bin:i386 zenity").returncode, 0)
        result = tool("remove", "--delete-games")
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)
        self.assertIn("32-bit support stays", result.stdout)
        for package in ("mesa-utils-bin:i386", "zenity"):
            self.assertEqual(sh(f"dpkg-query -W -f '${{db:Status-Abbrev}}' {package}").stdout, "ii ", package)
        self.assertNotEqual(sh("dpkg-query -W -f '${db:Status-Abbrev}' steam-installer").stdout, "ii ")
        self.assertEqual(sh("apt-get check").returncode, 0)

    def test_the_login_screen_opens_only_behind_a_locked_desktop(self):
        # Stand-ins for logind and the display manager, which a container does not have.
        fakes = pathlib.Path("/tmp/fakes")
        fakes.mkdir()
        shutil.chown(fakes, "worker")
        script(fakes / "loginctl", """cd /tmp/fakes
            case $1 in
            show-user) echo $SESSION ;;
            lock-session) echo lock $2 >> calls ;;
            show-session) echo >> asked; [ $(wc -l < asked) -ge $LOCKS_AT ] && echo yes || echo no ;;
            esac""")
        script(fakes / "dbus-send", "echo switch >> /tmp/fakes/calls")

        def play(session, locks_at):
            for name in ("asked", "calls"):
                (fakes / name).unlink(missing_ok=True)
            result = sh(f"runuser -u worker -- env PATH={fakes}:$PATH SESSION={session} LOCKS_AT={locks_at} {TOOL} play")
            return result, sh(f"cat {fakes}/calls").stdout.splitlines()

        STATE.mkdir()
        (STATE / "state.json").write_text(json.dumps({"finished": True}))
        try:
            result, calls = play(session="7", locks_at=3)
            self.assertEqual((result.returncode, calls), (0, ["lock 7", "switch"]), result.stderr)
            for session, expected in (("7", ["lock 7"]), ("", [])):
                result, calls = play(session, locks_at=1000)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("did not lock", result.stderr)
                self.assertEqual(calls, expected)
        finally:
            shutil.rmtree(STATE)

    def test_refusals_change_nothing(self):
        self.assertIn("at least 8", tool("install", secret="short\n").stderr)
        self.assertIn("not installed", tool("remove").stderr)
        sh("useradd --create-home gaming")
        try:
            self.assertIn("did not make", tool("install", secret="correct horse\n").stderr)
            self.assertIn("left alone", tool("remove", "--delete-games").stderr)
            self.assertTrue(pwd.getpwnam("gaming"))
        finally:
            sh("userdel --remove gaming")
        self.assertIn("administrator", sh(f"runuser -u worker -- {TOOL} install").stderr)
        self.compare(self.before, snapshot())

    def setUp(self):
        self.before = snapshot()


if __name__ == "__main__":
    unittest.main(verbosity=2)
