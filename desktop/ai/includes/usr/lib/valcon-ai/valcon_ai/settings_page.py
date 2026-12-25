"""The window's page of settings: effort, the models, memory and scans."""
import os
import sys
import threading

from PySide6.QtCore import QObject, QTimer, Signal, Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QMessageBox, QProgressBar, QSpinBox, QVBoxLayout, QWidget

from . import card, config, library
from .model import resident
from .text import clean

sys.path.append("/usr/lib/valcon-apps")
from valcon_apps import ui  # noqa: E402
from valcon_apps.ui import surface  # noqa: E402


class Download(QObject):
    """Fetches one model in a thread of its own, so that the window stays alive. The thread ends with the
    program, and what has arrived stays for the next time."""
    progress = Signal(int)
    ended = Signal(str)  # why it did not finish, "" if it did or the user stopped it

    def __init__(self, name):
        super().__init__()
        self.name, self.percent, self.stopped = name, 0, threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        def step(done, size):
            if done * 100 // size != self.percent:
                self.percent = done * 100 // size
                self.progress.emit(self.percent)
        try:
            library.download(self.name, step, self.stopped.is_set)
        except library.Cancelled:
            self.ended.emit("")
        except (config.ConfigError, OSError) as e:
            self.ended.emit(clean(surface.reason(e)))
        else:
            self.ended.emit("")


class Combo(QComboBox):
    """A list that the mouse wheel does not change while the page scrolls past."""

    def wheelEvent(self, event):
        event.ignore()


class Number(QSpinBox):
    def wheelEvent(self, event):
        event.ignore()


