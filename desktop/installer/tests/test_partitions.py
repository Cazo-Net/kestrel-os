"""The installer must refuse partitions that could not start, and take any disk passphrase.

Run: python3 -m unittest discover -s desktop/installer/tests"""
import importlib.util
import json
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

    def test_bios_needs_a_place_on_a_gpt_disk(self):
        run = module("valcon-check").run
        table = {"label": "gpt", "partitions": [{"node": "/dev/sda1", "type": "0FC63DAF-8483-4772-8E79-3D69D8477DE4"}]}
        storage.update(partitions=[{"mountPoint": "/", "claimed": True}], firmwareType="bios", bootLoader={"installPath": "/dev/sda"})
        with mock.patch("windows_disks.output", lambda *command: json.dumps({"partitiontable": table})):
            self.assertIn("begins with UEFI", run()[1])
            for change in {"firmwareType": "efi"}, {"bootLoader": None}:
                with mock.patch.dict(storage, change):
                    self.assertIsNone(run())
            table["partitions"].append({"node": "/dev/sda2", "type": "21686148-6449-6E6F-744E-656564454649"})
            self.assertIsNone(run())
            table.update(label="dos", partitions=[])
            self.assertIsNone(run())

    def test_files_that_were_not_copied(self):
        copied = module("valcon-copied")
        source, target = (pathlib.Path(storage["rootMountPoint"], name) for name in ("source", "target"))
        for folder in source, target:
            (folder / "usr").mkdir(parents=True)
            for name in "usr/one", "usr/two words":
                (folder / name).write_text("text")
            (folder / "link").symlink_to("usr/one")
        (source / "proc").mkdir()
        (source / "proc/left out").touch()
        (target / "added").touch()
        self.assertEqual(copied.missing(f"{source}/", target), [])
        (target / "usr/two words").unlink()
        (target / "link").unlink()
        (target / "usr/one").write_text("")
        self.assertEqual(sorted(copied.missing(f"{source}/", target)), ["link", "usr/one", "usr/two words"])
        copied.SOURCE = f"{source}/"
        with mock.patch.dict(storage, rootMountPoint=str(target)), \
                mock.patch.object(sys.modules["libcalamares"], "utils", types.SimpleNamespace(warning=print), create=True):
            self.assertIn("read: 3, such as", copied.run()[1])
        self.assertTrue(copied.missing(f"{source}/not there/", target))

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
