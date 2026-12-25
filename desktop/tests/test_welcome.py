#!/usr/bin/env python3
"""Checks of the welcome tour. Needs PySide6; needs no screen and no Plasma."""
import importlib.machinery
import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.dont_write_bytecode = True
SOURCE = pathlib.Path(__file__).resolve().parents[1] / "desktops/kde/includes"
PROGRAM = SOURCE / "usr/bin/valcon-welcome"
sys.path.append(str(SOURCE.parents[2] / "apps/includes/usr/lib/valcon-apps"))

try:
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QColor, QImage, QPalette
    from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel
except ImportError as e:
    raise unittest.SkipTest(f"PySide6 is not installed: {e}")

loader = importlib.machinery.SourceFileLoader("valcon_welcome", str(PROGRAM))
welcome = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_welcome", loader))
loader.exec_module(welcome)

THEMES = {name: {"title": f"Valcon {name.title()}", "description": name, "scheme": f"Valcon{name.title()}"}
          for name in ("dark", "light", "forest")}
KEYS = [("Terminal", "Meta+Return"), ("Search for anything", "Meta+Space or Alt+Space"), ("Close the window", "Not set")]


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        (self.dir / "applications").mkdir()
        (self.dir / "cmdline").write_text("boot=live quiet splash\n")
        self.patch(welcome, SEEN=self.dir / "state/seen", CMDLINE=self.dir / "cmdline", LIVE=self.dir / "live",
                   TOOLS=self.dir / "tools.list")
        picture = QImage(16, 9, QImage.Format.Format_RGB32)
        picture.fill(0)
        picture.save(str(self.dir / "preview.png"))
        themes = {name: {**theme, "preview": str(self.dir / "preview.png")} for name, theme in THEMES.items()}
        self.patch(welcome.desktop, themes=lambda: themes, current_theme=lambda: "dark", shortcuts=lambda: KEYS)
        env = mock.patch.dict(os.environ, XDG_DATA_DIRS=str(self.dir), XDG_DATA_HOME=str(self.dir / "home"))
        env.start()
        self.addCleanup(env.stop)

    def patch(self, target, **values):
        for name, value in values.items():
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def install(self, *names):
        for name in names:
            (self.dir / f"applications/{name}.desktop").write_text("[Desktop Entry]\nType=Application\nName=x\nExec=true\n")

    def text(self, tour, page):
        return "\n".join(w.text() for w in tour.pages.widget(page).findChildren(QLabel))


class FirstStart(Case):
    def test_opens_once_per_user(self):
        self.assertTrue(welcome.is_first_start())
        welcome.SEEN.parent.mkdir()
        welcome.SEEN.touch()
        self.assertFalse(welcome.is_first_start())

    def test_stays_away_from_the_installer_and_when_told_to(self):
        for option in ("valcon.install", "valcon.nowelcome"):
            (self.dir / "cmdline").write_text(f"boot=live {option}\n")
            self.assertFalse(welcome.is_first_start(), option)

    def test_a_later_login_ends_without_loading_qt(self):
        (self.dir / "valcon").mkdir()
        (self.dir / "valcon/welcome-seen").touch()
        r = subprocess.run([sys.executable, "-X", "importtime", str(PROGRAM), "--first-start"], capture_output=True, text=True,
                           timeout=30, env={**os.environ, "XDG_STATE_HOME": str(self.dir)})
        self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertNotIn("PySide6", r.stderr)


class OnlyWhatIsThere(Case):
    def test_apps(self):
        self.install("valcon-customize", "valcon-inspector")
        text = self.text(welcome.Tour(), 3)
        for title, there in (("Customize", True), ("Inspector", True), ("Recon", False), ("Valcon AI", False), ("Security tools", False)):
            self.assertEqual(title in text, there, title)

    def test_no_text_is_cut_when_every_app_is_there(self):
        self.install(*(name for name, _title, _text in welcome.APPS), "valcon-move")
        welcome.TOOLS.write_text("Discover|amass|go\n")
        tour = welcome.Tour()
        tour.show()
        for number in range(tour.pages.count()):
            tour.show_page(number)
            self.app.processEvents()
            for label in tour.pages.widget(number).findChildren(QLabel):
                if label.wordWrap():
                    self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()), label.text())

    def test_tools_are_counted_without_data(self):
        welcome.TOOLS.write_text("# stage | command\nDiscover|amass|go\nScan|nuclei|go\nData|seclists|git\n")
        self.assertIn("2 tools", self.text(welcome.Tour(), 3))

    def test_shortcuts_are_the_users_own_and_unset_ones_are_left_out(self):
        text = self.text(welcome.Tour(), 2)
        self.assertIn("Terminal\nMeta\nEnter", text)
        self.assertNotIn("Close the window", text)

    def test_the_installer_is_named_only_in_a_live_system_that_has_it(self):
        self.install("io.calamares.calamares")
        self.assertNotIn("Keep Valcon on this computer", self.text(welcome.Tour(), 4))
        welcome.LIVE.mkdir()
        tour = welcome.Tour()
        self.assertIn("Keep Valcon on this computer", self.text(tour, 4))
        self.assertIn("forgets your changes", self.text(tour, 0))

    def test_the_move_from_windows_is_offered_once_changes_stay(self):
        self.install("valcon-move")
        self.assertIn("Coming from Windows?", self.text(welcome.Tour(), 4))
        welcome.LIVE.mkdir()
        self.assertNotIn("Coming from Windows?", self.text(welcome.Tour(), 4))

    def test_permission_reminder_is_always_there(self):
        self.assertIn("Test only with permission", self.text(welcome.Tour(), 4))


