#!/usr/bin/env python3
"""Tests of "Does my game run?": python3 test_can_run.py [folder for screenshots].

The games are made up of empty files with the names that real ones have. Needs Valcon's files where the image has them, python3-pyside6,
openssl and a display.
"""
import json
import os
import pathlib
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None
sys.path[:0] = ["/usr/lib/valcon-apps", "/usr/lib/valcon-gaming", "/usr/lib/valcon"]
sys.dont_write_bytecode = True

from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel

import can_run
import can_run_window
import shooters

anticheat, app = can_run_window.anticheat, QApplication([])
TOOL = "/usr/bin/valcon-gaming"
HOME = pathlib.Path(home.name)
GOOD = [("Secure Boot", True, "On"), ("TPM 2.0", True, "Found"), ("Memory protection", True, "Found"), ("Drivers", True, "All signed by Debian")]


def program(name=""):
    """The start of a Windows program that says its product name."""
    said = "ProductName\0\0".encode("utf-16-le") + f"{name}\0".encode("utf-16-le") if name else b""
    return b"MZ" + bytes(200) + said + bytes(20)


def put(*files, **texts):
    for name in files:
        path = HOME / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(program() if name.lower().endswith((".exe", ".msi")) else b"")
    return HOME / files[0]


class Case(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch("windows.entry", return_value=None))
        self.checks = self.enterContext(mock.patch.object(anticheat, "checks", return_value=GOOD))
        self.strict = self.enterContext(mock.patch.object(anticheat, "strict", return_value=False))
        self.served = self.enterContext(mock.patch.object(anticheat, "served", return_value=True))
        self.reported = self.enterContext(mock.patch.object(anticheat, "reported", return_value=[]))

    def tearDown(self):
        for place in HOME.iterdir():
            shutil.rmtree(place) if place.is_dir() and not place.is_symlink() else place.unlink()
        can_run.desks.cache_clear()


