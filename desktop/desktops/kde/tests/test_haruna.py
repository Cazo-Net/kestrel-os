#!/usr/bin/env python3
"""What /usr/local/bin/haruna gives to the video player."""
import os
import pathlib
import subprocess
import tempfile
import unittest
import urllib.parse

SCRIPT = pathlib.Path(__file__).parent.parent / "includes/usr/local/bin/haruna"


class Player(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = pathlib.Path(folder.name)
        player = self.home / "player"
        player.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n")
        player.chmod(0o755)
        self.script = self.home / "script"
        self.script.write_text(SCRIPT.read_text().replace("/usr/bin/haruna", str(player)))

    def play(self, *files):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.home)}
        return subprocess.run(["sh", self.script, *files], env=env, capture_output=True, text=True, check=True).stdout.splitlines()

    def test_one_file_stays_as_it_is(self):
        self.assertEqual(self.play("/a/one song.mp3"), ["/a/one song.mp3"])

    def test_several_files_become_one_list(self):
        songs = ["/a/two  spaces.mp3", "/a/100% #1.mp3", "/a/أغنية.mp3", "/a/new\nline.mp3"]
        given = self.play(*songs, "https://example.org/a%20b.mp3")
        self.assertEqual(given, [f"{self.home}/valcon-playlist.m3u"])
        lines = pathlib.Path(given[0]).read_text().splitlines()
        self.assertEqual([urllib.parse.unquote(line) for line in lines[:-1]], songs)
        self.assertEqual(lines[-1], "https://example.org/a%20b.mp3")

    def test_an_option_is_not_a_song(self):
        self.assertEqual(self.play("--ytdlfs", "best", "/a/film.mp4"), ["--ytdlfs", "best", "/a/film.mp4"])


if __name__ == "__main__":
    unittest.main()
