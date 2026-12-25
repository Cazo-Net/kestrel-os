#!/usr/bin/env python3
"""Tests of what the buttons below the calendar open: python3 test_day.py"""
import runpy
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
DAY = Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon/day"
app_for = runpy.run_path(str(DAY if DAY.exists() else "/usr/lib/valcon/day"))["app_for"]


class App:
    def __init__(self, name, categories, shown=True):
        self.get_id, self.get_categories, self.should_show = lambda: name, lambda: categories, lambda: shown


STORE = App("valcon-store.desktop", "Qt;System;")
MERKURO = App("org.kde.merkuro.calendar.desktop", "Qt;KDE;Office;Calendar;")
MAIL = App("thunderbird.desktop", None)


class Day(unittest.TestCase):
    def test_without_such_an_app_the_store_shows_some(self):
        self.assertIsNone(app_for("Calendar", [STORE, MAIL], STORE))
        self.assertIsNone(app_for("Clock", [STORE, MERKURO, App("clock.desktop", "Clock;", shown=False)]))

    def test_the_chosen_app_comes_first(self):
        self.assertIs(app_for("Calendar", [STORE, MERKURO, MAIL], MAIL), MAIL)
        self.assertIs(app_for("Calendar", [STORE, MERKURO], STORE), MERKURO)


if __name__ == "__main__":
    unittest.main(verbosity=2)
