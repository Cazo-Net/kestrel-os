#!/usr/bin/env python3
"""Root's terminal looks like the user's, on every way there, and takes nothing from the user's files.

Runs as root in a throwaway container: it changes /root/.bashrc and passwords, and really types sudo and su.
"""
import os
import pathlib
import pty
import re
import select
import shutil
import subprocess
import time
import unittest

COMMON = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = pathlib.Path("/usr/lib/valcon/root-terminal")
USER, PASSWORD, ROOT_PASSWORD = "worker", "of the user", "of root"
ROOT_PROMPT = "\x1b[1;31mroot \x1b[0m\x1b[1m~\x1b[0;2m"
USER_PROMPT = "\x1b[1m~\x1b[0;2m"


class Terminal:
    """A real terminal in which the user's bash runs."""

    def __init__(self):
        self.pid, self.fd = pty.fork()
        if not self.pid:
            os.chdir("/home/" + USER)
            env = {"HOME": "/home/" + USER, "USER": USER, "LOGNAME": USER, "SHELL": "/bin/bash", "TERM": "xterm-256color", "LANG": "C.UTF-8",
                   "PATH": "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "XDG_CONFIG_HOME": f"/home/{USER}/.config"}
            os.execvpe("setpriv", ["setpriv", "--reuid", USER, "--regid", USER, "--init-groups", "bash"], env)
        self.expect(USER_PROMPT)

    def expect(self, *texts, seconds=20):
        got, end = "", time.monotonic() + seconds
        while time.monotonic() < end:
            if select.select([self.fd], [], [], .2)[0]:
                got += os.read(self.fd, 65536).decode(errors="replace")
            elif all(t in got for t in texts):
                return got
        raise AssertionError(f"{texts!r} did not come, but: {got!r}")

    def type(self, line, *texts):
        os.write(self.fd, line.encode() + b"\n")
        return self.expect(*texts)

    def close(self):
        os.close(self.fd)
        os.waitpid(self.pid, 0)


class RootTerminal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        shutil.copytree(COMMON / "includes/usr/share/valcon", "/usr/share/valcon", dirs_exist_ok=True)
        SCRIPT.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(COMMON / "includes/usr/lib/valcon/root-terminal", SCRIPT)
        shutil.copy("/usr/share/base-files/dot.bashrc", "/root/.bashrc")
        shutil.copy("/usr/share/base-files/dot.profile", "/root/.profile")
        for _ in range(2):    # an image has it already when an update brings it once more
            subprocess.run([SCRIPT], check=True)
        subprocess.run(["chpasswd"], input=f"{USER}:{PASSWORD}\nroot:{ROOT_PASSWORD}\n", text=True, check=True)
        pathlib.Path("/etc/sudoers.d/worker").write_text(f"{USER} ALL=(ALL) ALL\nDefaults timestamp_timeout=0\n")
        home = pathlib.Path("/home", USER)
        (home / ".bashrc").write_text(". /usr/share/valcon/bashrc\n")
        # Everything here belongs to the user, so none of it may reach root.
        (home / ".config/valcon").mkdir(parents=True, exist_ok=True)
        shutil.chown(home / ".config/valcon", USER, USER)

    def test_once(self):
        self.assertEqual(pathlib.Path("/root/.bashrc").read_text().count(". /usr/share/valcon/bashrc"), 1)

    def test_every_way_to_root(self):
        for command, password in (("sudo -i", PASSWORD), ("sudo -s", PASSWORD), ("sudo su", PASSWORD), ("sudo su -", PASSWORD),
                                  ("sudo bash", PASSWORD), ("su", ROOT_PASSWORD), ("su -", ROOT_PASSWORD)):
            with self.subTest(command):
                terminal = Terminal()
                try:
                    terminal.type(command, "assword")
                    terminal.type(password, "\x1b[1;31mroot ")
                    terminal.type("cd", ROOT_PROMPT)
                    self.assertIn("uid=0(root)", terminal.type("id", ROOT_PROMPT))
                    terminal.type("mkdir -p /tmp/look/folder; ls /tmp/look", "\x1b[01;34mfolder")
                    terminal.type("complete -p -D", "_comp_complete_load")
                    terminal.type("exit", USER_PROMPT)
                finally:
                    terminal.close()

    def test_the_users_settings_stay_out(self):
        settings = pathlib.Path("/home", USER, ".config/valcon/terminal.conf")
        settings.write_text("PROMPT=minimal\n")
        try:
            out = subprocess.run(["bash", "-c", ". /usr/share/valcon/bashrc; echo style=$__valcon_style"], capture_output=True, text=True,
                                 env={**os.environ, "TERM": "xterm", "HOME": f"/home/{USER}", "XDG_CONFIG_HOME": f"/home/{USER}/.config"}).stdout
            self.assertEqual(out, "style=\n")
        finally:
            settings.unlink()

    def test_a_command_gets_no_prompt(self):
        done = subprocess.run(["sudo", "-i", "sh", "-c", "echo one"], capture_output=True, text=True, env={**os.environ, "TERM": "xterm"})
        # Without a network and a terminal, sudo and Debian's /root/.profile have something to say themselves.
        self.assertEqual((done.stdout, re.sub(r"(sudo|mesg): .*\n", "", done.stderr)), ("one\n", ""))


if __name__ == "__main__":
    unittest.main()
