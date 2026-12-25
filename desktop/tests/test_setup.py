#!/usr/bin/env python3
"""Check the rules of the first-start setup and its languages. Needs X11's keyboard files, no Valcon."""
import ctypes
import ctypes.util
import importlib.machinery
import importlib.util
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent.parent / "setup/includes/usr/lib/valcon-setup"
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import rules


class Rules(unittest.TestCase):
    def test_languages_point_to_real_layouts_and_zones(self):
        codes, zones = {code for _name, code in rules.layouts()}, rules.zones()
        listed = rules.languages()
        self.assertEqual(listed[0][0], "en_US")
        for locale, _name, layout, zone in listed:
            self.assertRegex(locale, "^[a-z]{2}_[A-Z]{2}$")
            self.assertIn(layout, codes)
            self.assertIn(zone, zones)

    def test_every_language_is_made(self):
        """Debian lists some, such as Hindi, without ".UTF-8"."""
        text = (HERE / "apply").read_text()
        code = text[text.index("def save_region"):text.index('    run("update-locale"')]
        with tempfile.TemporaryDirectory() as folder:
            listed = pathlib.Path(folder, "locale.gen")
            made = []
            names = {"re": re, "Path": lambda _name: listed, "run": lambda *command: made.append(command)}
            exec(code, names)
            for locale, line in (("hi_IN", "hi_IN UTF-8"), ("ar_EG", "ar_EG.UTF-8 UTF-8")):
                listed.write_text(f"# en_US.UTF-8 UTF-8\n# {locale} ISO-8859-6\n# {line}  \n# zu_ZA UTF-8\n")
                names["save_region"]({"language": locale, "zone": ""})
                self.assertIn(line, listed.read_text().splitlines())
                self.assertIn("# zu_ZA UTF-8", listed.read_text().splitlines())
            self.assertEqual(made, [("locale-gen",)] * 2)

    def test_other_scripts_keep_latin_letters(self):
        self.assertEqual(rules.keyboard("ara"), ("us,ara", rules.SWITCH))
        self.assertEqual(rules.keyboard("de"), ("de", ""))
        for layout in ("ara", "ru", "ua", "in"):
            self.assertIn(layout, rules.OTHER_SCRIPTS)

    def test_region(self):
        good = {"language": "de_DE", "layout": "de", "zone": "Europe/Berlin"}
        self.assertEqual(rules.region_problem(good), "")
        for wrong in ({"language": "xx_XX"}, {"layout": "../../etc/passwd"}, {"layout": "us;id"}, {"zone": "../passwd"}):
            self.assertTrue(rules.region_problem(good | wrong), wrong)

    def test_names(self):
        self.assertEqual(rules.name_problem("Robin Téster"), "")
        for wrong in ("", "  ", "a:b", "a,b", "a\nb", "x" * 61):
            self.assertTrue(rules.name_problem(wrong), repr(wrong))
        self.assertEqual(rules.user_name_from("Élodie Durand"), "elodie")
        self.assertEqual(rules.user_name_from("李 雷"), "")
        self.assertEqual(rules.user_name_from("9lives"), "lives")

    def test_user_names(self):
        self.assertEqual(rules.user_problem("robin", {"root"}), "")
        for wrong in ("", "root", "Robin", "-x", "a b", "a:b", "x" * 32, "robin\n"):
            self.assertTrue(rules.user_problem(wrong, {"root"}), repr(wrong))

    def test_any_password(self):
        for good in ("1", "short", "valcon", "aaaa", "12345", " a:b ", "Kestrel-flies-42"):
            self.assertEqual(rules.password_problem(good), "", good)
            self.assertEqual(rules.disk_password_problem(good), "", good)
        for wrong in ("", "tab\tinside", "two\nlines", "x" * 501):
            self.assertTrue(rules.password_problem(wrong), repr(wrong))
            self.assertTrue(rules.disk_password_problem(wrong), repr(wrong))
        # The boot screen may not be able to type these.
        self.assertEqual(rules.password_problem("Пароль"), "")
        self.assertTrue(rules.disk_password_problem("Пароль"))