class TestLook(Case):
    def ask(self, path):
        verdict = can_run.ask(path)
        return verdict.answer, verdict.game

    def test_programs_without_anticheat_are_left_alone(self):
        self.assertEqual(self.ask(put("Downloads/npp.8.7.Installer.x64.exe")), ("none", ""))
        self.assertEqual(self.ask(put("work/tool/bin/tool.exe", "work/tool/readme.txt")), ("none", ""))

    def test_steam_says_which_game_it_is(self):
        steam = "disk/steamapps/"
        path = put(steam + "common/Apex Legends/r5apex.exe", steam + "common/Apex Legends/EasyAntiCheat/easyanticheat_x64.so")
        (HOME / steam / "appmanifest_1172470.acf").write_text('"AppState"\n{\n"appid" "1172470"\n"installdir"\t\t"Apex Legends"\n}')
        (HOME / steam / "appmanifest_570.acf").write_text('"AppState"\n{\n"installdir"\t\t"dota 2 beta"\n}')
        self.assertEqual(self.ask(path), ("no", "Apex Legends"))  # the list knows better than the file for Linux
        self.assertEqual(can_run.look(path).owned, "steam")

    def test_a_game_that_we_looked_up_ourselves(self):
        steam = "disk/steamapps/"
        path = put(steam + "common/RobRun/RobRun.exe", steam + "common/RobRun/EasyAntiCheat/EasyAntiCheat_EOS_Setup.exe")
        (HOME / steam / "appmanifest_4262460.acf").write_text('"AppState"\n{\n"appid" "4262460"\n"installdir"\t\t"RobRun"\n}')
        self.assertEqual(self.ask(path), ("no", "ROB RUN"))

    def test_epic_says_which_game_it_is(self):
        path = put("big/thing/FortniteGame/Binaries/Win64/Some-Win64-Shipping.exe", "big/thing/EasyAntiCheat/EasyAntiCheat_EOS_Setup.exe")
        (HOME / "big/thing/.egstore").mkdir()
        (HOME / "big/thing/.egstore/ABC.mancpn").write_text(json.dumps({"CatalogNamespace": "fn", "AppName": "Fortnite"}))
        self.assertEqual(self.ask(path), ("locked-start", "Fortnite"))

    def test_the_anticheat_s_own_note_says_which_game_it_is(self):
        path = put("big/x/start_protected_game.exe", "big/x/EasyAntiCheat/Settings.json")
        (HOME / "big/x/EasyAntiCheat/Settings.json").write_text(json.dumps({"title": "?", "sandboxid": "fn"}))
        self.assertEqual(self.ask(path), ("locked-start", "Fortnite"))

    def test_the_name_of_an_installer_is_enough(self):
        for name, wanted in {"Install VALORANT.exe": ("no", "Valorant"), "FortniteClient-Win64-Shipping.exe": ("locked-start", "Fortnite"),
                             "rust-init.exe": ("none", ""), "Rust.exe": ("none", ""), "Marathon.exe": ("none", "")}.items():
            self.assertEqual(self.ask(put(f"Downloads/{name}")), wanted, name)

    def test_the_product_name_is_read(self):
        path = put("Downloads/setup.exe")
        path.write_bytes(program("Battlefield™ 6"))
        self.assertEqual(self.ask(path), ("no", "Battlefield 6"))

    def test_the_installers_of_real_games(self):
        """The names in these files are those of the real ones, on 24 December 2026."""
        for name, title, wanted in (("RobloxPlayerInstaller.exe", "Roblox Bootstrapper", ("no", "Roblox")),
                                    ("RobloxPlayerInstaller (1).exe", "", ("no", "Roblox")),
                                    ("EAappInstaller.exe", "EA app", ("none", "")), ("MediaPlayer.exe", "Media Player", ("none", ""))):
            path = put(f"Downloads/{name}")
            path.write_bytes(program(title))
            self.assertEqual(self.ask(path), wanted, name)

    def test_the_installer_of_an_anticheat_alone(self):
        verdict = can_run.ask(put("Downloads/FACEITInstaller_64.exe"))
        self.assertEqual((verdict.answer, verdict.title), ("no", "FACEIT doesn't run on Linux"))
        for name in ("EasyAntiCheat_EOS_Setup.exe", "easyanticheat_eos_setup"):
            verdict = can_run.ask(put(f"Downloads/{name}"))
            self.assertEqual((verdict.answer, verdict.title), ("unknown", "Easy Anti-Cheat comes with its games"))
        path = put("big/thing/EasyAntiCheat/EasyAntiCheat_EOS_Setup.exe")  # with its game, the game counts
        (HOME / "big/thing/EasyAntiCheat/Settings.json").write_text(json.dumps({"sandboxid": "fn"}))
        self.assertEqual(self.ask(path), ("locked-start", "Fortnite"))

    def test_a_game_made_with_unreal(self):
        """The starter says nothing about the game, and the anti-cheat lies further down."""
        top = "stuff/Wuthering Waves Game/"
        starter = put(top + "Wuthering Waves.exe", top + "Engine/x", top + "Client/Binaries/Win64/Client-Win64-Shipping.exe",
                      top + "Client/Binaries/Win64/AntiCheatExpert/ACE-Setup64.exe")
        starter.write_bytes(program("BootstrapPackagedGame"))
        for name in ("Wuthering Waves.exe", "Client/Binaries/Win64/Client-Win64-Shipping.exe", "Client/Binaries/Win64/AntiCheatExpert/ACE-Setup64.exe"):
            self.assertEqual(self.ask(HOME / top / name), ("yes", "Wuthering Waves"), name)
        real = put("stuff/Mystery/Engine/x", "stuff/Mystery/Client/Binaries/Win64/Client-Win64-Shipping.exe",
                   "stuff/Mystery/Client/Binaries/Win64/BattlEye/BEService_x64.exe").parents[1] / "Client/Binaries/Win64/Client-Win64-Shipping.exe"
        self.assertEqual(self.ask(real), ("unknown", "Mystery"))

    def test_a_game_that_nobody_knows(self):
        path = put("stuff/Mystery/Mystery.exe", "stuff/Mystery/BattlEye/BEService_x64.exe")
        verdict = can_run.ask(path)
        self.assertEqual((verdict.answer, verdict.game, verdict.guard), ("unknown", "Mystery", ["BattlEye"]))
        self.assertRegex(verdict.text, r"\d+ of \d+ games with BattlEye")
        put("stuff/Mystery/BattlEye/BEClient_x64.so")
        self.assertEqual(self.ask(path), ("yes", "Mystery"))
        self.assertEqual(self.ask(put("stuff/Other/Other.exe", "stuff/Other/EAAntiCheat.Installer.exe")), ("no", "Other"))

    def test_neighbors_in_downloads_say_nothing(self):
        self.assertEqual(self.ask(put("Downloads/tool.exe", "Downloads/EasyAntiCheat_Setup.exe")), ("none", ""))
        self.assertEqual(self.ask(put("mess/tool.exe", "mess/EasyAntiCheat_Setup.exe", *(f"mess/{n}.exe" for n in range(6)))), ("none", ""))
        (HOME / ".config").mkdir()
        (HOME / ".config/user-dirs.dirs").write_text('XDG_DOWNLOAD_DIR="$HOME/Téléchargements"\n')
        can_run.desks.cache_clear()
        self.assertEqual(self.ask(put("Téléchargements/tool.exe", "Téléchargements/EasyAntiCheat_Setup.exe")), ("none", ""))

    def test_hostile_folders(self):
        path = put("x/game/game.exe", "secret/EasyAntiCheat_Setup.exe")
        (HOME / "x/game/EasyAntiCheat").symlink_to(HOME / "secret")
        self.assertEqual(self.ask(path), ("none", ""))
        (HOME / "x/game/EasyAntiCheat").unlink()
        put("x/game/EasyAntiCheat/x")
        for bad in ("[" * 60000, "[]", '{"sandboxid": {"a": 1}}', "\xff", '{"sandboxid": "../../fn"}'):
            (HOME / "x/game/EasyAntiCheat/Settings.json").write_text(bad)
            self.assertEqual(self.ask(path)[0], "unknown", bad[:20])
        (HOME / "x/game/EasyAntiCheat/Settings.json").unlink()
        os.mkfifo(HOME / "x/game/EasyAntiCheat/Settings.json")
        os.mkfifo(HOME / "x/game/steam_appid.txt")
        self.assertEqual(self.ask(path)[0], "unknown")
        path.write_bytes(program("Evil\u202e\x1b[31m\nname"))
        verdict = can_run.ask(path)
        self.assertTrue((verdict.title + verdict.text + verdict.game).isprintable(), verdict)

    def test_whatever_goes_wrong_is_an_answer(self):
        os.mkfifo(HOME / "pipe.exe")
        for path in (HOME / "pipe.exe", HOME / "nowhere.exe", HOME, "/dev/zero"):
            self.assertEqual(self.ask(path), ("none", ""), path)
        with mock.patch.object(can_run, "names_in", side_effect=lambda _: time.sleep(30)):
            began = time.monotonic()
            self.assertEqual(self.ask(put("x/y/z.exe")), ("none", ""))
            self.assertLess(time.monotonic() - began, 2)

    def test_the_command(self):
        path = put("Downloads/Install VALORANT.exe")
        began = time.monotonic()
        said = subprocess.run([TOOL, "can-run", "--json", path], capture_output=True, text=True)
        print(f"valcon-gaming can-run --json: {time.monotonic() - began:.2f} s", file=sys.stderr)
        told = json.loads(said.stdout)
        self.assertEqual((said.returncode, told["answer"], told["guard"]), (0, "no", ["Riot Vanguard"]))
        self.assertEqual(set(told), {"game", "guard", "answer", "title", "text", "missing", "ways", "doubts"})
        said = subprocess.run([TOOL, "can-run", "--json", "/nowhere\n"], capture_output=True, text=True)
        self.assertEqual((said.returncode, json.loads(said.stdout)["answer"]), (0, "none"))


