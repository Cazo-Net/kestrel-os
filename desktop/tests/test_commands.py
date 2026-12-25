#!/usr/bin/env python3
"""Tests of valcon-desktop, valcon-terminal and valcon-rescue: damaged settings, a full disk, odd names and clashing keys.

Needs the files of the finished desktop and KDE's kreadconfig6. It uses a home folder of its own, and answers itself for Plasma and KWin.
"""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
SOURCE = pathlib.Path(__file__).resolve().parents[1] / "desktops/kde/includes/usr"
ACCENT = "--file", "kdeglobals", "--group", "General", "--key", "AccentColor"


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    made = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    loader.exec_module(made)
    return made


@unittest.skipUnless(shutil.which("kreadconfig6"), "needs KDE's kreadconfig6")
class Case(unittest.TestCase):
    """Runs the commands in a new home folder. What would reach the desktop is written to a list instead."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = pathlib.Path(folder.name) / "home"
        self.config = self.home / ".config"
        self.config.mkdir(parents=True)
        bin = pathlib.Path(folder.name) / "bin"
        bin.mkdir()
        self.log = bin / "log"
        for name in ("qdbus6", "dbus-send", "plasma-apply-lookandfeel", "plasma-apply-wallpaperimage", "plasma-apply-colorscheme", "pkexec", "balooctl6"):
            (bin / name).write_text(f'#!/bin/sh\necho "{name} $*" >> {self.log}\ncase "$*" in *Manager.count) echo 4;; esac\n')
            (bin / name).chmod(0o755)
        os.symlink(SOURCE / "bin/valcon-terminal", bin / "valcon-terminal")
        self.bin = bin
        env = mock.patch.dict(os.environ, HOME=str(self.home), PATH=f"{bin}:{os.environ['PATH']}")
        env.start()
        self.addCleanup(env.stop)
        for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME"):
            os.environ.pop(name, None)

    def tool(self, name, *words):
        done = subprocess.run([sys.executable, str(SOURCE / "bin" / name), *words], capture_output=True, text=True, timeout=60)
        self.assertNotIn("Traceback", done.stderr, done.stderr[-400:])
        return done

    def desktop(self, *words):
        return self.tool("valcon-desktop", *words)

    def terminal(self, *words):
        return self.tool("valcon-terminal", *words)


class Desktop(Case):
    def test_performance_mode_with_a_damaged_file_can_be_turned_off(self):
        file = self.home / ".local/state/valcon/performance.json"
        file.parent.mkdir(parents=True)
        for damage in ("", "\0\0", "[]", "{}", '{"settings": 1}'):
            subprocess.run(["kwriteconfig6", "--file", "kdeglobals", "--group", "KDE", "--key", "AnimationDurationFactor", "0"], check=True)
            file.write_text(damage)
            done = self.desktop("performance", "off")
            self.assertEqual((done.returncode, done.stdout), (0, "Performance mode is off\n"), repr(damage) + done.stderr)
            self.assertFalse(file.exists())
            self.assertNotIn("AnimationDurationFactor=0", (self.config / "kdeglobals").read_text())

    def test_performance_mode_brings_the_users_own_values_back(self):
        subprocess.run(["kwriteconfig6", "--file", "kdeglobals", "--group", "KDE", "--key", "AnimationDurationFactor", "0.5"], check=True)
        for state in ("on", "on", "off"):
            self.assertEqual(self.desktop("performance", state).returncode, 0)
        self.assertIn("AnimationDurationFactor=0.5", (self.config / "kdeglobals").read_text())

    def test_reset_goes_on_after_a_part_that_fails(self):
        """The bar can be the reason for the reset."""
        (self.bin / "qdbus6").write_text("#!/bin/sh\necho 'It does not answer' >&2\nexit 1\n")
        done = self.desktop("reset")
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stderr.count("It does not answer"), 1)
        self.assertIn("plasma-apply-lookandfeel --apply com.cazonet.valcon.plume", self.log.read_text())
        self.assertIn("plasma-apply-colorscheme --accent-color transparent", self.log.read_text())

    def test_an_accent_color_of_another_program(self):
        for value, says in (("#ff8800", "#FF8800"), ("255,136,0,200", "#FF8800"), ("what", "theme"), ("300,1", "theme")):
            subprocess.run(["kwriteconfig6", *ACCENT, value], check=True)
            self.assertEqual(self.desktop("accent").stdout, says + "\n")
            self.assertEqual(self.desktop("theme", "forest" if says == "theme" else "dark").returncode, 0)
            self.assertEqual(self.terminal().returncode, 0)

    def test_shortcuts_after_a_power_cut(self):
        file = self.config / "kglobalshortcutsrc"
        file.write_bytes(b"junk\n[kwin]\nWindow Close=Meta+F9,none,Close\n" + bytes(200) + b"\nbroken\n\xff\n")
        done = self.desktop("shortcuts")
        self.assertEqual(done.returncode, 0)
        self.assertIn("Meta+F9 ", done.stdout)

    def test_a_shortcut_with_a_comma_or_a_backslash(self):
        for key in (",", "\\"):
            # The way KDE writes a list: escaped once in the list and once in the file.
            subprocess.run(["kwriteconfig6", "--file", "kglobalshortcutsrc", "--group", "kwin", "--key", "Window Close",
                            f"Meta+\\{key}\tMeta+F9,none,Close"], check=True)
            self.assertIn(f"Meta+{key} or Meta+F9 ", self.desktop("shortcuts").stdout)

    def test_gaps_that_would_leave_no_room_for_windows(self):
        self.assertIn("between 0 and 200", self.desktop("gaps", "99999").stderr)
        self.assertFalse((self.config / "kwinrc").exists())
        self.assertEqual(self.desktop("gaps", "48").returncode, 0)

    def test_a_home_without_a_bar_needs_nothing_new(self):
        self.assertEqual(self.desktop("renew").returncode, 0)


class OwnPictures(Case):
    def setUp(self):
        super().setUp()
        from PySide6.QtGui import QImage
        self.file = self.home / "it's <b>me $(id).jpg"
        picture = QImage(400, 300, QImage.Format.Format_RGB32)
        picture.fill(0x336699)
        self.assertTrue(picture.save(str(self.file), "png"))
        self.kept = self.home / ".local/share/wallpapers"

    def test_a_picture_with_an_odd_name_is_kept(self):
        for _twice in range(2):
            self.assertEqual(self.desktop("wallpaper", str(self.file)).returncode, 0)
        self.assertEqual([p.name for p in self.kept.iterdir()], ["it-s -b-me -id.png"])

    def test_a_display_with_its_own_picture_keeps_it(self):
        for own in "false", "true":
            for name in "qdbus6", "dbus-send":
                (self.bin / name).write_text(f'#!/bin/sh\necho "$*" >> {self.log}\necho {own}\n')
            self.log.write_text("")
            self.assertEqual(self.desktop("wallpaper", str(self.file)).returncode, 0)
            self.assertEqual("plasma-apply-wallpaperimage" in self.log.read_text(), own == "false")
            self.log.write_text("")
            self.assertEqual(self.desktop("wallpaper-everywhere", str(self.file)).returncode, 0)
            self.assertIn("plasma-apply-wallpaperimage", self.log.read_text())

    def test_a_full_disk_leaves_no_half_picture(self):
        with mock.patch.dict(os.environ, PYTHONPATH=str(self.bin)):
            (self.bin / "sitecustomize.py").write_text(
                "import shutil, errno, pathlib\n"
                "def full(a, b): pathlib.Path(b).write_bytes(b'half'); raise OSError(errno.ENOSPC, 'No space left on device')\n"
                "shutil.copyfile = full\n")
            done = self.desktop("wallpaper", str(self.file))
        self.assertEqual((done.returncode, done.stderr), (1, "The disk is full.\n"))
        self.assertEqual(list(self.kept.iterdir()), [])

    def test_a_full_disk_changes_nothing(self):
        with mock.patch.dict(os.environ, PYTHONPATH=str(self.bin)):
            (self.bin / "sitecustomize.py").write_text("import shutil\nshutil.disk_usage = lambda path: shutil._ntuple_diskusage(9, 9, 0)\n")
            for change in ("wallpaper", str(self.file)), ("theme", "dark"), ("reset",):
                done = self.desktop(*change)
                self.assertEqual((done.returncode, done.stderr), (1, "The disk is full.\n"), change)
        self.assertFalse(self.kept.exists())

    @unittest.skipIf(os.getuid() == 0, "root may read everything")
    def test_a_picture_in_a_closed_folder(self):
        self.kept.mkdir(parents=True)
        closed = self.home / "closed"
        closed.mkdir()
        (self.kept / "gone.png").symlink_to(closed / "x.png")
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o700)
        self.assertEqual(self.desktop("wallpaper", str(closed / "x.png")).stderr, "You may not open or change that place.\n")
        self.assertEqual(self.desktop("wallpaper").returncode, 0)


class Terminal(Case):
    def test_damaged_settings_can_be_changed_and_reset(self):
        file = self.config / "valcon/terminal.conf"
        file.parent.mkdir()
        for words in (("font-size", "14"), ("reset",)):
            file.write_bytes(b"PROMPT='\xff\xfe\n\0\0\nFONT_SIZE=11\n")
            self.assertEqual(self.terminal(*words).returncode, 0)
            self.assertNotIn(b"\xff", file.read_bytes())

    def test_a_damaged_color_theme(self):
        folder = self.home / ".local/share/konsole"
        folder.mkdir(parents=True)
        for text in ("hello", "", "[General]\nOpacity=much\n[Background]\nColor=red\n"):
            (folder / "Broken.colorscheme").write_text(text)
            self.assertEqual(self.terminal("colors", "Broken").returncode, 0)
            self.assertEqual(self.terminal("opacity", "80").returncode, 0)
            self.assertIn("Broken", self.terminal().stdout)
            self.assertEqual(self.terminal("colors", "default").returncode, 0)

    def test_numbers_that_python_can_not_read(self):
        for value in ("²", "٣٠"):
            self.assertIn("6 to 40", self.terminal("font-size", value).stderr)
            self.assertIn("100 to", self.terminal("history", value).stderr)

    def test_keys_that_are_needed_to_type(self):
        for keys in ("A", "a", "Shift+A", "Return", "Space", "Up", "Backspace"):
            done = self.terminal("keys", "copy", keys)
            self.assertIn("to type in the terminal", done.stderr, keys)
        for keys in ("F5", "Shift+Up", "Ctrl+Space", "Ctrl+C", "Alt+A"):
            self.assertEqual(self.terminal("keys", "copy", keys).returncode, 0, keys)

    def test_the_same_keys_in_another_order(self):
        self.assertIn("already used for: New tab", self.terminal("keys", "copy", "Shift+Ctrl+t").stderr)
        self.assertEqual(self.terminal("keys", "copy", "Shift+Alt+Ctrl+y").returncode, 0)
        self.assertIn("Ctrl+Alt+Shift+Y", self.terminal().stdout)

    def test_a_second_shortcut_that_konsole_added(self):
        tool = load("valcon_terminal", SOURCE / "bin/valcon-terminal")
        self.assertIn("New tab", tool.problem("copy", "Ctrl+T", tool.keys() | {"new-tab": "Ctrl+Shift+T; Ctrl+T"}))

    def test_a_full_disk_keeps_the_old_files(self):
        self.assertEqual(self.terminal("keys", "copy", "Ctrl+Alt+Y").returncode, 0)
        tool = load("valcon_terminal", SOURCE / "bin/valcon-terminal")
        path = tool.MENUS / "sessionui.rc"
        before = path.read_text()
        full = OSError(28, "No space left on device")
        with mock.patch.object(pathlib.Path, "write_text", side_effect=full), self.assertRaises(OSError):
            tool.write_key("edit_copy", "Ctrl+Alt+Z")
        self.assertEqual(path.read_text(), before)

    def test_settings_that_can_not_be_changed_are_said(self):
        file = self.config / "konsolerc"
        file.write_text("[Desktop Entry]\nDefaultProfile=Mine.profile\n")
        file.chmod(0o444)
        done = self.terminal("font-size", "14")
        if os.getuid():
            self.assertEqual(done.returncode, 1)
            self.assertIn("can't be changed", done.stderr)


class Rescue(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        lib = str(SOURCE / "lib/valcon-rescue")
        sys.path.insert(0, lib)
        self.addCleanup(sys.path.remove, lib)

    def test_an_earlier_layout_of_the_user_is_kept(self):
        """The bar crashes with the user's layout, and on another day with the standard one."""
        with mock.patch.object(sys, "argv", ["valcon-rescue", "layout"]), mock.patch.object(time, "sleep"), \
                mock.patch.dict(os.environ, XDG_CONFIG_HOME=str(self.dir)), \
                mock.patch.object(subprocess, "run", self.answer):
            for day, layout in enumerate(("the user's", "standard", "standard")):
                os.environ["XDG_RUNTIME_DIR"] = str(self.dir / f"run{day}")
                (self.dir / f"run{day}").mkdir()
                (self.dir / "plasma-org.kde.plasma.desktop-appletsrc").write_text(layout)
                load("valcon_rescue", SOURCE / "bin/valcon-rescue")
        kept = sorted(self.dir.glob("*.before-crash*"))
        self.assertEqual([p.read_text() for p in kept], ["the user's", "standard", "standard"])

    @staticmethod
    def answer(command, **_how):
        state = {"plasma-plasmashell.service": "failed", "graphical-session.target": "active"}.get(command[-1], "")
        return subprocess.CompletedProcess(command, 0, stdout=state, stderr="")

    def test_an_app_has_its_name_in_the_users_language(self):
        file = self.dir / "x.desktop"
        file.write_text("[Desktop Entry]\nName=Calculator\nName[de]=Rechner\nName[en_US]=Adding machine\n")
        code = f"import apps, pathlib; print(apps.title(pathlib.Path({str(file)!r})))"
        have = subprocess.run(["locale", "-a"], capture_output=True, text=True).stdout.split()
        for name, says in (("de_DE.utf8", "Rechner"), ("en_US.utf8", "Adding machine"), ("nowhere_XX.utf8", "Calculator")):
            done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=SOURCE / "lib/valcon-rescue",
                                  env={**os.environ, "LC_ALL": name})
            self.assertEqual(done.stdout, (says if name in have else "Calculator") + "\n", done.stderr)


if __name__ == "__main__":
    unittest.main()
