"""The installer must refuse partitions that could not start, and take any disk passphrase.

Run: python3 -m unittest discover -s desktop/installer/tests"""
import importlib.util
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parents[1] / "includes/usr/share/valcon"))
storage = {}
sys.modules["libcalamares"] = types.SimpleNamespace(
    globalstorage=types.SimpleNamespace(value=storage.get))


def module(name):
    path = HERE.parents[1] / f"includes/usr/lib/calamares/modules/{name}/main.py"
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


class Partitions(unittest.TestCase):
    def setUp(self):
        storage.clear()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        storage["rootMountPoint"] = folder.name

    def test_any_passphrase(self):
        run = module("valcon-check").run
        for text in ("a", "Summer2026", "lamp river nine clouds"):
            storage["partitions"] = [{"mountPoint": "/boot", "claimed": True}, {
                "mountPoint": "/", "claimed": True, "luksMapperName": "luks-1", "luksPassphrase": text}]
            self.assertIsNone(run(), text)

    def test_encrypted_boot(self):
        run = module("valcon-check").run
        root = {"mountPoint": "/", "claimed": True, "luksMapperName": "luks-1"}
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

    def test_full_efi_partition(self):
        run = module("valcon-check").run
        storage["partitions"] = [{"mountPoint": "/", "claimed": True}, {"mountPoint": "/boot/efi", "claimed": True}]
        efi = pathlib.Path(storage["rootMountPoint"], "boot/efi")
        (efi / "EFI/valcon").mkdir(parents=True)
        for free, full in ((60 * 2**20, False), (2 * 2**20, True)):
            with mock.patch("shutil.disk_usage", lambda folder: types.SimpleNamespace(free=free)):
                self.assertEqual("almost full" in (run() or ("", ""))[1], full)
        (efi / "EFI/valcon/grubx64.efi").touch()
        with mock.patch("shutil.disk_usage", lambda folder: types.SimpleNamespace(free=0)):
            self.assertIsNone(run())


if __name__ == "__main__":
    unittest.main()