class TestJudge(Case):
    def judge(self, name):
        game, = (game for game in can_run.known()[0] if game.name == name)
        return can_run.judge(can_run.Found(game, game.name, game.guards))

    def test_a_game_that_wants_to_check_the_start(self):
        verdict = self.judge("Fortnite")
        self.assertEqual((verdict.answer, verdict.missing, verdict.ways[0][0]), ("locked-start", [], "locked-start"))
        self.strict.return_value = True
        self.assertEqual([key for key, _ in self.judge("Fortnite").ways], ["heroic", "geforcenow"])
        self.served.return_value = False
        self.assertEqual(self.judge("Fortnite").ways[0], ["locked-start", "Get it and restart"])
        self.checks.return_value = [("Secure Boot", False, "Turn it on."), *GOOD[1:]]
        verdict = self.judge("Fortnite")
        self.assertEqual((verdict.missing, [key for key, _ in verdict.ways]), ([["Secure Boot", "Turn it on."]], ["geforcenow"]))

    def test_what_players_report_besides_is_said_and_stops_nothing(self):
        self.assertIn("This computer meets the conditions.", self.judge("Fortnite").text)
        self.reported.return_value = [("Processor", "Players report that it asks for AVX-512.")]
        verdict = self.judge("Fortnite")
        self.assertEqual((verdict.answer, verdict.missing, verdict.doubts, verdict.ways[0][0]),
                         ("locked-start", [], [["Processor", "Players report that it asks for AVX-512."]], "locked-start"))
        self.assertIn("maybe not all that players report", verdict.text)
        self.assertNotIn("meets the conditions", verdict.text)
        self.assertEqual(self.judge("Counter-Strike 2").doubts, [])      # it is about games that check the start

    def test_the_others(self):
        self.assertEqual((self.judge("ARC Raiders").answer, self.judge("ARC Raiders").ways[0][0]), ("yes", "steam"))
        with mock.patch("windows.entry", return_value="0000"):
            self.assertEqual((self.judge("Valorant").answer, self.judge("Valorant").ways), ("no", [["windows", "Restart into Windows"]]))
        planned = self.judge("Escape from Tarkov")
        self.assertEqual((planned.answer, planned.title), ("no", "Escape from Tarkov doesn't run on Linux yet"))

    def test_the_short_list_of_shooters_says_the_same(self):
        for names, answer in (([name for name, *_ in shooters.RUN], "yes"), (shooters.REFUSE, "no")):
            for name in names:
                with self.subTest(name):
                    if game := can_run.by_name(name):
                        self.assertEqual(self.judge(game.name).answer, answer)

    def test_a_game_that_runs_only_in_the_copy_from_steam(self):
        self.assertEqual([key for key, _ in self.judge("Dead By Daylight").ways], ["steam"])
        game = can_run.by_name("dead by daylight")
        mine = can_run.judge(can_run.Found(game, game.name, game.guards, owned="epic"))  # then a player's note says what to expect
        self.assertEqual([key for key, _ in mine.ways], ["heroic"])
        self.assertEqual([key for key, _ in self.judge("Fall Guys: Ultimate Knockout").ways], ["steam", "heroic"])

    def test_no_note_leads_into_trouble(self):
        notes = [note for game in can_run.known()[0] for note in game.notes]
        self.assertTrue(notes)
        self.assertFalse([note for note in notes if "Posing" in note or "SteamDeck=" in note or "OWN RISK" in note.upper()])
        self.assertFalse([game.name for game in can_run.known()[0] if game.notes and game.status not in ("runs", "locked")])

    def test_every_game_gets_an_answer(self):
        for game in can_run.known()[0]:
            verdict = can_run.judge(can_run.Found(game, game.name, game.guards))
            self.assertTrue(verdict.title and verdict.text and verdict.answer != "none", game)

    def test_search(self):
        self.assertEqual(can_run.search("fortn")[0].name, "Fortnite")
        self.assertEqual(can_run.search("rainbow six siege x")[0].name, "Tom Clancy's Rainbow Six® Siege X")
        self.assertEqual(can_run.search(" ™ "), [])


