#!/usr/bin/env python3
"""What older-linux and the start menu do when many versions of Linux came, /boot was full or an update was cut off. apt and
dpkg really run here, with small packages that have the names of Debian's kernels. As root, in a throwaway container only."""
import importlib.machinery
import importlib.util
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

INCLUDES = pathlib.Path(__file__).resolve().parents[1] / "includes"
loader = importlib.machinery.SourceFileLoader("older_linux", str(INCLUDES / "usr/lib/valcon/older-linux"))
older = importlib.util.module_from_spec(importlib.util.spec_from_loader("older_linux", loader))
loader.exec_module(older)
BOOT = pathlib.Path("/boot")
FULL, CUT = pathlib.Path("/tmp/full"), pathlib.Path("/tmp/cut")
UNPACKED = pathlib.Path("/tmp/unpacked")     # the package that the power goes at, before its files are all there
UNPACK = "#!/bin/sh\n[ \"$(cat /tmp/unpacked 2>/dev/null)\" != $DPKG_MAINTSCRIPT_PACKAGE ] || { rm /tmp/unpacked; kill -9 $PPID; }\n"
# Debian's packages do the same: the kernel comes first, then its initrd.
SETUP = """#!/bin/sh
set -e
touch /boot/vmlinuz-{core}
[ ! -e /tmp/cut ] || {{ rm /tmp/cut; kill -9 $PPID; exit 1; }}
[ ! -e /tmp/full ] || {{ echo "No space left on device"; exit 1; }}
touch /boot/initrd.img-{core}
"""
REMOVE = "#!/bin/sh\nrm -f /boot/vmlinuz-{core} /boot/initrd.img-{core}\n"
# linux-base is not in the test's container.
LINUX_VERSION = """#!/bin/sh
case "$*" in
	list) for file in /boot/vmlinuz-*; do echo "${file#/boot/vmlinuz-}"; done ;;
	sort) sort -V ;;
	"sort --reverse") sort -rV ;;
	*) exit 1 ;;
esac
"""


def run(*command, check=True):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          env={**os.environ, "LC_ALL": "C.UTF-8", "DEBIAN_FRONTEND": "noninteractive"})
    if check and done.returncode:
        raise AssertionError(f"{' '.join(map(str, command))}: {done.stdout}")
    return done.stdout


def core(version):
    return f"{version}+deb13-amd64"


