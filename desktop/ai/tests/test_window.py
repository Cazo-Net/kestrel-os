#!/usr/bin/env python3
"""Checks of the window, with a scripted model. Needs PySide6; needs no screen."""
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = pathlib.Path(__file__).resolve().parents[1] / "includes"
sys.path.insert(0, str(ROOT / "usr/lib/valcon-ai") if ROOT.is_dir() else "/usr/lib/valcon-ai")
for part in ("apps/includes/usr/lib/valcon-apps", "desktops/kde/includes/usr/lib/valcon"):  # what every window of Valcon is made of
    sys.path.append(str(pathlib.Path(__file__).resolve().parents[2] / part))

try:
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton
    from valcon_ai import config, library, look, window
    from valcon_ai.model import ModelError
except ImportError as e:
    raise unittest.SkipTest(f"PySide6 is not installed: {e}")

import json  # noqa: E402

PATH_OF = config.model_path  # the real one, for a test that looks at files


class Scripted:
    """Stands in for the model server."""
    answers, slow = [], 0
    note = place = ""

    def __init__(self, *args):
        self.stopped = False

    def wait(self, progress=lambda percent: None):
        progress(40)
        return self

    def means(self, question, asked):
        return 0

    def fits(self, question, title, text):
        return 0

    def chat(self, messages, tools=None, on_text=None, max_tokens=0, thinking=False):
        if max_tokens == 1:  # reading the instructions
            return "", []
        time.sleep(self.slow)
        if self.stopped or not self.answers:
            self.stopped = False
            return "", []
        name, args = self.answers.pop(0)
        if name:
            return "", [{"name": name, "arguments": json.dumps(args)}]
        on_text(args)
        return args, []

    def stop(self):
        self.stopped = True

    def halt(self):
        self.stopped = True

    def close(self):
        pass


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def start(self, *answers, slow=0):
        Scripted.answers, Scripted.slow = list(answers), slow
        settings = {"name": "Valcon AI", "model": "standard", "context": 12288, "threads": 0, "effort": "medium",
                    "rate_limit": 50, "tool_timeout": 60, "free_memory": 10, "graphics_card": False}
        for p in (mock.patch.object(window, "Model", Scripted), mock.patch.object(config, "model_path", lambda n: pathlib.Path("x")),
                  mock.patch.object(config, "template_path", lambda n: None),
                  mock.patch.object(config, "model_title", lambda n, key="title": "Qwen3 4B")):
            p.start()
            self.addCleanup(p.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = mock.patch.dict(os.environ, HOME=tmp.name)
        home.start()
        self.addCleanup(home.stop)
        root = pathlib.Path(tmp.name).resolve()
        for name, value in (("USER", root / "config.toml"), ("MODEL_DIRS", [root / "system", root / "mine"]),
                            ("MODELS", ROOT / "usr/share/valcon-ai/models.toml" if ROOT.is_dir() else config.MODELS)):
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)
        w = window.Window(settings)
        w.show()
        self.addCleanup(w.close)
        return w

    def until(self, what, seconds=8):
        end = time.time() + seconds
        while not what():
            self.app.processEvents()
            self.assertLess(time.time(), end, "the window did not get there in time")
            time.sleep(.005)

    def words(self, w):
        return "\n".join(x.text() for x in w.messages.findChildren(QLabel))

    def ask(self, w, text):
        self.until(lambda: "Local" in w.status.text())
        w.input.setText(text)
        w.send()

    def test_question_and_answer(self):
        w = self.start(("run_command", {"command": "echo hello"}), (None, "It said **hello** <img src=x>."))
        self.ask(w, "Say hello")
        self.until(lambda: any(b.objectName() == "yes" and b.isEnabled() for b in w.findChildren(QPushButton)))
        self.assertIn("echo hello", self.words(w))
        next(b for b in w.findChildren(QPushButton) if b.objectName() == "yes").click()
        self.until(lambda: not w.busy)
        self.assertIn("It said **hello** &lt;img", self.words(w))
        self.assertIn(">_", self.words(w))

    def test_another_theme(self):
        """The assistant changes the desktop's look itself, so its own window must follow at once."""
        before = QApplication.palette()
        self.addCleanup(QApplication.setPalette, before)
        w = self.start((None, "Done."))
        self.ask(w, "Make it white")
        self.until(lambda: not w.busy)
        for ground, text in (("#101010", "#ffffff"), ("#ffffff", "#000000")):
            QApplication.setPalette(QPalette(QColor(ground), QColor(ground)))  # Qt picks the text's color
            self.until(lambda: w.colour.name() == text)
            for part in w.messages.findChildren(QLabel):
                if part.text() and part.objectName() not in ("note", "label", "pill"):
                    self.assertEqual(part.palette().color(QPalette.ColorRole.WindowText).name(), text, part.text())
            self.assertEqual(w.frame.grab().toImage().pixelColor(3, 200).name(), ground)

    def test_yes_waits_for_a_moment(self):
        w = self.start(("run_command", {"command": "echo hello"}), (None, "Not run."))
        self.ask(w, "Say hello")
        self.until(lambda: any(b.objectName() == "yes" for b in w.findChildren(QPushButton)))
        yes, no = (next(b for b in w.findChildren(QPushButton) if b.objectName() == n) for n in ("yes", "no"))
        yes.click()
        self.assertFalse(yes.isEnabled())
        self.assertEqual(yes.text(), "Yes")
        no.click()
        self.until(lambda: not w.busy)
        self.assertEqual(no.text(), "Declined")

    def test_stop(self):
        w = self.start((None, "never shown"), slow=.3)
        self.ask(w, "Something long")
        self.assertTrue(w.busy)
        w.send_or_stop()
        self.until(lambda: not w.busy)
        self.assertNotIn("never shown", self.words(w))

    def test_model_that_cannot_start(self):
        with mock.patch.object(Scripted, "wait", side_effect=ModelError("Not enough memory.")):
            w = self.start()
            self.until(lambda: "Not running" in w.status.text())
        self.assertIn("Not enough memory.", self.words(w))
        self.assertFalse(w.input.isEnabled())
        Scripted.answers = [(None, "Back again.")]
        w.again.click()
        self.ask(w, "Hello")
        self.until(lambda: not w.busy)
        self.assertIn("Back again.", self.words(w))

    def test_full_size_window_keeps_a_column_in_the_middle(self):
        with mock.patch.object(Scripted, "wait", side_effect=ModelError("Not enough memory.")):
            w = self.start()
            self.until(lambda: "Not running" in w.status.text())
        w.resize(1920, 1000)
        for _ in range(3):
            self.app.processEvents()
        for part in (w.messages, w.ask_box):
            self.assertLessEqual(part.width(), window.WIDE + 36)
            middle = part.mapTo(w, part.rect().center()).x()
            self.assertAlmostEqual(middle, w.width() / 2, delta=12)
        self.assertLess(w.again.width(), 200)
        w.open_settings()
        self.app.processEvents()
        column = w.settings_page.widget()
        self.assertLessEqual(column.width(), window.WIDE)
        self.assertAlmostEqual(column.mapTo(w, column.rect().center()).x(), w.width() / 2, delta=12)

    def test_undo_button(self):
        from test_assistant import DESKTOP_HELP, FakeDesktop
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        command = pathlib.Path(folder.name, "valcon-desktop")
        command.write_text(DESKTOP_HELP)
        for name, value in (("DESKTOP", str(command)), ("TERMINAL", "/nothing/here")):
            p = mock.patch.object(look, name, value)
            p.start()
            self.addCleanup(p.stop)
        w = self.start(("change_look", {"setting": "theme", "value": "light"}), (None, "It is light now."))
        self.until(lambda: "Local" in w.status.text())
        desktop = FakeDesktop(None)
        w.worker.chat.look = look.Look(folder.name, desktop)
        self.ask(w, "Make it white")
        self.until(lambda: any(b.objectName() == "yes" and b.isEnabled() for b in w.findChildren(QPushButton)))
        next(b for b in w.findChildren(QPushButton) if b.objectName() == "yes").click()
        self.until(lambda: not w.busy)
        self.assertEqual(desktop.state["LookAndFeelPackage"], "com.cazonet.valcon.light")
        undo = next(b for b in w.findChildren(QPushButton) if b.text() == "Undo")
        self.assertTrue(undo.isEnabled())
        undo.click()
        self.until(lambda: not w.busy)
        self.assertEqual((desktop.state["LookAndFeelPackage"], undo.text()), ("com.cazonet.valcon.dark", "Undone"))

    def settings_button(self, w, model, text):
        return w.settings_page.buttons[model, text]

    def test_effort_is_chosen_beside_the_question_box(self):
        w = self.start((None, "Fine."))
        high = next(a for a in w.effort_button.menu().actions() if a.text().startswith("High"))
        high.trigger()
        self.assertEqual((w.settings["effort"], w.effort_button.text().split()[0]), ("high", "High"))
        self.assertEqual(config.load([config.USER])["effort"], "high")

    def test_a_model_is_downloaded_chosen_and_removed(self):
        def download(name, progress, cancelled):
            progress(50, 100)
            config.MODEL_DIRS[-1].mkdir(exist_ok=True)
            (config.MODEL_DIRS[-1] / config.models()[name]["file"]).write_bytes(b"GGUF")
        w = self.start((None, "One."))
        self.ask(w, "First")
        self.until(lambda: not w.busy)
        first = w.worker
        with mock.patch.object(window.SettingsPage, "failed") as failed, mock.patch.object(library, "download", download), \
                mock.patch.object(config, "model_path", PATH_OF):
            w.open_settings()
            self.settings_button(w, "light", "Download").click()
            self.until(lambda: w.settings_page.job is None)
            self.settings_button(w, "light", "Use").click()
            failed.assert_not_called()
        self.assertEqual(w.settings["model"], "light")
        self.assertIs(w.worker, first)          # not before the page is left
        w.close_settings()
        self.assertIsNot(w.worker, first)
        self.until(lambda: "Local" in w.status.text())
        self.assertIn("loading", self.words(w))
        self.assertIn("One.", self.words(w))    # what was on the screen stays

    def test_a_model_that_does_not_start_is_given_up(self):
        w = self.start()
        self.until(lambda: "Local" in w.status.text())
        w.open_settings()
        w.settings["model"] = "light"
        config.save("model", "light")
        with mock.patch.object(Scripted, "wait", side_effect=[ModelError("Not enough memory."), Scripted()]):
            w.close_settings()
            self.until(lambda: "Going back" in self.words(w))
            self.until(lambda: "Local" in w.status.text())
        self.assertEqual((w.settings["model"], config.load([config.USER])["model"]), ("standard", "standard"))
        self.assertTrue(w.input.isEnabled())

    def test_settings_from_the_start_page_and_back(self):
        w = self.start()
        self.assertIs(w.pages.currentWidget(), w.start_page)
        w.toggle_settings()
        self.assertFalse(w.ask_box.isVisible())
        w.settings_page.numbers["rate_limit"].setValue(5)
        self.assertEqual(config.load([config.USER])["rate_limit"], 5)
        first = w.worker
        w.toggle_settings()
        self.assertIs(w.pages.currentWidget(), w.start_page)
        self.assertIs(w.worker, first)          # nothing that needs the model to load again

    def test_leaving_the_settings_does_not_wait_for_the_old_model(self):
        w = self.start((None, "One."), slow=1.5)
        self.until(lambda: "Local" in w.status.text())
        first, w.worker.chat.space.stop = w.worker, lambda: None
        w.input.setText("First")
        w.send()
        self.until(lambda: w.busy)
        w.open_settings()
        w.settings["context"] = 4096
        begun = time.monotonic()
        w.close_settings()
        self.assertLess(time.monotonic() - begun, 0.5)
        self.assertTrue(first.isRunning())
        self.assertFalse(w.worker.isRunning())  # never two models in the memory
        self.until(lambda: "Local" in w.status.text())
        self.assertFalse(first.isRunning())

    def test_a_fault_in_one_question_does_not_end_the_work(self):
        w = self.start((None, "Two."))
        self.until(lambda: "Local" in w.status.text())
        with mock.patch("traceback.print_exc"):
            w.do(lambda: {}["missing"])
            self.until(lambda: not w.busy)
        self.assertIn("did not work", self.words(w))
        self.ask(w, "Second")
        self.until(lambda: "Two." in self.words(w))

    def test_try_again_stays_when_the_model_does_not_start(self):
        with mock.patch.object(Scripted, "wait", side_effect=ModelError("Not enough memory.")):
            w = self.start()
            self.until(lambda: "not running" in self.words(w))
        w.clear()
        w.do(lambda: None)
        self.assertFalse(w.busy)
        self.assertIn("not running", self.words(w))
        w.again.click()
        self.until(lambda: "Local" in w.status.text())
        self.assertTrue(w.clear_action.isEnabled())

    def test_the_graphics_card(self):
        w = self.start()
        self.until(lambda: "Local" in w.status.text())
        w.open_settings()
        self.assertFalse(w.settings_page.card.isChecked())
        self.assertIn("As much of the model as fits", w.settings_page.card_row.note.text())
        with mock.patch("valcon_ai.card.missing", lambda: "The part for graphics cards is not installed."):
            w.settings_page.card.click()
        self.assertIn("not installed", w.settings_page.card_row.note.text())
        self.assertIs(config.load([config.USER])["graphics_card"], True)
        first = w.worker
        with mock.patch.object(Scripted, "note", "The model runs on the processor."):
            w.close_settings()
            self.assertIsNot(w.worker, first)
            self.until(lambda: "runs on the processor" in self.words(w))

    def test_clear(self):
        w = self.start((None, "One."))
        self.ask(w, "First")
        self.until(lambda: not w.busy)
        w.clear()
        self.until(lambda: not w.busy and w.column.count() == 1)


if __name__ == "__main__":
    unittest.main()
