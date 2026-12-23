"""The installer must refuse weak disk passphrases. Needs python3-nacl and libzxcvbn0, as in the image.

Run: python3 -m unittest discover -s desktop/installer/tests"""
import importlib.util
import pathlib
import sys
import tempfile
import types
import unittest

HERE = pathlib.Path(__file__).resolve()
sys.dont_write_bytecode = True
sys.path[:0] = str(HERE.parents[2] / "apps/includes/usr/lib/valcon-apps"), str(HERE.parents[1] / "includes/usr/share/valcon")
storage = {}
sys.modules["libcalamares"] = types.SimpleNamespace(
    globalstorage=types.SimpleNamespace(value=storage.get),
    utils=types.SimpleNamespace(obscure=lambda text: "".join(chr(0x1001F - ord(c)) for c in text)))  # as Calamares does it
import libcalamares

WEAK = ("a", "Summer2026", "password1234", "aaaaaaaaaaaaaaaa", "qwertyuiop12")
STRONG = "lamp river nine clouds"


def module(name):
    path = HERE.parents[1] / f"includes/usr/lib/calamares/modules/{name}/main.py"
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


class Passphrase(unittest.TestCase):
    def setUp(self):
        storage.clear()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        storage["rootMountPoint"] = folder.name

    def test_disk_page(self):
        run = module("valcon-passphrase").run
        self.assertIsNone(run())
        for text in (*WEAK, STRONG):
            storage["luksPassphrase"] = libcalamares.utils.obscure(text)
            self.assertEqual(run() is None, text == STRONG, text)

    def test_manual_partitioning(self):
        run = module("valcon-check").run
        boot = {"mountPoint": "/boot", "claimed": True}
        root = {"mountPoint": "/", "claimed": True, "luksMapperName": "luks-1"}
        for text in (*WEAK, STRONG):
            storage["partitions"] = [boot, {**root, "luksPassphrase": text}]
            self.assertEqual(run() is None, text == STRONG, text)
        storage["partitions"] = [boot, {"mountPoint": "/", "claimed": True}, {"mountPoint": "", "claimed": False, "luksPassphrase": "a"}]
        self.assertIsNone(run())

    def test_encrypted_boot(self):
        run = module("valcon-check").run
        root = {"mountPoint": "/", "claimed": True, "luksMapperName": "luks-1", "luksPassphrase": STRONG}
        storage["partitions"] = [root]
        self.assertIn("could not start", run()[0])

    def test_beside_debian(self):
        run = module("valcon-check").run
        storage["partitions"] = [{"mountPoint": "/", "claimed": True}]
        settings = pathlib.Path(storage["rootMountPoint"], "boot/efi/EFI/debian/grub.cfg")
        settings.parent.mkdir(parents=True)
        self.assertIsNone(run())
        settings.write_text("# Written by Valcon's installer\nconfigfile $prefix/grub.cfg\n")
        self.assertIsNone(run())
        settings.write_text("configfile $prefix/grub.cfg\n")
        self.assertIn("Debian", run()[1])


if __name__ == "__main__":
    unittest.main()