class TestReported(unittest.TestCase):
    """The list's note for Fortnite names Linux 7.3 and AVX512F. This computer is made of two files."""

    def test_only_what_this_computer_lacks(self):
        note = " ".join(next(game for game in can_run.known()[0] if game.name == "Fortnite").notes)
        self.assertIn("Linux 7.3+", note)       # if players take these away, the warnings have to go too
        self.assertIn("AVX512F", note)
        with tempfile.TemporaryDirectory() as place, mock.patch.object(anticheat, "PROC", pathlib.Path(place)):
            place = pathlib.Path(place)
            (place / "sys/kernel").mkdir(parents=True)
            self.assertEqual(anticheat.reported(), [])      # nothing can be read, so nothing is claimed
            for linux, flags, names in (("7.3.8+deb13-amd64", "fpu avx2 avx512f avx512dq", []), ("7.10.1", "avx512f", []), ("8.0.0", "avx512f", []),
                                        ("6.12.122+deb13-amd64", "fpu avx2 avx512f", ["Linux"]), ("7.2.9", "avx512f", ["Linux"]),
                                        ("7.3.8", "fpu avx avx2 avx512_fake", ["Processor"]), ("6.12.122", "fpu sse4_2", ["Linux", "Processor"]),
                                        ("\x1b[2J", "", ["Processor"])):
                (place / "sys/kernel/osrelease").write_text(linux + "\n")
                (place / "cpuinfo").write_text(f"processor\t: 0\nmodel name\t: Some avx512f CPU\nflags\t\t: {flags}\nbugs\t\t: x\n\nprocessor\t: 1\nflags\t\t: {flags}\n")
                found = anticheat.reported()
                self.assertEqual([name for name, _text in found], names, (linux, flags))
                for _name, text in found:
                    self.assertIn("Players report", text)
                    self.assertNotIn("\x1b", text)
            (place / "sys/kernel/osrelease").write_text("6.12.122+deb13-amd64\n")
            self.assertIn("runs Linux 6.12. ", anticheat.reported()[0][1])


