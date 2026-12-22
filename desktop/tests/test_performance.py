#!/usr/bin/env python3
"""Check how Performance mode edits the assistant's settings file. Needs no desktop."""
import importlib.machinery
import importlib.util
import pathlib
import sys
import tempfile
import tomllib
import unittest

sys.dont_write_bytecode = True
TOOL = pathlib.Path(__file__).resolve().parents[1] / "desktops/kde/includes/usr/bin/valcon-desktop"
loader = importlib.machinery.SourceFileLoader("valcon_desktop", str(TOOL))
desktop = importlib.util.module_from_spec(importlib.util.spec_from_loader("valcon_desktop", loader))
loader.exec_module(desktop)


class ModelChoice(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        desktop.AI_CONFIG = self.file = pathlib.Path(folder.name) / "valcon-ai/config.toml"

    def write(self, text):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(text)

    def model(self):
        return tomllib.loads(self.file.read_text()).get("model")

    def test_without_a_settings_file(self):
        mine = desktop.use_light_model()
        self.assertEqual(self.model(), "light")
        desktop.restore_model(mine)
        self.assertIsNone(self.model())

    def test_keeps_the_other_settings_and_the_users_model(self):
        self.write('# mine\nthinking = true\nmodel = "/models/a.gguf"  # big\nrate_limit = 10\n')
        mine = desktop.use_light_model()
        self.assertEqual(tomllib.loads(self.file.read_text()), {"model": "light", "thinking": True, "rate_limit": 10})
        desktop.restore_model(mine)
        self.assertEqual(tomllib.loads(self.file.read_text()),
                         {"model": "/models/a.gguf", "thinking": True, "rate_limit": 10})
        self.assertIn("# mine", self.file.read_text())

    def test_leaves_a_model_chosen_in_the_meantime(self):
        mine = desktop.use_light_model()
        self.write('model = "standard"\n')
        desktop.restore_model(mine)
        self.assertEqual(self.model(), "standard")


if __name__ == "__main__":
    unittest.main()