class Keyboards(unittest.TestCase):
    @unittest.skipUnless(ctypes.util.find_library("xkbcommon"), "needs libxkbcommon")
    def test_every_layout_can_type_a_user_name(self):
        """An account and its password can't be made with a keyboard that has no a to z."""
        xkb = ctypes.CDLL(ctypes.util.find_library("xkbcommon"))
        for name in ("xkb_context_new", "xkb_keymap_new_from_names", "xkb_state_new"):
            getattr(xkb, name).restype = ctypes.c_void_p
        names = ctypes.c_char_p * 5
        context = ctypes.c_void_p(xkb.xkb_context_new(0))
        for _name, code in rules.layouts():
            layout, options = rules.keyboard(code)
            keymap = xkb.xkb_keymap_new_from_names(context, ctypes.byref(names(b"evdev", b"pc105", layout.encode(), b"", options.encode())), 0)
            self.assertTrue(keymap, code)
            state = ctypes.c_void_p(xkb.xkb_state_new(ctypes.c_void_p(keymap)))
            typed = {chr(xkb.xkb_state_key_get_utf32(state, key)) for key in range(9, 100)}
            self.assertGreater(len(typed & set("abcdefghijklmnopqrstuvwxyz")), 20, code)


class Languages(unittest.TestCase):
    def test_every_language_can_be_generated(self):
        """Debian lists Hindi without the .UTF-8 that the others have."""
        listed = pathlib.Path("/usr/share/i18n/SUPPORTED")
        if not listed.exists():
            self.skipTest("needs Debian's list of languages")
        code = (HERE / "apply").read_text().partition("\ntry:\n    main()")[0]
        with tempfile.TemporaryDirectory() as folder:
            for locale, *_ in rules.languages():
                file = pathlib.Path(folder, "locale.gen")
                file.write_text("".join(f"# {line}\n" for line in listed.read_text().splitlines()))
                apply = {"__name__": "apply"}
                exec(compile(code.replace("/etc/locale.gen", str(file)), "apply", "exec"), apply)
                did = []

                def run(*command, **_how):
                    did.append(command)
                    if command[0] == "update-locale":
                        raise InterruptedError      # what follows is not for this computer
                apply["run"] = run
                self.assertRaises(InterruptedError, apply["save_region"], {"language": locale, "zone": "UTC", "layout": "us"})
                chosen = [line for line in file.read_text().splitlines() if line[0] != "#"]
                self.assertEqual([line.replace(".UTF-8", "") for line in chosen], [f"{locale} UTF-8"])
                self.assertEqual(did, [("locale-gen",), ("update-locale", f"LANG={locale}.UTF-8")])


class Storage(unittest.TestCase):
    def test_damaged_answers_are_asked_again(self):
        """The stick was pulled out while they were written."""
        script = (HERE.parents[1] / "lib/live/config/9994-valcon-setup").read_text()
        with tempfile.TemporaryDirectory() as folder:
            here = pathlib.Path(folder)
            (here / "kept/setup").mkdir(parents=True)
            (here / "kept/setup/answers.json").write_text("{")
            (here / "sddm.conf").write_text("[Autologin]\nUser=valcon\n")
            for name, does in (("mountpoint", "true"), ("apply", "exit $(cat $0.fails)"), ("enable", "echo $1 >> $0.log")):
                (here / name).write_text(f"#!/bin/sh\n{does}\n")
                (here / name).chmod(0o755)
            for old, new in (("/run/live/persistence/valcon-storage", here / "kept"), ("/var/lib/live/config/", f"{here}/"),
                             ("/etc/sddm.conf", here / "sddm.conf"), ("/usr/lib/valcon-setup/", f"{here}/")):
                script = script.replace(old, str(new))
            for fails, asked in ((0, False), (1, True)):
                (here / "valcon-setup").unlink(missing_ok=True)
                (here / "apply.fails").write_text(str(fails))
                subprocess.run(["sh", "-c", script], env={**os.environ, "PATH": f"{here}:{os.environ['PATH']}"}, check=True, stdout=subprocess.DEVNULL)
                self.assertEqual((here / "enable.log").exists(), asked)


    def test_good_answers_that_can_not_be_saved_are_not_asked_again(self):
        """With a full stick, the setup could not save them either, and nobody would get past it."""
        code = (HERE / "apply").read_text().partition("\ntry:\n    main()")[0]
        apply = {"__name__": "apply"}
        exec(compile(code, "apply", "exec"), apply)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(sys, "argv", ["apply", "--again"]):
            apply["STORAGE"] = pathlib.Path(folder)
            answers = pathlib.Path(folder, "setup/answers.json")
            answers.parent.mkdir()
            answers.write_text('{"language": "de_DE", "layout": "de", "zone": "Europe/Berlin"}')
            for error in (OSError(28, "No space left on device"), subprocess.CalledProcessError(1, "locale-gen")):
                apply["save_region"] = mock.Mock(side_effect=error)
                apply["main"]()
                apply["save_region"].assert_called_once()
            for damaged in ("{", '{"language": "de_DE"}', '{"language": "xx", "layout": "de", "zone": "UTC"}'):
                answers.write_text(damaged)
                with self.assertRaises((ValueError, KeyError, SystemExit)):
                    apply["main"]()


