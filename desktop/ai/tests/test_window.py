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

try:
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton
    from valcon_ai import config, look, window
    from valcon_ai.model import ModelError
except ImportError as e:
    raise unittest.SkipTest(f"PySide6 is not installed: {e}")

import json  # noqa: E402


class Scripted:
    """Stands in for the model server."""
    answers, slow = [], 0

    def __init__(self, *args):
        self.stopped = False

    def wait(self, progress=lambda percent: None):
        progress(40)
        return self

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

    def close(self):
        pass


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def start(self, *answers, slow=0):
        Scripted.answers, Scripted.slow = list(answers), slow
        settings = {"name": "Valcon AI", "model": "standard", "context": 12288, "threads": 0, "effort": "medium",
                    "rate_limit": 50, "tool_timeout": 60}
        for p in (mock.patch.object(window, "Model", Scripted), mock.patch.object(config, "model_path", lambda n: "x"),
                  mock.patch.object(config, "template_path", lambda n: None),
                  mock.patch.object(config, "model_title", lambda n, key="title": "Qwen3 4B")):
            p.start()
            self.addCleanup(p.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = mock.patch.dict(os.environ, HOME=tmp.name)
        home.start()
        self.addCleanup(home.stop)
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
        next(b for b in w.findChildren(QPushButton) if b.text() == "Try again").click()
        self.ask(w, "Hello")
        self.until(lambda: not w.busy)
        self.assertIn("Back again.", self.words(w))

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

    def test_clear(self):
        w = self.start((None, "One."))
        self.ask(w, "First")
        self.until(lambda: not w.busy)
        w.clear()
        self.until(lambda: not w.busy and w.column.count() == 1)


if __name__ == "__main__":
    unittest.main()