class Moving(Case):
    def test_next_back_and_the_end(self):
        tour = welcome.Tour()
        tour.show()
        self.assertFalse(tour.back.isVisible())
        tour.next.click()
        self.assertEqual(tour.pages.currentIndex(), 1)
        tour.back.click()
        for _ in range(4):
            tour.next.click()
        self.assertFalse(tour.skip.isVisible())
        self.assertTrue(tour.isVisible())
        tour.next.click()
        self.assertFalse(tour.isVisible())

    def test_skip_closes_it_from_the_first_page(self):
        tour = welcome.Tour()
        tour.show()
        tour.skip.click()
        self.assertFalse(tour.isVisible())

    def test_quick_theme_clicks_end_on_the_last_one(self):
        log = self.dir / "log"
        tool = self.dir / "tool"
        tool.write_text(f"#!/bin/sh\nsleep 0.2\necho $2 >> {log}\n")
        tool.chmod(0o755)
        self.patch(welcome, TOOL=str(tool))
        tour = welcome.Tour()
        choices = tour.pages.widget(1).findChildren(welcome.Choice)
        for choice in choices:
            choice.click()
        self.assertEqual([c.isChecked() for c in choices], [False, False, True])
        while tour.running:
            tour.running.waitForFinished(5000)
        self.assertEqual(log.read_text().split(), ["dark", "forest"])

    def test_closing_it_waits_for_the_last_theme(self):
        log, tool = self.dir / "log", self.dir / "tool"
        tool.write_text(f"#!/bin/sh\nsleep 0.2\necho $2 >> {log}\n")
        tool.chmod(0o755)
        self.patch(welcome, TOOL=str(tool))
        tour = welcome.Tour()
        tour.show()
        for name in ("light", "forest"):
            tour.set_theme(name)
        tour.close()
        self.assertEqual(log.read_text().split(), ["light", "forest"])

    def test_a_theme_that_does_not_start_does_not_block_the_next(self):
        self.patch(welcome, TOOL="/nowhere/tool")
        tour = welcome.Tour()
        tour.show()
        with mock.patch.object(welcome.ui, "tell") as said:
            tour.set_theme("light")
            tour.set_theme("forest")
            tour.close()
        self.assertEqual(said.call_count, 2)
        self.assertIsNone(tour.running)

    def test_opens_on_a_full_disk(self):
        with mock.patch.object(pathlib.Path, "touch", side_effect=OSError(28, "No space left on device")):
            self.assertIsInstance(welcome.tour(), welcome.Tour)

    def test_a_new_theme_recolors_the_open_tour(self):
        old = self.app.palette()
        self.addCleanup(self.app.setPalette, old)
        tour = welcome.Tour()
        tour.show()
        QTimer.singleShot(0, lambda: self.app.setPalette(QPalette(QColor("#123456"), QColor("#654321"))))
        QTimer.singleShot(200, self.app.quit)
        self.app.exec()
        new = self.app.palette()
        self.assertNotEqual(new.color(QPalette.ColorRole.Window), old.color(QPalette.ColorRole.Window))
        for widget in (tour, tour.next, tour.pages.widget(1)):
            self.assertEqual(widget.palette().color(QPalette.ColorRole.Window), new.color(QPalette.ColorRole.Window))

    def test_every_button_can_be_named_by_a_screen_reader(self):
        self.install("valcon-customize")
        for button in welcome.Tour().findChildren(QAbstractButton):
            self.assertTrue(button.accessibleName() or button.text())


if __name__ == "__main__":
    unittest.main()
