#!/usr/bin/env python3
"""Tests of what the page "Games" says about anti-cheat: python3 test_games_page.py. Needs Valcon's files where the image has them, and a display."""
import os
import sys
import tempfile
import unittest
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
sys.path[:0] = ["/usr/lib/valcon-settings", "/usr/lib/valcon-apps", "/usr/lib/valcon-gaming", "/usr/lib/valcon"]
sys.dont_write_bytecode = True

from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel

app = QApplication([])
import frames
import library
from pages import games


class TestGames(unittest.TestCase):
    def test_a_game_with_trouble_has_a_note(self):
        mine = [library.Game("1172470", "Apex Legends", "steam"), library.Game("1808500", "ARC Raiders", "steam"), library.Game("1172470", "A file", "own")]
        page = games.Games(mock.Mock(modules={}))
        self.addCleanup(page.deleteLater)
        with mock.patch.object(library, "games", return_value=(mine, {})):
            page.show_state(page.load())
        for card in page.cards:  # as after the first look at the system
            card.body.setEnabled(True)
        said = [label.text() for label in page.findChildren(QLabel)]
        self.assertEqual([text for text in said if text.startswith("In Steam")], ["In Steam. Its maker doesn't allow Linux online.", "In Steam"])
        with mock.patch.object(games, "open_app") as opened, mock.patch.object(page, "do", side_effect=lambda change: change()):
            next(button for button in page.findChildren(QAbstractButton) if button.text() == "Look up").click()
        opened.assert_called_once_with(games.TOOL, "can-run")

    def test_the_frame_limits_fit_the_monitor(self):
        page = games.Games(mock.Mock(modules={}))
        self.addCleanup(page.deleteLater)
        monitor = frames.Monitor("DP-1", 2560, 1440, 143.97, 143.97, "a", True)
        fits = ["None", "30", "60", "120", "141"], "only below 144 Hz"
        for found, words, note in (([], ["None", "30", "60"], "works at once"), ([monitor], *fits), ([], *fits)):  # the last: no answer
            with mock.patch.object(library, "games", return_value=([], {})), mock.patch.object(frames, "ask", return_value=found):
                page.show_state(page.load())
            self.assertEqual([shown for _value, shown in page.limit.control.options], words)
            self.assertEqual(page.limit.control.value(), 0)
            self.assertTrue([label for label in page.limit.findChildren(QLabel) if note in label.text()], note)


if __name__ == "__main__":
    unittest.main(verbosity=2)
