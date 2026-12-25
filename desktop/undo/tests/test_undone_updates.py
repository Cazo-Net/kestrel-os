#!/usr/bin/env python3
"""Which versions valcon-undo refuses after going back. It works on made-up lists of packages in a folder of its own."""
import importlib.machinery
import importlib.util
import pathlib
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
TOOL = pathlib.Path(__file__).parents[1] / "includes/usr/bin/valcon-undo"
loader = importlib.machinery.SourceFileLoader("valcon_undo", str(TOOL))
undo = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_undo", loader))
loader.exec_module(undo)


def older(number):
    return {f"linux-image-6.12.{number}+deb13-amd64": f"6.12.{number}-1"}


class Undone(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = pathlib.Path(folder.name)

    def system(self, name, packages):
        """A system with these packages, as {name: version}."""
        root = self.top / name
        (root / "var/lib/dpkg").mkdir(parents=True, exist_ok=True)
        (root / "etc/apt").mkdir(parents=True, exist_ok=True)
        (root / "var/lib/dpkg/status").write_text("\n".join(
            f"Package: {n}\nStatus: install ok installed\nArchitecture: amd64\nVersion: {v}\n" for n, v in packages.items()))
        return root

    def blocked(self, left, back):
        """What is refused after leaving one system and going back to the other."""
        new = self.system("back", back)
        undo.block_updates(self.system("left", left), new)
        return {name.removesuffix(":amd64") for name, _version in undo.blocked(new)}

    def test_only_what_was_undone(self):
        self.assertEqual(self.blocked({"a": "2", "b": "1", "new": "1"}, {"a": "1", "b": "1"}), {"a"})

    def test_a_newer_older_linux(self):
        # older-linux had put 6.12.125 in the place of 6.12.122, and would do it again the next day.
        self.assertEqual(self.blocked(older(125), older(122)), set(older(125)))
        # The one that ran had stayed.
        self.assertEqual(self.blocked(older(122) | older(125), older(122)), set(older(125)))

    def test_an_older_linux_that_was_not_there(self):
        self.assertEqual(self.blocked(older(125), {"a": "1"}), set())

    def test_the_next_one_ends_it(self):
        self.blocked(older(125), older(122))
        root = self.system("back", older(127))
        undo.block(root, undo.blocked(root))
        self.assertEqual(undo.blocked(root), set())
        self.assertFalse((root / undo.PINS).exists())

    def test_apt_reads_it_before_valcons_own_choices(self):
        """The first file that names a package decides, and Valcon's name Linux, Mesa and the drivers."""
        desktop = TOOL.parents[4]
        names = [file.name for file in desktop.rglob("*.pref")]
        self.assertIn("valcon-linux.pref", names)
        self.assertLess(pathlib.Path(undo.PINS).name, min(names))

    def test_a_block_under_the_name_from_before(self):
        root = self.system("back", {"a": "1"})
        old = root / undo.OLD_PINS
        old.parent.mkdir()
        old.write_text("Package: a:amd64\nPin: version 2\nPin-Priority: -1\n")
        undo.block(root, undo.blocked(root))
        self.assertEqual((undo.blocked(root), old.exists(), (root / undo.PINS).exists()), ({("a:amd64", "2")}, False, True))


if __name__ == "__main__":
    unittest.main()
