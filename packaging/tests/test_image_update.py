#!/usr/bin/env python3
"""Check that an update brings what differs between two images, and only touches what the owner left alone.

    test_image_update.py

Two small folders play the images, a third one the computer. Nothing outside of a temporary folder changes.
Run it as root, because the files of an image are root's.
"""
import hashlib
import importlib.util
import os
import pathlib
import shutil
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("image_update", HERE / "image-update.py")
update = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update)
PLACE = pathlib.Path("/usr/share/valcon-system/files")


class Images(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = pathlib.Path(folder.name)
        self.lists = self.folder / "images"
        self.lists.mkdir()
        self.addCleanup(setattr, update, "IMAGES", update.IMAGES)
        self.old = self.image("old", {"/usr/lib/valcon/app": "1", "/usr/lib/valcon/same": "same", "/usr/lib/valcon/gone": "1", "/etc/valcon.conf": "1",
                                      "/etc/gone.conf": "1", "/usr/share/sounds/bell": "1", "/etc/debian.conf": "of Debian"}, debian=["/etc/debian.conf"])
        (self.folder / "valcon-system.postinst").write_text("# user known-step\n")
        update.IMAGES = self.lists

    def image(self, name, files, debian=(), packages="", accounts=""):
        root = self.folder / name
        for path, text in files.items():
            self.write(root, path, text)
        info = root / "var/lib/dpkg/info"
        info.mkdir(parents=True)
        (info / "debian.list").write_text("".join(path + "\n" for path in debian))
        (info / "debian.md5sums").write_text("".join(f"{hashlib.md5(b'of Debian').hexdigest()}  {path[1:]}\n" for path in debian))
        (root / "var/lib/dpkg/status").write_text("Package: debian\nStatus: install ok installed\nMaintainer: Debian\nVersion: 1\n\n" + packages)
        (root / "var/lib/dpkg/diversions").write_text("")
        (root / "var/lib/dpkg/statoverride").write_text("")
        for file in "passwd", "group":
            self.write(root, f"/etc/{file}", "root:x:0:0::/root:/bin/sh\n" + accounts)
        return root

    def write(self, root, path, text):
        file = root / path[1:]
        file.parent.mkdir(parents=True, exist_ok=True)
        if text.startswith("->"):
            file.symlink_to(text[2:])
        else:
            file.write_text(text)
            file.chmod(0o644)

    def released(self, root, name):
        (self.lists / f"{name}.list").write_text("".join("\t".join(line) + "\n" for line in update.scan(root)))

    def build(self, new, name="package"):
        """The package, as a folder."""
        target = self.folder / name
        update.main("tree", new, target, self.folder / "packages")
        return target

    def install(self, package, computer):
        """What dpkg and valcon-system.postinst do. The commands that would change this computer only write down that they ran."""
        subprocess.run(["cp", "-a", f"{package}/.", computer], check=True)
        (self.folder / "brought").write_text("".join(f"/{path.relative_to(package)}\n" for path in package.rglob("*")))
        tools = self.folder / "bin"
        tools.mkdir(exist_ok=True)
        for tool in "update-initramfs", "update-grub", "lsinitramfs", "dpkg-divert", "fc-cache", "update-desktop-database":
            (tools / tool).write_text(f'#!/bin/sh\necho "{tool} $*" >> {self.folder}/ran\n')
            (tools / tool).chmod(0o755)
        (tools / "dpkg-query").write_text(f'#!/bin/sh\n[ "$1" = -L ] && cat {self.folder}/brought\n')
        (tools / "dpkg-query").chmod(0o755)
        (self.folder / "ran").write_text("")
        env = {"VALCON_ROOT": str(computer), "PATH": f"{tools}:/usr/bin:/bin"}
        out = subprocess.run([HERE / "place-files"], env=env, capture_output=True, text=True, check=True)
        self.assertEqual(out.stderr, "")
        return out.stdout, (self.folder / "ran").read_text()

    def content(self, root, path):
        file = root / path[1:]
        return "->" + os.readlink(file) if file.is_symlink() else file.read_text() if file.exists() else None

    def computer(self, name="computer"):
        return pathlib.Path(shutil.copytree(self.old, self.folder / name, symlinks=True))

    NEW = {"/usr/lib/valcon/app": "2", "/usr/lib/valcon/same": "same", "/usr/lib/valcon/new": "2", "/etc/valcon.conf": "2", "/usr/share/sounds/bell": "2",
           "/etc/debian.conf": "of Valcon", "/etc/systemd/system/timers.target.wants/valcon.timer": "->/usr/lib/systemd/system/valcon.timer",
           "/usr/share/plymouth/themes/valcon/logo": "2"}

    def test_everything_that_differs_arrives(self):
        self.released(self.old, "0.2.0")
        new = self.image("new", self.NEW, debian=["/etc/debian.conf"])
        package = self.build(new)
        self.assertEqual(self.content(package, "/usr/lib/valcon/app"), "2")
        self.assertFalse((package / "usr/lib/valcon/same").exists())
        self.assertTrue((package / PLACE.relative_to("/") / "usr/share/sounds/bell").exists())     # another package could bring this name
        computer = self.computer()
        said, ran = self.install(package, computer)
        for path in self.NEW:
            self.assertEqual(self.content(computer, path), self.content(new, path), path)
        for path in "/usr/lib/valcon/gone", "/etc/gone.conf":
            self.assertIsNone(self.content(computer, path), path)
        self.assertEqual(said, "")
        self.assertIn("update-initramfs -u -k all", ran)
        self.assertNotIn("update-grub", ran)
        self.assertEqual(self.install(package, computer), ("", ""))     # a second time changes nothing

    def test_what_the_owner_changed_or_deleted_stays(self):
        self.released(self.old, "0.2.0")
        package = self.build(self.image("new", self.NEW, debian=["/etc/debian.conf"]))
        computer = self.computer()
        self.write(computer, "/etc/debian.conf", "of the owner")
        self.write(computer, "/etc/gone.conf", "of the owner")
        (computer / "etc/valcon.conf").unlink()
        said, ran = self.install(package, computer)
        self.assertEqual(self.content(computer, "/etc/debian.conf"), "of the owner")
        self.assertEqual(self.content(computer, "/etc/gone.conf"), "of the owner")
        self.assertIsNone(self.content(computer, "/etc/valcon.conf"))
        self.assertIn("/etc/debian.conf", said)
        # A file that an update brought and that the owner deletes afterwards.
        timer = "/etc/systemd/system/timers.target.wants/valcon.timer"
        (computer / timer[1:]).unlink()
        self.install(package, computer)
        self.assertIsNone(self.content(computer, timer))

    def test_a_later_update_also_fits_the_first_image(self):
        self.released(self.old, "0.2.0")
        middle = self.image("middle", {**self.NEW, "/etc/only-once": "1"}, debian=["/etc/debian.conf"])
        first = self.build(middle, "first")
        self.released(middle, "0.2.0+1")
        # App and settings as at the start again, Debian's file as Debian made it.
        last = self.image("last", {**self.NEW, "/usr/lib/valcon/app": "1", "/etc/valcon.conf": "1", "/etc/debian.conf": "of Debian"}, debian=["/etc/debian.conf"])
        second = self.build(last, "second")
        self.assertEqual(self.content(second, "/usr/lib/valcon/app"), "1")     # or dpkg would delete it
        updated, fresh = self.computer("updated"), self.computer("fresh")
        self.install(first, updated)
        self.assertEqual(self.content(updated, "/etc/only-once"), "1")
        for computer in updated, fresh:
            self.install(second, computer)
            for path in "/usr/lib/valcon/app", "/etc/valcon.conf", "/etc/debian.conf", "/usr/share/sounds/bell", "/usr/lib/valcon/new", "/etc/only-once":
                self.assertEqual(self.content(computer, path), self.content(last, path), path)

    def test_a_folder_and_a_link_change_places(self):
        self.write(self.old, "/usr/share/wallpapers/ValconA/contents/a.jpg", "old")
        self.write(self.old, "/usr/share/wallpapers/ValconB", "->ValconA")
        self.released(self.old, "0.2.0")
        new = self.image("new", {**self.NEW, "/usr/share/wallpapers/ValconA": "->ValconB", "/usr/share/wallpapers/ValconB/contents/b.jpg": "new"}, debian=["/etc/debian.conf"])
        computer = self.computer()
        self.assertEqual(self.install(self.build(new), computer)[0], "")
        self.assertEqual(self.content(computer, "/usr/share/wallpapers/ValconA"), "->ValconB")
        self.assertFalse((computer / "usr/share/wallpapers/ValconB").is_symlink())
        self.assertEqual(self.content(computer, "/usr/share/wallpapers/ValconA/contents/b.jpg"), "new")

    def test_a_list_of_an_earlier_tool_fits(self):
        """It counted a file of Debian's that is out of the way, and a program that is one of Debian's alternatives now."""
        moved = "/etc/menu.kde"
        self.write(self.old, moved, "of Debian")
        self.write(self.old, "/usr/bin/pick", "1")
        self.released(self.old, "0.2.0")
        new = self.image("new", {**self.NEW, moved: "of Debian", "/usr/bin/pick": "->/etc/alternatives/pick"}, debian=["/etc/debian.conf"])
        (new / "var/lib/dpkg/diversions").write_text(f"/etc/menu\n{moved}\n:\n")
        package = self.build(new)
        known = [line.split("\t") for line in (package / "usr/share/valcon-system/known").read_text().splitlines()]
        self.assertEqual([line[0] for line in known if line[3] == moved or line[2] == moved], ["divert"])
        computer = self.computer()
        self.assertEqual(self.install(package, computer)[0], "")
        self.assertEqual(self.content(computer, moved), "of Debian")
        self.assertEqual(self.content(computer, "/usr/bin/pick"), "->/etc/alternatives/pick")

    def test_a_folder_becomes_a_link_to_one_with_the_same_files(self):
        """The other folder keeps its files, also when the update runs again."""
        one, two = "/usr/share/wallpapers/ValconA", "/usr/share/wallpapers/ValconB"
        both = {f"{two}/a.jpg": "same", f"{two}/b.jpg": "other"}
        for path, text in {**both, f"{one}/a.jpg": "same", f"{one}/b.jpg": "old"}.items():
            self.write(self.old, path, text)
        self.released(self.old, "0.2.0")
        package = self.build(self.image("new", {**self.NEW, **both, one: "->ValconB"}, debian=["/etc/debian.conf"]))
        computer = self.computer()
        for _ in range(2):
            self.assertEqual(self.install(package, computer)[0], "")
            self.assertEqual(self.content(computer, one), "->ValconB")
            for path, text in both.items():
                self.assertEqual(self.content(computer, path), text)

    def test_modes_arrive(self):
        self.released(self.old, "0.2.0")
        new = self.image("new", self.NEW, debian=["/etc/debian.conf"])
        (new / "etc/valcon.conf").chmod(0o600)
        computer = self.computer()
        self.install(self.build(new), computer)
        self.assertEqual((computer / "etc/valcon.conf").stat().st_mode & 0o777, 0o600)

    def test_it_stops_at_what_it_cannot_bring(self):
        self.released(self.old, "0.2.0")
        own = "Package: katana\nStatus: install ok installed\nMaintainer: CAZO NET <x>\nVersion: 2-1\n\n"
        new = self.image("new", self.NEW, debian=["/etc/debian.conf"], packages=own, accounts="odd:x:9:9::/:/bin/sh\nknown-step:x:8:8::/:/bin/sh\nmade:x:7:7::/:/bin/sh\n")
        self.write(new, "/usr/lib/sysusers.d/valcon.conf", "u made - -\n")
        with self.assertRaises(SystemExit) as stop:
            self.build(new)
        said = str(stop.exception)
        for part in "no katana 2-1", "user odd", "group known-step":
            self.assertIn(part, said)
        for part in "user known-step", "made":
            self.assertNotIn(part, said)

    def test_what_only_the_live_system_has_stays_out(self):
        self.released(self.old, "0.2.0")
        new = self.image("new", {**self.NEW, "/etc/calamares/valcon.conf": "2", "/usr/bin/install-valcon": "2", "/usr/share/valcon/grub-packages/grub.deb": "2"},
                         debian=["/etc/debian.conf"])
        shutil.copytree(HERE.parent / "desktop/installer/includes/usr/share/valcon", new / "usr/share/valcon", dirs_exist_ok=True)
        package = self.build(new)
        self.assertTrue((package / "usr/lib/valcon/new").exists())
        for path in "etc/calamares/valcon.conf", "usr/bin/install-valcon", "usr/share/valcon/grub-packages/grub.deb", "usr/share/valcon/finish-install":
            self.assertFalse((package / path).exists() or (package / "usr/share/valcon-system/files" / path).exists(), path)

    def test_added_packages_are_named(self):
        self.released(self.old, "0.2.0")
        added = ("Package: wanted\nStatus: install ok installed\nMaintainer: Debian\nVersion: 1\n\n"
                 "Package: breeze\nStatus: install ok installed\nMaintainer: Debian\nVersion: 4:6-1+~valcon2\n\n")
        (self.folder / "packages").mkdir()
        (self.folder / "packages/breeze_6-1+~valcon2_amd64.deb").touch()
        package = self.build(self.image("new", self.NEW, debian=["/etc/debian.conf"], packages=added))
        self.assertEqual(pathlib.Path(f"{package}.needs").read_text(), "wanted\n")
        self.assertEqual(pathlib.Path(f"{package}.built").read_text(), "breeze 4:6-1+~valcon2\n")


if __name__ == "__main__":
    unittest.main()