class Window(unittest.TestCase):
    """The questions themselves. Nothing is saved and no network is touched."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        sys.path.append(str(HERE.parents[4] / "desktops/kde/includes/usr/lib/valcon"))
        try:
            loader = importlib.machinery.SourceFileLoader("setup_window", str(HERE / "window"))
            cls.window = importlib.util.module_from_spec(importlib.util.spec_from_loader("setup_window", loader))
            loader.exec_module(cls.window)
        except ImportError as e:
            raise unittest.SkipTest(f"PySide6 is not installed: {e}")
        cls.app = cls.window.prepare([])

    def setUp(self):
        for where, name, value in ((self.window.Region, "use_layout", lambda _page: None), (self.window.Setup, "save", lambda _setup: None),
                                   (self.window, "nmcli", lambda *_: "")):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_without_the_last_question_it_goes_on_to_the_desktop(self):
        """Valcon Storage is open, so the installer can't run."""
        for option, then in (("quiet", "try"), ("quiet valcon.install", "install")):
            line = tempfile.NamedTemporaryFile("w")
            line.write(option)
            line.flush()
            real = pathlib.Path
            with mock.patch.object(self.window, "Path", lambda path: real(line.name if path == "/proc/cmdline" else path)), \
                    mock.patch.object(self.window, "STORAGE", pathlib.Path("/")):     # a mount, like the open storage
                setup = self.window.Setup(live=True, resume=False)
                self.assertEqual(len(setup.pages), 1)
                setup.forward()
            self.assertEqual(setup.answers["next"], then)
            line.close()

    def test_the_window_lives_while_it_connects(self):
        from PySide6.QtCore import QTimer
        network = "AA\\:BB:70:WPA2:Cafe <b>\n"
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(
                self.window, "nmcli", lambda *args: network if "list" in args else "wifi:disconnected\n"):
            log = pathlib.Path(folder, "log")
            pathlib.Path(folder, "nmcli").write_text(f'#!/bin/sh\necho "$*" >> {log}\nsleep .5\n[ -e {folder}/works ]\n')
            pathlib.Path(folder, "nmcli").chmod(0o755)
            setup = self.window.Setup(live=False, resume=False)
            page = setup.pages[1]
            setup.show_page(page)
            page.list.setCurrentRow(1)
            page.password.setText("a password")
            beats, enters = [], QTimer(interval=50)
            enters.timeout.connect(lambda: (beats.append(time.monotonic()), setup.forward()))     # someone who presses Enter again and again
            with mock.patch.dict(os.environ, PATH=f"{folder}:{os.environ['PATH']}"):
                enters.start()
                setup.forward()
                enters.stop()
                self.assertGreater(len(beats), 4)
                self.assertEqual(log.read_text(), "--wait 25 device wifi connect AA:BB password a password\n")
                self.assertIs(setup.stack.currentWidget(), page)
                self.assertIn("did not connect", setup.error.text())
                self.assertTrue(page.isEnabled())
                pathlib.Path(folder, "works").touch()
                setup.forward()
                self.assertIs(setup.stack.currentWidget(), setup.account)
            with mock.patch.dict(os.environ, PATH="/nowhere"):
                self.assertFalse(self.window.finished_well("nmcli"))


if __name__ == "__main__":
    unittest.main()
