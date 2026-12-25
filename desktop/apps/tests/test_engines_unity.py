#!/usr/bin/env python3
"""Tests of Unity Hub's part of the store: python3 test_engines_unity.py

A small server here stands in for Unity's, with a key and a package that are made here. So this shows what Valcon does with
apt, not that Unity's own Hub works. The second half changes the system, so it only runs as root in a throwaway container.
"""
import functools
import hashlib
import http.server
import os
import pathlib
import re
import resource
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
LIB = HERE.parents[1] / "includes/usr/lib/valcon-apps"
sys.path[:0] = [str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"), str(HERE.parents[2] / "tests")]

from addon_case import AddonCase, sh
from valcon_apps import addon
from valcon_apps.addon import Problem
from valcon_engines import unity

CONTAINER = pathlib.Path("/.dockerenv").exists() and os.geteuid() == 0


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


class Maker:
    """Stands in for Unity: a key, and a package source that is signed with it."""

    def __init__(self, case):
        self.place = pathlib.Path(case.enterContext(tempfile.TemporaryDirectory()))
        self.place.chmod(0o755)
        self.home, self.site = self.place / "gpg", self.place / "linux"
        self.home.mkdir(mode=0o700)
        (self.site / "keys").mkdir(parents=True)
        case.addCleanup(subprocess.run, ["gpgconf", "--homedir", self.home, "--kill", "all"])
        self.fingerprint = self.new_key("maker")
        self.publish("maker")
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=self.place))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        case.addCleanup(server.server_close)
        case.addCleanup(server.shutdown)
        self.address = f"http://127.0.0.1:{server.server_port}/linux/"
        case.enterContext(mock.patch.multiple(unity, SITE=self.address, FINGERPRINT=self.fingerprint))

    def gpg(self, *args, given=None):
        return subprocess.run(["gpg", "--homedir", self.home, "--batch", "--pinentry-mode", "loopback", "--passphrase", "", *args],
                              input=given, capture_output=True, check=True).stdout

    def new_key(self, name):
        self.gpg("--quick-gen-key", name, "rsa3072", "sign", "never")
        return re.search(r"^fpr:+(\w+):", self.gpg("--list-keys", "--with-colons", name).decode(), re.M)[1]

    def publish(self, *names):
        (self.site / "keys/public").write_bytes(self.gpg("--armor", "--export", *names))

    def package(self, name, version, script="", depends=""):
        tree = pathlib.Path(tempfile.mkdtemp(dir=self.place))
        tree.chmod(0o755)
        files = {"DEBIAN/control": f"Package: {name}\nVersion: {version}\nArchitecture: amd64\nMaintainer: Test <test@localhost>\n"
                                   + (f"Depends: {depends}\n" if depends else "") + "Description: stand-in\n",
                 f"usr/bin/{name}": "#!/bin/sh\nulimit -n\necho \"$@\"\n",
                 f"usr/share/applications/{name}.desktop": f"[Desktop Entry]\nType=Application\nName=Unity Hub\nExec=/usr/bin/{name} %U\n"
                                                           "MimeType=x-scheme-handler/unityhub;\n"}
        if script:
            files["DEBIAN/postinst"] = "#!/bin/sh\nset -e\n" + script
        for path, text in files.items():
            (tree / path).parent.mkdir(parents=True, exist_ok=True)
            (tree / path).write_text(text)
            (tree / path).chmod(0o755 if text.startswith("#!") else 0o644)
        pool = self.site / "repos/deb/pool"
        pool.mkdir(parents=True, exist_ok=True)
        subprocess.run(["dpkg-deb", "--build", "--root-owner-group", tree, pool / f"{name}.deb"], check=True, capture_output=True)

    def sign(self, name="maker"):
        root = self.site / "repos/deb"
        listed = ""
        for file in sorted(root.glob("pool/*.deb")):
            control = subprocess.run(["dpkg-deb", "--field", file], capture_output=True, text=True, check=True).stdout
            listed += (f"{control}Filename: pool/{file.name}\nSize: {file.stat().st_size}\n"
                       f"SHA256: {hashlib.sha256(file.read_bytes()).hexdigest()}\n\n")
        folder = root / "dists/stable"
        (folder / "main/binary-amd64").mkdir(parents=True, exist_ok=True)
        (folder / "main/binary-amd64/Packages").write_text(listed)
        release = ("Origin: Unity\nSuite: stable\nCodename: stable\nArchitectures: amd64\nComponents: main\nDate: Thu, 24 Dec 2026 10:00:00 UTC\n"
                   f"SHA256:\n {hashlib.sha256(listed.encode()).hexdigest()} {len(listed.encode())} main/binary-amd64/Packages\n")
        (folder / "InRelease").write_bytes(self.gpg("--local-user", name, "--clearsign", given=release.encode()))


