#!/usr/bin/env python3
"""Which updates install by themselves, and what the login says about the others. Debian's own unattended-upgrade really
runs here, with Valcon's settings and three small archives that play Debian's. As root, in a throwaway container only."""
import os
import pathlib
import subprocess
import tempfile
import unittest

DESKTOP = pathlib.Path(__file__).resolve().parents[2]
ARCHIVES = {   # Origin, Label, Codename, and what a real one adds
    "trixie": ("Debian", "Debian", "trixie", ""),
    "security": ("Debian", "Debian-Security", "trixie-security", ""),
    "backports": ("Debian Backports", "Debian Backports", "trixie-backports", "NotAutomatic: yes\nButAutomaticUpgrades: yes\n"),
}
HELD_BACK = pathlib.Path("/var/lib/unattended-upgrades/kept-back")
MESSAGE = "/usr/share/unattended-upgrades/update-motd-unattended-upgrades"


def run(*command):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env={**os.environ, "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"})
    if done.returncode:
        raise AssertionError(f"{' '.join(map(str, command))}: {done.stdout}")
    return done.stdout


def package(folder, name, version, needs=""):
    build = pathlib.Path(tempfile.mkdtemp())
    (build / "DEBIAN").mkdir()
    (build / "DEBIAN/control").write_text(f"Package: {name}\nVersion: {version}\nArchitecture: amd64\nMaintainer: Test <test@localhost>\n"
                                          f"{f'Depends: {needs}' + chr(10) if needs else ''}Description: for a test\n")
    build.chmod(0o755)
    run("dpkg-deb", "--build", build, folder / f"{name}_{version}_amd64.deb")


def offer(root):
    """Write the lists of the archives, as Debian's servers have them."""
    sources = ""
    for name, (origin, label, codename, more) in ARCHIVES.items():
        folder = root / name
        lists = ""
        for file in sorted(folder.glob("*.deb")):
            fields = run("dpkg-deb", "--field", file)
            checksum = run("sha256sum", file).split()[0]
            lists += f"{fields}Filename: ./{file.name}\nSize: {file.stat().st_size}\nSHA256: {checksum}\n\n"
        (folder / "Packages").write_text(lists)
        checksum = run("sha256sum", folder / "Packages").split()[0]
        (folder / "Release").write_text(f"Origin: {origin}\nLabel: {label}\nSuite: {codename}\nCodename: {codename}\nArchitectures: amd64\n{more}"
                                        f"SHA256:\n {checksum} {(folder / 'Packages').stat().st_size} Packages\n")
        sources += f"deb [trusted=yes] file:{folder} ./\n"
    pathlib.Path("/etc/apt/sources.list").write_text(sources)
    run("apt-get", "update")


def version(name):
    return subprocess.run(["dpkg-query", "-W", "-f", "${Version}", name], capture_output=True, text=True).stdout


class AutomaticUpdates(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = pathlib.Path(folder.name)
        root.chmod(0o755)
        for name in ARCHIVES:
            (root / name).mkdir()
        for file in pathlib.Path("/etc/apt/sources.list.d").iterdir():
            file.unlink()
        for source, target in (("installer/includes/etc/apt/apt.conf.d/52valcon-security", "apt.conf.d"), ("common/archives/valcon-linux.pref", "preferences.d")):
            run("cp", DESKTOP / source, f"/etc/apt/{target}/")
        HELD_BACK.unlink(missing_ok=True)
        # unattended-upgrade goes by the alphabet, so one of these comes before the wanted part and one after it.
        old, new = root / "trixie", root / "backports"
        for name in ("test-editor", "xtest-game", "thermald", "test-library"):
            package(old, name, "1.0")
        package(root / "security", "test-library", "1.1")
        package(new, "test-editor", "2.0-1~bpo13+1")
        package(new, "xtest-game", "2.0-1~bpo13+1")
        package(new, "thermald", "2.0-1~bpo13+1", needs="test-part (= 2.0-1~bpo13+1)")   # thermald is one of the wanted parts
        package(new, "test-part", "2.0-1~bpo13+1")
        taken = root / "taken"    # what once came along with a wanted part
        taken.mkdir()
        package(taken, "test-taken", "1.0-1~bpo13+1")
        package(new, "test-taken", "1.0-1~bpo13+2")
        self.addCleanup(run, "dpkg", "--purge", "test-editor", "xtest-game", "thermald", "test-library", "test-part", "test-taken")
        run("dpkg", "--install", *old.glob("*.deb"), *taken.glob("*.deb"))
        offer(root)

    def update(self):
        said = run("unattended-upgrade", "--verbose")
        self.assertEqual([version("test-editor"), version("xtest-game")], ["1.0", "1.0"], f"these two must stay with Debian 13: {said}")
        return run("sh", MESSAGE)

    def test_nothing_is_held_back(self):
        said = self.update()
        self.assertEqual({name: version(name) for name in ("test-library", "thermald", "test-part", "test-taken")},
                         {"test-library": "1.1", "thermald": "2.0-1~bpo13+1", "test-part": "2.0-1~bpo13+1", "test-taken": "1.0-1~bpo13+2"})
        self.assertEqual(said, "", HELD_BACK.exists() and HELD_BACK.read_text())

    def test_a_security_update_that_is_held_back(self):
        run("apt-mark", "hold", "test-library")
        self.assertIn("1 updates could not be installed", self.update())
        self.assertEqual((HELD_BACK.read_text(), version("test-library"), version("thermald")), ("test-library", "1.0", "2.0-1~bpo13+1"))
        run("apt-mark", "unhold", "test-library")
        self.assertEqual((self.update(), version("test-library")), ("", "1.1"))

    def test_a_wanted_part_that_is_held_back(self):
        run("apt-mark", "hold", "thermald")
        self.assertIn("1 updates could not be installed", self.update())
        self.assertEqual((HELD_BACK.read_text(), version("thermald"), version("test-library")), ("thermald", "1.0", "1.1"))


if __name__ == "__main__":
    unittest.main()
