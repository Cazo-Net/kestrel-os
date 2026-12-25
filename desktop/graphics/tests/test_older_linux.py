#!/usr/bin/env python3
"""Which kernels older-linux installs and removes. It changes nothing on this computer. Needs python3-apt."""
import importlib.machinery
import importlib.util
import pathlib
import unittest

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


if __name__ == "__main__":
    unittest.main()