class Key(unittest.TestCase):
    def setUp(self):
        self.maker = Maker(self)

    def refused(self):
        with self.assertRaisesRegex(Problem, "another key"):
            unity.fetch_key()

    def test_the_right_key(self):
        self.assertEqual(unity.fetch_key(), self.maker.gpg("--export", "maker"))

    def test_another_key(self):
        self.maker.new_key("stranger")
        self.maker.publish("stranger")
        self.refused()

    def test_a_second_key_beside_the_right_one(self):
        self.maker.new_key("stranger")
        self.maker.publish("maker", "stranger")
        self.refused()

    def test_the_right_one_only_inside_another(self):
        """apt would trust all of a key, so it must be the key itself that has the fingerprint, not a part of it."""
        self.maker.gpg("--quick-add-key", self.maker.fingerprint, "rsa3072", "sign", "never")
        part = re.findall(r"^fpr:+(\w+):", self.maker.gpg("--list-keys", "--with-colons", "maker").decode(), re.M)[1]
        self.maker.publish("maker")
        with mock.patch.object(unity, "FINGERPRINT", part):
            self.refused()

    def test_a_page_instead_of_a_key(self):
        (self.maker.site / "keys/public").write_text("<html>Sign in to this network</html>")
        self.refused()

    def test_no_answer(self):
        (self.maker.site / "keys/public").unlink()
        with self.assertRaisesRegex(Problem, "Can't get Unity's key"):
            unity.fetch_key()


class Around(unittest.TestCase):
    def test_other_entries_for_the_same_source(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            line = "deb [signed-by=/usr/share/keyrings/Unity_Technologies_ApS.gpg] https://hub.unity3d.com/linux/repos/deb stable main\n"
            for name, text in {"unityhub.list": line, "off.list": "# " + line, "unityhub.sources.bak": line, "debian.list": "deb https://deb.debian.org/debian trixie main\n",
                               "beta.sources": "Types: deb\nURIs: https://hub.unity3d.com/linux/repos/deb\nSuites: unstable\n", "unityhub.sources": line}.items():
                (folder / name).write_text(text)
            with mock.patch.multiple(unity, SOURCES=folder, SOURCE=folder / "unityhub.sources"):
                self.assertEqual({path.name for path in unity.strays()}, {"unityhub.list", "beta.sources"})

    def test_start_raises_the_limit_of_open_files(self):
        limits = resource.getrlimit(resource.RLIMIT_NOFILE)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_NOFILE, limits)
        resource.setrlimit(resource.RLIMIT_NOFILE, (min(1024, limits[1]), limits[1]))
        link = "unityhub://login/?code=a b;c"
        with mock.patch.object(unity, "version", return_value="4.0.4"), mock.patch.object(unity, "fastest", side_effect=lambda *c: [*c]), \
                mock.patch("os.execvp") as run:
            unity.start([link])
        run.assert_called_once_with("unityhub", ["unityhub", link])
        self.assertEqual(resource.getrlimit(resource.RLIMIT_NOFILE)[0], min(unity.FILES, limits[1]))

    def test_words_for_a_password_that_was_not_given(self):
        with mock.patch("os.geteuid", return_value=1000), mock.patch("subprocess.run", return_value=mock.Mock(returncode=126)) as run:
            with self.assertRaisesRegex(Problem, "password"):
                unity.install()
        self.assertEqual(run.call_args[0][0][::2], ["/usr/bin/pkexec", "install"])