class TestKeys(unittest.TestCase):
    """The keys that the boot loader passes on. openssl makes certificates like the real ones."""

    def test_only_unknown_ones_are_named(self):
        with tempfile.TemporaryDirectory() as place:
            place = pathlib.Path(place)

            def certificate(name):
                subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", f"/O=Somebody/CN={name}", "-keyout", "/dev/null",
                                "-outform", "DER", "-out", place / "one.der"], check=True, capture_output=True)
                data = (place / "one.der").read_bytes()
                return anticheat.X509 + struct.pack("<III", 28 + 16 + len(data), 0, 16 + len(data)) + bytes(16) + data
            hashes = bytes(16) + struct.pack("<III", 28 + 48, 0, 48) + bytes(48)
            var = place / anticheat.KEYS / "MokListRT-605dab50-e046-4300-abb6-3dd810dd8b23"
            var.parent.mkdir(parents=True)
            with mock.patch.object(anticheat, "SYS", place):
                self.assertEqual(anticheat.own_keys(), [])
                debian = certificate("Debian Secure Boot CA")
                var.write_bytes(b"\6\0\0\0" + debian + hashes)
                self.assertEqual(anticheat.own_keys(), [])
                var.write_bytes(b"\6\0\0\0" + debian + hashes + certificate("DKMS module signing key"))
                self.assertEqual(anticheat.own_keys(), ["DKMS module signing key"])
                with mock.patch.object(anticheat.drivers, "nvidia_here", return_value=None):
                    name, good, text = anticheat.checks()[3]
                self.assertFalse(good)
                self.assertIn("DKMS module signing key", text)
                for cut in range(0, 400, 7):  # nothing of it may stop the check
                    var.write_bytes((b"\6\0\0\0" + debian)[:cut])
                    anticheat.own_keys()


