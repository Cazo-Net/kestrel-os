#!/usr/bin/env python3
"""The page "App permissions" with small made-up apps and the real flatpak. Needs flatpak, PySide6 and
a system D-Bus. Everything it changes is in a temporary home folder."""
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HOME = tempfile.TemporaryDirectory()
os.environ |= {"HOME": HOME.name, "XDG_DATA_HOME": HOME.name + "/data", "XDG_CONFIG_HOME": HOME.name + "/config", "QT_QPA_PLATFORM": "offscreen"}
HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
sys.path.insert(0, str(PROGRAM if PROGRAM.exists() else "/usr/lib/valcon-settings"))
sys.path.insert(1, "/usr/lib/valcon")   # the shared look
sys.dont_write_bytecode = True
from pages import permissions as p  # noqa: E402

CHAT = """[Application]
name=org.example.Chat
runtime=org.example.Platform/x86_64/1
[Context]
shared=network;ipc;
sockets=x11;wayland;pulseaudio;
devices=all;
filesystems=xdg-download;xdg-pictures:ro;xdg-config/kdeglobals:ro;xdg-run/pipewire-0;~/.ssh:ro;/run/udev:ro;/media;/run/media;
[Session Bus Policy]
org.freedesktop.Notifications=talk
org.freedesktop.Flatpak=talk
"""
CLOCK = "[Application]\nname=org.example.Clock\nruntime=org.example.Platform/x86_64/1\n[Context]\nsockets=wayland;\n"
OFFICE = CLOCK.replace("Clock", "Office") + "filesystems=host:ro;home;\n"


def flatpak(*args):
    subprocess.run(["flatpak", *args], check=True, stdout=subprocess.DEVNULL)


def add(app, text):
    """Build the smallest possible app and install it."""
    work = pathlib.Path(HOME.name)
    build = work / app
    (build / "files").mkdir(parents=True)
    (build / "var").mkdir()
    entry = build / f"export/share/applications/{app}.desktop"
    entry.parent.mkdir(parents=True)
    entry.write_text(f"[Desktop Entry]\nType=Application\nName={app.rpartition('.')[2]}\nExec=true\n")
    (build / "metadata").write_text(text)
    flatpak("build-export", "--disable-sandbox", str(work / "repo"), str(build), "stable")
    flatpak("remote-add", "--user", "--if-not-exists", "--no-gpg-verify", "test", str(work / "repo"))
    flatpak("install", "--user", "--noninteractive", "--no-deps", "--no-related", "test", app)


class Permissions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for app, text in (("org.example.Chat", CHAT), ("org.example.Clock", CLOCK), ("org.example.Office", OFFICE)):
            add(app, text)

    def now(self, app):
        return next(a for a in p.installed() if a["id"] == app)

    def test_words(self):
        said = {a["id"]: p.summary(a["now"]) for a in p.installed()}
        self.assertEqual(said, {"org.example.Chat": "Downloads, Pictures, USB disks, ~/.ssh, the internet, every device, sound and microphone, other programs",
                                "org.example.Clock": "Nothing outside its own space", "org.example.Office": "All your files"})

    def test_every_switch_goes_off_and_back(self):
        app = "org.example.Chat"
        maker = p.reach(CHAT)
        for kind in ("network", "files", "devices", "sound", "outside"):
            with self.subTest(kind):
                p.override(app, *p.flags(kind, False, maker))
                now = self.now(app)
                self.assertFalse(now["now"][kind])
                self.assertTrue(now["changed"])
                self.assertEqual({k: v for k, v in now["now"].items() if k != kind}, {k: v for k, v in maker.items() if k != kind})
                p.override(app, *p.flags(kind, True, maker))
                self.assertEqual(self.now(app)["now"], maker)
        p.override(app, "--reset")
        self.assertFalse(self.now(app)["changed"])

    def test_another_folder(self):
        p.override("org.example.Clock", "--filesystem=/srv/my files")
        self.assertEqual(self.now("org.example.Clock")["now"]["files"], {"/srv/my files": ""})
        p.override("org.example.Clock", "--nofilesystem=/srv/my files")
        self.assertEqual(self.now("org.example.Clock")["now"]["files"], {})


if __name__ == "__main__":
    unittest.main()