class KernelUpdates(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.archive = pathlib.Path(folder.name)
        self.archive.chmod(0o755)
        for file in pathlib.Path("/etc/apt/sources.list.d").iterdir():
            file.unlink()
        pathlib.Path("/etc/apt/sources.list").write_text(f"deb [trusted=yes] file:{self.archive} ./\n")
        self.addCleanup(run, "sh", "-c", "rm -rf /tmp/cut /tmp/full /tmp/unpacked /boot/vmlinuz-* /boot/initrd.img-*; dpkg --configure -a; "
                        "dpkg --purge --force-all $(dpkg-query -W -f '${Package}\\n' 'linux-image*' 'linux-modules*' 'linux-headers*'); true")
        self.told = mock.Mock()
        patch = mock.patch.object(older, "tell", self.told)
        patch.start()
        self.addCleanup(patch.stop)
        tool = pathlib.Path("/usr/local/bin/linux-version")
        tool.write_text(LINUX_VERSION)
        tool.chmod(0o755)
        self.addCleanup(tool.unlink)
        self.offer("7.3.8", "6.12.122")
        run("apt-get", "-y", "install", "linux-image-amd64", "linux-headers-amd64", f"linux-image-{core('6.12.122')}")

    def package(self, name, version, needs="", **scripts):
        build = pathlib.Path(tempfile.mkdtemp())
        build.chmod(0o755)
        (build / "DEBIAN").mkdir()
        (build / "DEBIAN/control").write_text(f"Package: {name}\nVersion: {version}\nArchitecture: amd64\nMaintainer: Test <test@localhost>\nSection: kernel\n"
                                              f"{f'Depends: {needs}' + chr(10) if needs else ''}Description: for a test\n")
        for script, text in scripts.items():
            (build / "DEBIAN" / script).write_text(text)
            (build / "DEBIAN" / script).chmod(0o755)
        run("dpkg-deb", "--build", build, self.archive / f"{name}_{version}_amd64.deb")

    def offer(self, newest, second):
        """Put a newer version of both kernels in the archive."""
        here = core(newest)
        self.package(f"linux-modules-{here}", newest, preinst=UNPACK)
        self.package(f"linux-image-{here}", newest, f"linux-modules-{here}", postinst=SETUP.format(core=here), postrm=REMOVE.format(core=here))
        self.package("linux-image-amd64", newest, f"linux-image-{here}")
        self.package(f"linux-headers-{newest}+deb13-common", newest)
        self.package(f"linux-headers-{here}", newest, f"linux-headers-{newest}+deb13-common")
        self.package("linux-headers-amd64", newest, f"linux-headers-{here}")
        here = core(second)
        self.package(f"linux-image-{here}", second, preinst=UNPACK, postinst=SETUP.format(core=here), postrm=REMOVE.format(core=here))
        lists = ""
        for file in sorted(self.archive.glob("*.deb")):
            lists += f"{run('dpkg-deb', '--field', file)}Filename: ./{file.name}\nSize: {file.stat().st_size}\nSHA256: {run('sha256sum', file).split()[0]}\n\n"
        (self.archive / "Packages").write_text(lists)
        (self.archive / "Release").write_text(f"Origin: Debian\nSuite: test\nCodename: test\nArchitectures: amd64\nSHA256:\n"
                                              f" {run('sha256sum', self.archive / 'Packages').split()[0]} {(self.archive / 'Packages').stat().st_size} Packages\n")
        run("apt-get", "update")

    def upgrade(self):
        """What "Install updates" in Valcon Settings does first."""
        return run("apt-get", "-y", "--with-new-pkgs", "upgrade", check=False)

    def older_linux(self):
        with mock.patch.dict(os.environ), mock.patch.object(older.sys, "argv", ["older-linux"]):
            return older.main()

    def versions(self, part="image"):
        """The versions that are completely installed."""
        lines = run("dpkg-query", "-W", "-f", "${db:Status-Abbrev} ${Package}\n", f"linux-{part}-[0-9]*").splitlines()
        return {name.split("-")[2].removesuffix("+deb13") for state, name in map(str.split, lines) if state == "ii"}

    def starts(self):
        """The versions that the first entry of the start menu and "Valcon OS with the older Linux" would start."""
        first = run("sh", "-c", f'. {INCLUDES}/etc/default/grub.d/valcon-complete-linux.cfg; echo "$GRUB_TOP_LEVEL"').strip()
        script = (INCLUDES / "etc/grub.d/43_valcon-older-linux").read_text().replace("/etc/grub.d/10_linux", f"{self.archive}/10_linux")
        entry = self.archive / "10_linux"
        entry.write_text("#!/bin/sh\necho \"menuentry 'x' {\"\necho \"linux $GRUB_TOP_LEVEL\"\necho '}'\n")
        entry.chmod(0o755)
        second = run("sh", "-c", script).split("linux /boot/vmlinuz-")
        return first.removeprefix("/boot/vmlinuz-").split("+")[0], second[1].split("+")[0] if len(second) > 1 else None

    def test_old_versions_go(self):
        for number in range(1, 6):
            self.offer(f"7.3.{8 + number}", f"6.12.{122 + number}")
            self.upgrade()
            self.assertEqual(self.older_linux(), 0)
            newest = f"7.3.{8 + number}"
            self.assertIn(newest, self.versions())
            self.assertLessEqual(len(self.versions()), 3)     # two of the newest Linux, and the older one
            self.assertIn(f"6.12.{122 + number}", self.versions())
            for part in ("modules", "headers"):
                self.assertEqual(self.versions(part), {v for v in self.versions() if v.startswith("7.")})
            self.assertEqual(self.starts(), (newest, f"6.12.{122 + number}"))
        self.told.assert_not_called()

    def test_boot_is_full(self):
        self.offer("7.3.9", "6.12.123")
        FULL.touch()
        self.assertIn("No space left", self.upgrade())
        for _day in range(2):
            self.assertNotEqual(self.older_linux(), 0)
            # The new kernel is there without its initrd, so the menu goes on with the one before.
            self.assertTrue((BOOT / f"vmlinuz-{core('7.3.9')}").exists())
            self.assertEqual((self.versions(), self.starts()), ({"7.3.8", "6.12.122"}, ("7.3.8", "6.12.122")))
        self.assertEqual(self.told.call_count, 2)
        FULL.unlink()
        self.assertEqual(self.older_linux(), 0)
        self.assertEqual((self.versions(), self.starts()), ({"7.3.8", "7.3.9", "6.12.123"}, ("7.3.9", "6.12.123")))
        self.assertEqual(self.told.call_count, 2)

    def test_boot_gets_full_with_the_older_linux(self):
        self.offer("7.3.9", "6.12.123")
        self.upgrade()
        FULL.touch()
        self.assertNotEqual(self.older_linux(), 0)
        self.assertEqual(self.starts(), ("7.3.9", None))     # no entry that can't start
        self.assertEqual(self.told.call_count, 1)
        FULL.unlink()
        self.assertEqual(self.older_linux(), 0)
        self.assertEqual(self.starts(), ("7.3.9", "6.12.123"))

    def test_an_update_that_was_cut_off(self):
        self.offer("7.3.9", "6.12.123")
        CUT.touch()
        self.upgrade()
        self.assertEqual(self.starts(), ("7.3.8", "6.12.122"))
        self.assertIn("dpkg was interrupted", self.upgrade())     # apt does nothing more by itself
        self.assertEqual(self.older_linux(), 0)
        self.assertEqual((self.versions(), self.starts()), ({"7.3.8", "7.3.9", "6.12.123"}, ("7.3.9", "6.12.123")))
        self.told.assert_not_called()

    def cut_off_while_unpacking(self, package, change, starts):
        UNPACKED.write_text(f"linux-{package}+deb13-amd64\n")
        change()
        self.assertIn("must be reinstalled", run("dpkg", "--audit", check=False))
        self.assertEqual(self.starts(), starts)
        self.assertEqual(self.older_linux(), 0)
        self.assertEqual(run("dpkg", "--audit"), "")
        self.upgrade()
        self.assertEqual((self.versions(), self.starts()), ({"7.3.8", "7.3.9", "6.12.123"}, ("7.3.9", "6.12.123")))

    def test_the_newest_was_cut_off_while_unpacking(self):
        self.offer("7.3.9", "6.12.123")
        self.cut_off_while_unpacking("modules-7.3.9", self.upgrade, ("7.3.8", "6.12.122"))

    def test_the_older_was_cut_off_while_unpacking(self):
        self.offer("7.3.9", "6.12.123")
        self.upgrade()
        self.cut_off_while_unpacking("image-6.12.123", self.older_linux, ("7.3.9", None))


if __name__ == "__main__":
    unittest.main()
