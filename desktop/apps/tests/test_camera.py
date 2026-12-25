#!/usr/bin/env python3
"""Tests of Valcon Camera: python3 test_camera.py [folder for screenshots].

Needs a display and python3-pyside6.qtmultimedia. No camera is used: the pictures are made up here.
"""
import os
import pathlib
import resource
import shutil
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
for name in ("XDG_CONFIG_HOME", "XDG_CONFIG_DIRS"):
    os.environ.pop(name, None)
LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))
sys.path.append(str(LIB.parents[4] / "desktops/kde/includes/usr/lib/valcon"))     # what all of Valcon's windows are made of
SHOTS = pathlib.Path(sys.argv.pop()) if len(sys.argv) > 1 and not sys.argv[-1].startswith(("-", "Test")) else None

from PySide6.QtCore import QEvent, QSize, Qt, QUrl
from PySide6.QtGui import QColor, QImage, QKeyEvent
from PySide6.QtMultimedia import QMediaPlayer, QVideoFrame, QVideoFrameInput
from PySide6.QtWidgets import QApplication

from valcon_apps import ui
from valcon_camera import window

app = QApplication([])


def scene(width=640, height=360):
    """Blue on the left, red on the right."""
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor("blue"))
    for x in range(width // 2, width):
        for y in range(height):
            image.setPixelColor(x, y, QColor("red"))
    return image


SCENE = scene()


class FakeCamera:
    """Stands in for QCamera."""

    def __init__(self):
        self.on = 0
        self.errorOccurred = mock.Mock()

    def start(self):
        self.on += 1

    def stop(self):
        self.on = 0

    def deleteLater(self):
        pass


class TestFormats(unittest.TestCase):
    def best(self, *sizes):
        chosen = window.best([SimpleNamespace(resolution=lambda w=w, h=h: QSize(w, h), maxFrameRate=lambda f=f: f) for w, h, f in sizes])
        return chosen.resolution().width(), chosen.maxFrameRate()

    def test_a_smooth_picture_wins_over_a_large_slow_one(self):
        self.assertEqual(self.best((640, 480, 30), (1280, 720, 30), (1920, 1080, 5), (2592, 1944, 2)), (1280, 30))

    def test_full_hd_is_enough(self):
        self.assertEqual(self.best((1280, 720, 30), (1920, 1080, 30), (3840, 2160, 30)), (1920, 30))

    def test_a_slow_camera_still_gets_one(self):
        self.assertEqual(self.best((320, 240, 10), (640, 480, 5)), (640, 5))
        self.assertIsNone(window.best([]))


class TestWindow(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(window.QMediaDevices, "videoInputs", staticmethod(lambda: [])),
                  mock.patch.object(ui, "tell", lambda *a: self.said.append(a[1:]))):
            p.start()
            self.addCleanup(p.stop)
        self.said = []
        self.w = window.Window()
        self.w.show()
        self.addCleanup(self.close)
        self.wait(lambda: self.w.devices)       # it looks for cameras once it is on the screen

    def close(self):
        self.w.camera = None
        self.w.close()
        self.w.deleteLater()
        app.processEvents()

    def shot(self, name):
        app.processEvents()
        if SHOTS:
            self.w.grab().save(str(SHOTS / f"camera-{name}.png"))

    def with_picture(self):
        self.w.camera, self.w.problem = FakeCamera(), ""
        self.w.frame(QVideoFrame(SCENE))
        app.processEvents()

    def key(self, key):
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            app.sendEvent(self.w, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))

    def test_without_a_camera_it_says_what_to_do(self):
        self.shot("none")
        self.assertEqual(self.w.title.text(), "No camera found")
        self.assertTrue(self.w.note.text())
        self.assertFalse(self.w.shutter.isEnabled())
        self.key(Qt.Key.Key_Space)
        self.assertFalse(self.said)

    def test_the_advice_fits_the_computer(self):
        with tempfile.TemporaryDirectory() as folder:
            maker, lock = pathlib.Path(folder, "maker"), pathlib.Path(folder, "state.json")
            with mock.patch.object(window, "MAKER", maker), mock.patch.object(window, "USB_LOCK", lock):
                self.assertIn("Plug in", window.nothing_found())
                lock.write_text('{\n  "mode": true\n}')
                self.assertIn("Security mode", window.nothing_found())
                maker.write_text("VMware, Inc.\n")
                self.assertIn("Removable Devices", window.nothing_found())
                maker.write_text("innotek GmbH\n")
                self.assertIn("VirtualBox", window.nothing_found())

    def test_the_preview_is_a_mirror_and_the_photo_is_not(self):
        self.with_picture()
        self.shot("picture")
        left = self.w.picture.grab().toImage()
        self.assertGreater(left.pixelColor(left.width() // 4, left.height() // 2).red(), 200)
        self.key(Qt.Key.Key_Space)
        [photo] = pathlib.Path(home.name).rglob("Camera/*.jpg")
        self.addCleanup(photo.unlink)
        image = QImage(str(photo))
        self.assertEqual((image.width(), image.height()), (640, 360))
        self.assertGreater(image.pixelColor(100, 100).blue(), 200)
        self.assertEqual(self.w.file, str(photo))
        self.assertTrue(self.w.last.isVisible())
        self.w.turn()
        right = self.w.picture.grab().toImage()
        self.assertGreater(right.pixelColor(right.width() // 4, right.height() // 2).blue(), 200)

    def test_two_photos_in_one_second_are_two_files(self):
        self.with_picture()
        self.w.photo()
        self.w.photo()
        photos = list(pathlib.Path(home.name).rglob("Camera/*.jpg"))
        self.assertEqual(len(photos), 2)
        for p in photos:
            p.unlink()

    def test_a_full_disk_is_said(self):
        self.with_picture()
        with mock.patch.object(window, "file_for", side_effect=OSError(28, "No space left on device")):
            self.w.photo()
        self.assertEqual(self.said, [("The photo was not saved", "The disk is full")])
        self.assertFalse(self.w.last.isVisible())

    def test_a_photo_that_was_cut_off_is_not_called_saved(self):
        """The last part of a file only reaches the disk when it is closed, and that can fail too."""
        self.with_picture()
        whole = pathlib.Path(home.name, "whole.jpg")
        SCENE.save(str(whole), "JPEG", 92)
        before = resource.getrlimit(resource.RLIMIT_FSIZE)
        resource.setrlimit(resource.RLIMIT_FSIZE, (whole.stat().st_size - 100, before[1]))
        try:
            self.w.photo()
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, before)
            whole.unlink()
        self.assertEqual([s[0] for s in self.said], ["The photo was not saved"])
        self.assertEqual(list(pathlib.Path(home.name).rglob("Camera/*.jpg")), [])

    def test_a_recording_that_cannot_begin_gives_the_window_back(self):
        """The recorder then never says that it stopped, because it never began."""
        self.with_picture()     # from no real camera, so the recorder has nothing to record
        self.w.kind.choose(1)
        self.w.press()
        self.wait(lambda: self.said)
        self.assertEqual(self.said[0][0], "The recording ended early")
        self.assertFalse(self.w.recording() or self.w.saving)
        self.assertEqual(self.w.time.text(), "")
        self.assertTrue(self.w.shutter.isEnabled())

    def test_a_folder_that_may_not_be_changed(self):
        folder = pathlib.Path(window.QStandardPaths.writableLocation(window.QStandardPaths.StandardLocation.MoviesLocation), "Camera")
        folder.mkdir(parents=True, exist_ok=True)
        folder.chmod(0o500)
        self.addCleanup(folder.chmod, 0o700)
        self.with_picture()
        self.w.record()
        self.assertEqual(self.said, [("The video can't be saved", "You may not open or change that place")])
        self.assertFalse(self.w.recording())

    def test_no_video_begins_on_a_full_disk(self):
        self.with_picture()
        with mock.patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=5 << 20)):
            self.w.record()
        self.assertEqual(self.said, [("The video can't be saved", "The disk is full")])
        self.assertFalse(self.w.recording())

    def test_a_video_ends_before_the_disk_is_full(self):
        """An MP4 gets its table of contents at the end. Without room for that, nothing of it plays."""
        _source = self.record(1)
        with mock.patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=5 << 20)):
            self.wait(lambda: self.said)
        self.assertIn("disk is almost full", self.said[0][1])
        [video] = pathlib.Path(home.name).rglob("Camera/*.mp4")
        self.addCleanup(video.unlink)
        self.assertGreater(video.stat().st_size, 1000)
        self.assertTrue(self.w.last.video)

    def test_the_computer_stays_awake_for_a_video(self):
        """Nobody touches the keyboard during a long one, and after 15 minutes KDE would put the computer to sleep."""
        asked = []
        with mock.patch("valcon_apps.awake.Awake.ask", lambda _self, method, *_a: asked.append(method) or 7):
            _source = self.record(1)
            self.assertEqual(asked, ["Inhibit"])
            self.w.stop_recording()
            self.wait(lambda: not self.w.recording())
        self.assertEqual(asked, ["Inhibit", "UnInhibit"])
        for p in pathlib.Path(home.name).rglob("Camera/*.mp4"):
            p.unlink()

    def test_a_camera_without_a_picture_is_said_and_can_come_back(self):
        self.with_picture()
        self.w.nothing_comes()
        self.shot("busy")
        self.assertEqual(self.w.title.text(), "The camera shows no picture")
        self.assertFalse(self.w.shutter.isEnabled())
        self.w.frame(QVideoFrame(SCENE))
        self.assertTrue(self.w.shutter.isEnabled())
        self.assertIs(self.w.stage.currentWidget(), self.w.picture)

    def test_the_camera_is_off_while_the_window_is_hidden(self):
        self.with_picture()
        self.w.camera.on = 1
        self.w.seen(False)
        self.assertEqual(self.w.camera.on, 0)
        self.w.seen(True)
        self.assertEqual(self.w.camera.on, 1)

    def record(self, seconds):
        """Record made-up pictures with the real recorder."""
        self.with_picture()
        self.w.kind.choose(1)
        source = QVideoFrameInput()
        self.w.session.setVideoFrameInput(source)
        self.key(Qt.Key.Key_Space)
        self.assertTrue(self.w.recording())
        self.shot("recording")
        n, until = 0, time.time() + 60
        while self.w.recorder.duration() < seconds * 1000 and time.time() < until:
            frame = QVideoFrame(SCENE)
            frame.setStartTime(n * 40_000)
            frame.setEndTime((n + 1) * 40_000)
            n += source.sendVideoFrame(frame)
            app.processEvents()
            time.sleep(.01)
        return source

    def wait(self, ready, seconds=30):
        until = time.time() + seconds
        while not ready() and time.time() < until:
            app.processEvents()
            time.sleep(.01)
        self.assertTrue(ready())

    def test_a_video_is_recorded_and_plays(self):
        _source = self.record(2)
        self.assertFalse(self.w.kind.isEnabled())
        self.key(Qt.Key.Key_Space)
        self.wait(lambda: not self.w.recording())
        self.assertFalse(self.said)
        [video] = pathlib.Path(home.name).rglob("Camera/*.mp4")
        self.addCleanup(video.unlink)
        self.assertEqual(video.suffix, ".mp4")
        player = QMediaPlayer()
        player.setSource(QUrl.fromLocalFile(str(video)))
        self.wait(lambda: player.duration() > 0)
        self.assertGreaterEqual(player.duration(), 1900)
        self.assertTrue(self.w.last.video)

    def test_a_video_that_ends_at_once_is_said(self):
        _source = self.record(0)
        self.w.stop_recording()
        self.wait(lambda: self.said)
        self.assertIn("too short", self.said[0][1])
        self.assertFalse(list(pathlib.Path(home.name).rglob("Camera/*.mp4")))

    def test_closing_while_recording_keeps_the_video(self):
        _source = self.record(1)
        self.w.close()
        self.wait(lambda: not self.w.recording() and not self.w.isVisible())
        [video] = pathlib.Path(home.name).rglob("Camera/*.mp4")
        self.assertGreater(video.stat().st_size, 1000)
        video.unlink()

    def test_everything_has_a_name_and_fits(self):
        self.with_picture()
        self.w.resize(self.w.minimumSize())
        self.w.photo()
        self.shot("small")
        for part in (self.w.shutter, self.w.mirror, self.w.last, self.w.kind):
            self.assertTrue(part.accessibleName(), part)
        self.assertTrue(self.w.which.accessibleDescription())      # its name is the camera that it shows
        for part in (self.w.shutter, self.w.mirror, self.w.last, self.w.kind):
            self.assertGreaterEqual(part.width(), part.minimumSizeHint().width())
        for p in pathlib.Path(home.name).rglob("Camera/*.jpg"):
            p.unlink()


if __name__ == "__main__":
    unittest.main()