class TestWindow(Case):
    def open(self, path="", status="installed"):
        gaming = can_run_window.gaming
        self.enterContext(mock.patch.object(gaming, "status", return_value=status))
        self.playing = self.enterContext(mock.patch.object(gaming, "playing", return_value=False))
        self.started = self.enterContext(mock.patch.object(can_run_window.QProcess, "startDetached"))
        self.tool = HOME / "tool"
        self.enterContext(mock.patch.multiple(can_run_window, AS_ROOT="env", TOOL=str(self.tool)))
        self.window = can_run_window.Window(str(path))
        self.window.show()
        self.addCleanup(self.window.deleteLater)

    def shot(self, name):
        for _ in range(5):
            app.processEvents()
        if SHOTS:
            self.window.grab().save(str(SHOTS / f"{name}.png"))

    def reads(self):
        app.processEvents()
        return "\n".join(part.text() for kind in (QLabel, QAbstractButton) for part in self.window.findChildren(kind) if part.isVisible())

    def press(self, name):
        app.processEvents()
        found = [part for part in self.window.findChildren(QAbstractButton) if part.isVisible() and name in (part.text(), part.accessibleName())]
        self.assertTrue(found, f"{name} is not in {self.reads()}")
        found[0].click()

    def until(self, text):
        end = time.monotonic() + 15
        while text not in self.reads():
            self.assertLess(time.monotonic(), end, self.reads())

    def test_the_window_shows_what_players_say(self):
        self.open()
        self.window.field.setText("dead by day")
        self.press("More about Dead By Daylight")
        self.assertIn("What players say about it", self.reads())
        self.assertIn("Epic Games Store is broken on Linux. Steam Recommended. Some of it may be old.", self.reads())
        self.shot("players")

    def test_looking_up_a_game(self):
        self.open()
        self.window.field.setText("call of duty")
        self.assertIn("Ricochet", self.reads())
        self.shot("search")
        self.window.field.setText("no such game")
        self.assertIn("Not on the list", self.reads())
        self.window.field.setText("arc raid")
        self.press("More about ARC Raiders")
        self.assertIn("ARC Raiders runs on Linux", self.reads())
        self.assertNotIn("Try it anyway", self.reads())
        self.shot("runs")
        self.press("Back")
        self.assertEqual(self.window.field.text(), "arc raid")
        self.press("More about ARC Raiders")
        self.press("Open Steam")
        self.started.assert_called_once_with(str(self.tool), ["steam", "steam://store/1808500"])

    def test_the_restart_into_the_locked_start(self):
        self.open(put("Downloads/FortniteLauncher.exe"))
        self.shot("ready")
        self.assertIn("anti-cheat service from Epic", self.reads())
        self.tool.write_text("#!/bin/sh\necho Not today\nexit 1\n")
        self.tool.chmod(0o755)
        self.press("Restart for it")
        self.until("Not today")
        self.tool.write_text(f"#!/bin/sh\necho $@ > {HOME}/called\n")
        self.press("Restart for it")
        self.until("The next start is made for Fortnite")
        self.assertEqual((HOME / "called").read_text(), "anticheat\n")
        with mock.patch.object(can_run_window, "leave") as leave:
            self.press("Restart")
        leave.assert_called_once_with("Reboot")

    def test_what_players_report_besides_is_shown_with_the_conditions(self):
        self.reported.return_value = [("Processor", "Players report that the anti-cheat asks for a processor with AVX-512, and this one doesn't have it.")]
        self.open(put("Downloads/FortniteLauncher.exe"))
        self.assertIn("maybe not all that players report", self.reads())
        self.assertIn("a processor with AVX-512, and this one doesn't have it", self.reads())
        self.assertIn("Restart for it", self.reads())      # it is a report, so the way stays open
        self.shot("reported")

    def test_what_is_missing(self):
        self.checks.return_value = [("Secure Boot", False, "Turn it on in your computer's BIOS."), *GOOD[1:3],
                                    ("Drivers", False, "NVIDIA's driver is signed on this computer, and Epic doesn't accept that. No setting changes it.")]
        self.open(put("Downloads/FortniteLauncher.exe"))
        self.assertIn("2 of its conditions are not met", self.reads())
        self.assertNotIn("Restart for it", self.reads())
        self.shot("missing")
        with mock.patch.object(QApplication, "exit") as leave:
            self.press("Try it anyway")
        leave.assert_called_once_with(can_run_window.ANYWAY)

    def test_without_the_gaming_mode_it_comes_first(self):
        self.open(put("Downloads/FortniteLauncher.exe"), "not installed")
        self.assertNotIn("Restart for it", self.reads())
        self.press("Set up the gaming mode")
        self.assertEqual(self.started.call_args.args[1][-1], can_run_window.gaming.WINDOW)

    def test_the_gaming_account_changes_no_start(self):
        self.open()
        self.playing.return_value = True
        self.window.choose(can_run.look(put("Downloads/FortniteLauncher.exe")))
        self.assertIn("Do this in your work account", self.reads())
        self.assertNotIn("Restart for it", self.reads())
        self.press("Open it")
        self.started.assert_called_once_with(str(self.tool), ["play", "geforcenow"])

    def test_in_the_locked_start_it_says_what_heroic_needs(self):
        self.strict.return_value = True
        self.open(put("Downloads/FortniteLauncher.exe"))
        self.assertIn("Fortnite can run now", self.reads())
        self.assertIn("broken or denied anti-cheat", self.reads())
        self.shot("now")

    def test_a_game_that_refuses_linux(self):
        self.open(put("Downloads/Install VALORANT.exe"))
        self.assertIn("Look it up", self.reads())
        self.shot("refuses")


if __name__ == "__main__":
    unittest.main(verbosity=2)
