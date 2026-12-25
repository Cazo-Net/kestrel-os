#!/usr/bin/env python3
"""Which kernels older-linux installs and removes. It changes nothing on this computer. Needs python3-apt."""
import importlib.machinery
import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock

TOOL = pathlib.Path(__file__).parents[1] / "includes/usr/lib/valcon/older-linux"
loader = importlib.machinery.SourceFileLoader("older_linux", str(TOOL))
older = importlib.util.module_from_spec(importlib.util.spec_from_loader("older_linux", loader))
loader.exec_module(older)
older.apt_pkg.init_system()


def name(number):
    return f"linux-image-6.12.{number}+deb13-amd64"


def kernel(number, here=False, there=True):
    return name(number), f"6.12.{number}-1" if here else None, f"6.12.{number}-1" if there else None


NEWEST = "7.3.8+deb13-amd64"


class Choice(unittest.TestCase):
    def test_a_newer_one_replaces_the_old(self):
        self.assertEqual(older.choose([kernel(99), kernel(122, here=True), kernel(125)], NEWEST), (name(125), [name(122)]))

    def test_nothing_newer(self):
        self.assertEqual(older.choose([kernel(117), kernel(122, here=True)], NEWEST), (None, []))

    def test_debian_no_longer_offers_ours(self):
        self.assertEqual(older.choose([kernel(117), kernel(122, here=True, there=False)], NEWEST), (None, []))

    def test_the_running_one_stays(self):
        kernels = [kernel(122, here=True), kernel(125)]
        self.assertEqual(older.choose(kernels, "6.12.122+deb13-amd64"), (name(125), []))

    def test_the_one_that_ran_goes_later(self):
        kernels = [kernel(122, here=True), kernel(125, here=True)]
        self.assertEqual(older.choose(kernels, NEWEST), (None, [name(122)]))
        self.assertEqual(older.choose(kernels, "6.12.122+deb13-amd64"), (None, []))

    def test_removed_by_the_owner(self):
        self.assertEqual(older.choose([kernel(122), kernel(125)], NEWEST), (None, []))

    def test_undone_version_is_not_offered(self):
        self.assertEqual(older.choose([kernel(122, here=True), kernel(125, there=False)], NEWEST), (None, []))

    def test_only_debian_13s_kernels(self):
        self.assertTrue(older.NAME.fullmatch(name(122)))
        for other in ("linux-image-7.3.8+deb13-amd64", "linux-image-6.12.122+deb13-rt-amd64", "linux-image-6.12.122+deb13-amd64-dbg", "linux-image-amd64"):
            self.assertFalse(older.NAME.fullmatch(other), other)


class ModuleLists(unittest.TestCase):
    """A power cut soon after depmod leaves its lists empty. Seen in a virtual machine: the initrd that the repair
    then made for Linux 7.3.8 had no drivers, and that Linux was the first entry of the start menu."""

    def test_empty_or_missing_lists_are_found(self):
        with tempfile.TemporaryDirectory() as folder:
            for version, order, lists in (("6.12.122+deb13-amd64", "kernel/a.ko.xz\n", "kernel/a.ko.xz:\n"),
                                          ("7.3.8+deb13-amd64", "kernel/a.ko.xz\n", ""),
                                          ("7.4.1+deb13-amd64", "kernel/a.ko.xz\n", None),
                                          ("7.2.9+deb13-amd64", None, "")):      # what a removed kernel left
                (pathlib.Path(folder) / version).mkdir()
                for file, text in (("modules.order", order), ("modules.dep", lists)):
                    if text is not None:
                        (pathlib.Path(folder) / version / file).write_text(text)
            self.assertEqual(older.lists_lost(folder), ["7.3.8+deb13-amd64", "7.4.1+deb13-amd64"])

    def test_no_kernels_at_all(self):
        self.assertEqual(older.lists_lost("/nonexistent"), [])

    def test_an_initrd_that_could_not_be_made_is_tried_again(self):
        """After depmod the lists are there, so only a mark still says that the initrd is wrong."""
        with tempfile.TemporaryDirectory() as top:
            folder, boot, marks = (pathlib.Path(top) / name for name in ("modules", "boot", "marks"))
            (folder / NEWEST).mkdir(parents=True)
            (folder / NEWEST / "modules.order").write_text("kernel/a.ko.xz\n")
            boot.mkdir()
            (boot / f"initrd.img-{NEWEST}").write_text("without drivers")
            ran = []

            def run(argv, **_):
                ran.append(argv)
                if argv[0] == "depmod":
                    (folder / NEWEST / "modules.dep").write_text("kernel/a.ko.xz:\n")
                return mock.Mock(returncode=results.pop(0) if argv[0] == "update-initramfs" else 0)
            results = [1, 0]        # /boot was full the first time
            with mock.patch.object(older.subprocess, "run", run):
                for _ in range(3):
                    older.make_lists_again(str(folder), str(boot), str(marks))
            self.assertEqual([argv[0] for argv in ran], ["depmod", "update-initramfs", "update-initramfs"])
            self.assertEqual(ran[-1], ["update-initramfs", "-u", "-k", NEWEST])
            self.assertEqual(list(marks.iterdir()), [])


class Menu(unittest.TestCase):
    """A power cut within a second after update-grub leaves the old start menu on the disk, while dpkg has the new
    Linux as installed. Seen in a virtual machine: the next automatic updates left the menu without Linux 7.3.8."""

    def boot(self, folder, menu, files):
        (pathlib.Path(folder) / "grub").mkdir()
        if menu is not None:
            (pathlib.Path(folder) / "grub/grub.cfg").write_text(menu)
        for name in files:
            (pathlib.Path(folder) / name).write_text("x")

    def test_a_kernel_with_its_initrd_that_the_menu_lacks(self):
        old = "\tlinux\t/vmlinuz-6.12.122+deb13-amd64 root=UUID=1 ro quiet\n\tinitrd\t/initrd.img-6.12.122+deb13-amd64\n"
        files = ["vmlinuz-6.12.122+deb13-amd64", "initrd.img-6.12.122+deb13-amd64", "vmlinuz-7.3.8+deb13-amd64", "initrd.img-7.3.8+deb13-amd64",
                 "vmlinuz-7.4.1+deb13-amd64", "config-7.3.8+deb13-amd64"]      # 7.4.1 has no initrd yet: the menu must not start it
        with tempfile.TemporaryDirectory() as folder:
            self.boot(folder, old, files)
            self.assertEqual(older.not_in_menu(folder), ["7.3.8+deb13-amd64"])

    def test_a_complete_menu(self):
        both = "linux /boot/vmlinuz-7.3.8+deb13-amd64 root=UUID=1 ro\nlinux /boot/vmlinuz-6.12.122+deb13-amd64 root=UUID=1 ro\n"
        with tempfile.TemporaryDirectory() as folder:
            self.boot(folder, both, ["vmlinuz-6.12.122+deb13-amd64", "initrd.img-6.12.122+deb13-amd64", "vmlinuz-7.3.8+deb13-amd64", "initrd.img-7.3.8+deb13-amd64"])
            self.assertEqual(older.not_in_menu(folder), [])

    def test_no_menu_of_grub(self):
        with tempfile.TemporaryDirectory() as folder:
            self.boot(folder, None, ["vmlinuz-7.3.8+deb13-amd64", "initrd.img-7.3.8+deb13-amd64"])
            self.assertEqual(older.not_in_menu(folder), [])


if __name__ == "__main__":
    unittest.main()