class SettingsPage(ui.Scroll):
    effort_changed = Signal()

    def __init__(self, settings, model):
        """settings is the window's own dictionary. model() is the loaded model, or None."""
        self.settings, self.model, self.job, self.bar = settings, model, None, None

        self.effort = surface.Segments([(level, level.capitalize()) for level in config.EFFORTS])
        self.effort.chosen.connect(lambda level: self.save("effort", level))
        self.effort_note = ui.label(kind="note")

        self.models = QVBoxLayout()
        self.add_button = ui.button("Add a model file…", self.add_file)

        self.combos = {}
        cores = [(0, "Automatic")] + [(n, str(n)) for n in range(1, (os.cpu_count() or 1) + 1)]
        choices = {"free_memory": [(5, "5 minutes"), (10, "10 minutes"), (30, "30 minutes"), (0, "Never")],
                   "context": [(4096, "Short"), (12288, "Normal"), (32768, "Long")],
                   "threads": cores}
        notes = {"free_memory": "Without a question for this long, the model leaves the memory. The next answer waits until it is back.",
                 "context": "How much of a conversation it keeps in mind. Long needs more memory.",
                 "threads": "How many processor cores the model uses."}
        rows = []
        for key, options in choices.items():
            combo = self.combos[key] = Combo()
            for value, words in options:
                combo.addItem(words, value)
            combo.activated.connect(lambda _, k=key: self.save(k, self.combos[k].currentData()))
            rows.append(surface.Row(config.ABOUT[key][0], notes[key], combo))

        self.card = surface.Switch()
        self.card.chosen.connect(self.use_card)
        self.card_row = surface.Row(config.ABOUT["graphics_card"][0], "", self.card)
        rows.append(self.card_row)

        self.numbers = {}
        scans = []
        for key, note, unit in (("rate_limit", "The most requests a second that a scan may send.", " a second"),
                                ("tool_timeout", "A command or scan is stopped after this long.", " minutes")):
            box = self.numbers[key] = Number()
            box.setRange(*config.LIMITS[key])
            box.setSuffix(unit)
            box.setKeyboardTracking(False)
            box.valueChanged.connect(lambda value, k=key: self.save(k, value))
            scans.append(surface.Row(config.ABOUT[key][0], note, box))

        self.usage = ui.label(kind="note")
        column = ui.page(
            ui.label("How hard it works", "heading"), ui.box(self.effort, 1, across=True), self.effort_note,
            ui.label("Models", "heading"), self.models, ui.box(self.add_button, 1, across=True),
            ui.label("A download needs the internet. The model itself runs without it.", "note"),
            ui.label("Memory and speed", "heading"), surface.Rows(*rows),
            ui.label("Scans", "heading"), surface.Rows(*scans),
            self.usage, 1, margins=(20, 12, 20, 20), gap=10)
        column.setMaximumWidth(760)
        super().__init__(column)
        self.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.show_usage)

    def showEvent(self, event):
        self.timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def refresh(self):
        """Show what the settings and the models folder hold now."""
        self.effort.show_value(self.settings["effort"])
        self.effort_note.setText(config.EFFORTS[self.settings["effort"]].capitalize() + ".")
        for key, combo in self.combos.items():
            value = self.settings[key]
            if combo.findData(value) < 0:  # a value of the user's own, set in the file or the terminal
                combo.addItem(str(value), value)
            combo.setCurrentIndex(combo.findData(value))
        self.show_card()
        for key, box in self.numbers.items():
            box.blockSignals(True)
            box.setValue(self.settings[key])
            box.blockSignals(False)
        self.show_models()
        self.show_usage()

    def show_card(self):
        self.card.show_value(self.settings["graphics_card"])
        why = self.settings["graphics_card"] and card.missing()
        self.card_row.set_note(why or "Not tried on a real card yet. As much of the model as fits goes in the card's memory. If it does not start "
                               "that way, it runs on the processor.")

    def show_models(self):
        ui.clear(self.models)
        self.bar, self.buttons = None, {}
        rows = []
        for e in library.entries(self.settings["model"]):
            facts = [e.about, f"{e.size / 1e9:.1f} GB." + (f" For {e.memory} GB of memory or more." if e.memory else "")]
            if e.partial and not self.job:
                facts.append(f"{e.partial / 1e9:.1f} GB of it is here already.")
            control = QWidget()
            parts = []
            if self.job and self.job.name == e.name:
                self.bar = QProgressBar()
                self.bar.setValue(self.job.percent)
                self.bar.setFixedWidth(120)
                parts += [self.bar, self.button(e, "Cancel", self.job.stopped.set)]
            else:
                if e.name == self.settings["model"]:
                    if e.path:
                        parts.append(surface.Tag("In use"))
                elif e.path:
                    parts.append(self.button(e, "Use", lambda name=e.name: self.use(name)))
                if not e.path:
                    get = self.button(e, "Go on" if e.partial else "Download", lambda name=e.name: self.download(name))
                    get.setEnabled(not self.job)
                    parts.append(get)
                if e.removable and e.name != self.settings["model"]:
                    parts.append(self.button(e, "Remove", lambda entry=e: self.remove(entry)))
            control.setLayout(ui.box(*parts, across=True))
            control.setAccessibleName(e.title)
            rows.append(surface.Row(clean(e.title), clean(" ".join(filter(None, facts))), control))
        self.models.addWidget(surface.Rows(*rows))

    def button(self, entry, words, action):
        b = self.buttons[entry.name, words] = surface.Button(words, action, name=f"{words} {entry.title}")
        return b

    def show_usage(self):
        model = self.model()
        process = getattr(model, "proc", None)
        said = []
        if process and process.poll() is None:
            said.append(f"The model holds {resident(process.pid) / 1e9:.1f} GB of memory now.")
            if model.place:
                said.append(f"It runs on {clean(model.place)}.")
            if model.speed:
                said.append(f"The last answer was written at {model.speed:.1f} tokens a second.")
        said.append(f"These settings are kept in {config.USER}.")
        self.usage.setText(" ".join(said))

    # Changes

    def failed(self, title, why):
        ui.tell(self, title, clean(surface.reason(why)))

    def save(self, key, value):
        try:
            config.save(key, value)
        except (config.ConfigError, OSError) as e:
            self.failed("That could not be saved", e)
        else:
            self.settings[key] = value
        if key == "effort":
            self.effort.show_value(self.settings[key])
            self.effort_note.setText(config.EFFORTS[self.settings[key]].capitalize() + ".")
            self.effort_changed.emit()

    def use_card(self, on):
        self.save("graphics_card", on)
        self.show_card()

    def use(self, name):
        try:
            library.use(name, self.settings)
        except (config.ConfigError, OSError) as e:
            self.failed("This model cannot be used", e)
        self.show_models()

    def add_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add a model file", "", "Model files (*.gguf)")
        if path:
            try:
                library.add(path, self.settings)
            except (config.ConfigError, OSError) as e:
                self.failed("This file cannot be added", e)
            self.show_models()

    def remove(self, entry):
        kept = " The file itself stays where it is." if entry.path and entry.path.is_symlink() else ""
        if QMessageBox.question(self, "Remove this model?", f"{clean(entry.title)} is taken off the list.{kept}",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Yes:
            return
        try:
            library.remove(entry.name, self.settings)
        except (config.ConfigError, OSError) as e:
            self.failed("This model could not be removed", e)
        self.show_models()

    def download(self, name):
        if self.job:
            return
        self.job = Download(name)
        self.job.progress.connect(lambda percent: self.bar and self.bar.setValue(percent))
        self.job.ended.connect(self.downloaded)
        self.show_models()
        self.job.thread.start()

    def downloaded(self, why):
        self.job.thread.join()
        self.job = None
        self.show_models()
        if why:
            self.failed("The download did not finish", why)

    def stop(self):
        """The window closes: end a download. What has arrived stays for the next time."""
        if self.job:
            self.job.stopped.set()
            self.job.thread.join(5)