@unittest.skipUnless(CONTAINER, "changes the system, so only as root in a throwaway container")
class Install(AddonCase):
    def setUp(self):
        self.maker = Maker(self)
        self.maker.package("unityhub", "4.0.4")
        self.maker.package("coreutils", "99")
        self.maker.package("extra", "1")
        self.maker.sign()
        self.enterContext(mock.patch.object(addon, "is_live", return_value=False))
        unity.refresh_entries()  # a list that any package with a menu entry writes again
        super().setUp()

    def gone(self):
        self.same_as(self.before)
        self.assertEqual(sh("apt-get -q update 2>&1 | grep '^E:'").stdout, "")

    def test_add_and_remove(self):
        unity.install()
        self.assertEqual(unity.version(), "4.0.4")
        policy = sh("apt-cache policy coreutils extra").stdout
        self.assertRegex(policy, r"99 -1\n")
        self.assertRegex(policy, r"extra:\n  Installed: \(none\)\n  Candidate: \(none\)")
        self.assertNotIn("coreutils", sh("apt-get -s dist-upgrade | grep ^Inst").stdout)
        self.assertIn("Exec=/usr/bin/valcon-engines start unity %U\nMimeType=x-scheme-handler/unityhub;",
                      pathlib.Path("/usr/local/share/applications/unityhub.desktop").read_text())
        self.maker.package("unityhub", "4.0.5")
        self.maker.sign()
        self.assertEqual(sh("apt-get -q update && apt-get -q -y upgrade").returncode, 0)
        self.assertEqual(unity.version(), "4.0.5")
        unity.install()  # nothing to do
        unity.remove()
        self.gone()
        with self.assertRaisesRegex(Problem, "not installed"):
            unity.remove()

    def test_package_that_adds_its_source_by_itself(self):
        line = f"deb [signed-by=/usr/share/keyrings/Unity_Technologies_ApS.gpg] {self.maker.address}repos/deb stable main"
        self.maker.package("unityhub", "4.0.4", f"echo '{line}' > /etc/apt/sources.list.d/unityhub.list\n")
        self.maker.sign()
        unity.install()
        self.assertEqual(sh("apt-get -q update 2>&1 | grep '^[EW]:' | grep -v -e deb.debian.org -e 'Some index files'").stdout, "")  # no internet in the tests' container
        unity.remove()
        self.gone()

    def test_signed_by_another(self):
        self.maker.new_key("stranger")
        self.maker.sign("stranger")
        with self.assertRaisesRegex(Problem, "not added"):
            unity.install()
        self.assertEqual(unity.version(), "")
        self.gone()

    def test_package_that_fails(self):
        self.maker.package("unityhub", "4.0.4", "exit 1\n")
        self.maker.sign()
        with self.assertRaisesRegex(Problem, "not added"):
            unity.install()
        self.gone()

    def test_source_that_the_user_added(self):
        theirs = pathlib.Path("/etc/apt/sources.list.d/unityhub.list")
        theirs.write_text(f"deb {self.maker.address}repos/deb stable main\n")
        self.addCleanup(theirs.unlink)
        with self.assertRaisesRegex(Problem, "unityhub.list"):
            unity.install()
        self.assertTrue(theirs.exists())
        self.assertFalse(unity.SOURCE.exists())

    def test_cut_short(self):
        """What the power left behind is cleared up by the next try."""
        with mock.patch.object(unity, "add_entry", side_effect=KeyboardInterrupt), mock.patch.object(unity, "take_away"), self.assertRaises(Problem):
            unity.install()
        self.assertEqual(addon.Record(unity.RECORD).status(), "incomplete")
        unity.install()
        self.assertEqual(addon.Record(unity.RECORD).status(), "installed")
        unity.remove()
        self.gone()

    def test_started_with_something_else(self):
        for args in ([], ["install", "bash"], ["--help"]):
            told = subprocess.run([sys.executable, unity.__file__, *args], capture_output=True, text=True)
            self.assertEqual((told.returncode, told.stdout), (1, ""), args)
        self.gone()


if __name__ == "__main__":
    unittest.main()
