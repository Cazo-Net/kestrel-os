"""The assistant's window."""
import functools
import queue
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                             QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea, QStackedWidget, QToolButton,
                             QVBoxLayout, QWidget)

from . import config
from .chat import Chat
from .engagement import HOME, Engagement, create
from .model import Model, ModelError
from .scope import ScopeError
from .settings_page import SettingsPage, surface, ui
from .text import clean

LOGO = "/usr/share/icons/hicolor/scalable/apps/valcon.svg"  # for a desktop without an icon theme


def mix(a, b, part):
    """part of colour a over colour b."""
    return QColor(*(round(x * part + y * (1 - part)) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3]))).name()


def style(palette):
    back, text = palette.color(QPalette.ColorRole.Window), palette.color(QPalette.ColorRole.WindowText)
    accent = palette.color(QPalette.ColorRole.Highlight)
    on_accent = palette.color(QPalette.ColorRole.HighlightedText)
    return f"""
    #window {{ background: {back.name()}; }}
    #user, #answer, #proposal {{ background: {mix(text, back, .07)}; border: 1px solid {mix(text, back, .12)};
                                border-radius: {surface.CARD}px; }}
    #user {{ background: {mix(text, back, .15)}; }}
    #proposal {{ border-color: {accent.name()}; }}
    #badge {{ background: {mix(text, back, .07)}; border: 1px solid {mix(text, back, .14)}; border-radius: {surface.SMALL}px; }}
    #pill, #command, QToolButton, QPushButton#yes, QPushButton#no {{ border-radius: {surface.SMALL}px; }}
    #pill {{ background: {mix(text, back, .13)}; padding: 3px 10px; color: {mix(text, back, .8)}; font-size: 9pt; }}
    #command {{ font-family: monospace; background: {mix(text, back, .12)}; padding: 8px; }}
    #note, #label {{ color: {mix(text, back, .65)}; font-size: 9pt; }}
    #ask {{ background: {mix(text, back, .05)}; border: 1px solid {accent.name()}; border-radius: {surface.CARD}px; }}
    #ask QLineEdit {{ background: transparent; border: none; padding: 10px 6px 10px 12px; font-size: 10.5pt;
                      placeholder-text-color: {mix(text, back, .6)}; }}
    QToolButton {{ background: transparent; border: none; padding: 5px; }}
    QToolButton:hover, QToolButton:focus {{ background: {mix(text, back, .14)}; }}
    QToolButton::menu-indicator {{ image: none; }}
    QPushButton#yes {{ background: {accent.name()}; color: {on_accent.name()}; }}
    QPushButton#yes, QPushButton#no {{ border: 1px solid {accent.name()}; padding: 6px 16px; }}
    QPushButton:disabled {{ color: {mix(text, back, .4)}; background: transparent; border-color: {mix(text, back, .2)}; }}
    """


def draw(kind, colour, size=18):
    """Small line icons that follow the text or accent colour."""
    ratio = QApplication.primaryScreen().devicePixelRatio() if QApplication.primaryScreen() else 1
    pix = QPixmap(QSize(round(size * ratio), round(size * ratio)))
    pix.setDevicePixelRatio(ratio)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 18, size / 18)
    p.setPen(QPen(colour, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    if kind == "stop":
        p.setBrush(colour)
        p.drawRect(QRectF(5, 5, 8, 8))
    elif kind == "send":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(colour)
        p.drawPolygon(QPolygonF([QPointF(*q) for q in ((1.5, 2), (17, 9), (1.5, 16), (4, 10.2), (11, 9), (4, 7.8))]))
    elif kind == "person":
        p.drawEllipse(QRectF(1.5, 1.5, 15, 15))
        p.drawEllipse(QRectF(6.5, 4.5, 5, 5))
        p.drawArc(QRectF(4.2, 10.8, 9.6, 8), 20 * 16, 140 * 16)
    p.end()
    return QIcon(pix)


def label(text="", name="", selectable=True):
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(True)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if selectable:
        w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    return w


class Worker(QThread):
    """Runs the model and the conversation, so that the window never freezes."""
    ready, idle, warming = Signal(), Signal(), Signal()
    failed, streamed, said, ran_, opened = Signal(str), Signal(str), Signal(str), Signal(str), Signal(object)
    proposed = Signal(object)
    undoable = Signal(str)
    loading = Signal(int)

    def __init__(self, settings, engagement):
        super().__init__()
        self.settings, self.engagement = settings, engagement
        self.jobs, self.replies = queue.Queue(), queue.Queue()
        self.chat = self.model = None
        self.begun, self.over = False, False  # started; told to end

    # What Chat needs from a front end.
    def stream(self, text):
        self.streamed.emit(clean(text))

    def say(self, text):
        self.said.emit(clean(text))

    def ran(self, what):
        self.ran_.emit(clean(what))

    def can_undo(self, title):
        self.undoable.emit(clean(title))

    def confirm(self, proposal):
        while not self.replies.empty():
            self.replies.get()
        self.proposed.emit(proposal)
        return self.replies.get() is True

    def run(self):
        name = self.settings["model"]
        try:
            self.model = Model(config.model_path(name), self.settings, config.template_path(name))
        except (config.ConfigError, ModelError, OSError) as e:
            self.failed.emit(clean(surface.reason(e)))
            return
        try:
            if self.over:  # told to end before there was a model to stop
                return
            self.model.wait(self.loading.emit)
            self.warming.emit()   # loaded; reading the instructions takes a while on a slow computer
            self.open(self.engagement)
            if self.model.note:
                self.say(self.model.note)
            self.ready.emit()
            while (job := self.jobs.get()) is not None:
                try:
                    job()
                except (ScopeError, OSError, ValueError) as e:
                    self.said.emit(clean(surface.reason(e)))
                except KeyboardInterrupt:
                    self.said.emit("Stopped.")
                except ModelError:
                    raise
                except Exception as e:  # a fault of one question must not leave the window waiting for ever
                    traceback.print_exc()
                    self.said.emit(clean(f"That did not work: {e}"))
                self.idle.emit()
        except KeyboardInterrupt:
            self.failed.emit("It was stopped while it started.")
        except Exception as e:
            if not isinstance(e, ModelError):
                traceback.print_exc()
            self.failed.emit(clean(surface.reason(e)))
        finally:
            self.model.close()

    def open(self, engagement):
        self.chat = Chat(self.model, self.settings, self, engagement)
        self.opened.emit(engagement)
        self.warm()

    def warm(self):
        if self.jobs.empty():
            try:
                self.chat.warm()
            except KeyboardInterrupt:
                pass

    def stop(self):
        self.replies.put(False)
        if self.chat:
            self.chat.stop()

    def end(self):
        """Tell the thread to end, without waiting for it. The model keeps nothing, so it can stop at once."""
        self.over = True
        self.jobs.put(None)
        self.stop()
        if self.model:
            self.model.halt()

    def finish(self):
        self.end()
        if not self.wait(8000) and self.model:
            self.model.kill()
            self.wait(2000)


WIDE = 760  # the conversation and the question box stay a column of this width, in the middle


class Window(QWidget):
    def __init__(self, settings, engagement=None):
        super().__init__()
        self.loaded, self.worked = {}, {}  # the settings the model was started with, and the last that worked
        self.again = None                  # the "Try again" button, after a failed start
        self.settings, self.answer, self.pills, self.text, self.busy = settings, None, None, "", False
        self.undo_button = None
        self.leaving, self.down = [], False  # workers that are still ending; whether the model could not run
        self.setWindowTitle(settings["name"])
        self.setWindowIcon(QIcon.fromTheme("valcon-ai", QIcon(LOGO)))
        self.setMinimumSize(380, 320)
        self.resize(760, 700)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.frame = QFrame(objectName="window")
        outer.addWidget(self.frame)
        body = QVBoxLayout(self.frame)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addLayout(self.make_head())

        self.messages = QWidget(objectName="messages")
        self.column = QVBoxLayout(self.messages)
        self.column.setContentsMargins(18, 18, 18, 8)
        self.column.setSpacing(14)
        self.column.addStretch()
        self.messages.setMaximumWidth(WIDE + 36)  # and the margins
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.messages)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        for part in (self.scroll.viewport(), self.messages):
            part.setAutoFillBackground(False)       # not by a style sheet: that turns the scroll bar's ground black
        self.follow = True
        bar = self.scroll.verticalScrollBar()
        bar.valueChanged.connect(lambda v: setattr(self, "follow", v >= bar.maximum() - 30))
        bar.rangeChanged.connect(lambda _, top: self.follow and bar.setValue(top))
        self.start_page = self.make_start()
        self.pages = QStackedWidget()
        for page in (self.start_page, self.scroll):
            self.pages.addWidget(page)
        body.addWidget(self.pages, 1)

        ask = self.ask_box = QFrame(objectName="ask")
        row = QHBoxLayout(ask)
        row.setContentsMargins(2, 2, 6, 2)
        self.input = QLineEdit(placeholderText=f"Ask {settings['name'].split()[0]}...")
        self.input.setAccessibleName("Your question")
        self.input.returnPressed.connect(self.send)
        self.send_button = QToolButton()
        self.send_button.setIconSize(QSize(24, 24))
        self.send_button.clicked.connect(self.send_or_stop)
        self.effort_button = QToolButton(toolTip="Effort: how hard it works on an answer")
        self.effort_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        for level, about in config.EFFORTS.items():
            menu.addAction(f"{level.capitalize()}: {about}", lambda level=level: self.settings_page.save("effort", level))
        self.effort_button.setMenu(menu)
        row.addWidget(self.input)
        row.addWidget(self.effort_button)
        row.addWidget(self.send_button)
        holder = QHBoxLayout()
        holder.setContentsMargins(18, 8, 18, 18)
        ask.setMaximumWidth(WIDE)
        holder.addStretch(1)
        holder.addWidget(ask, 1000)  # as wide as it may be, before the space beside it gets any
        holder.addStretch(1)
        body.addLayout(holder)
        self.restyle()
        self.show_effort()

        self.start_worker(engagement)
        self.input.setFocus()

    def start_worker(self, engagement):
        self.loaded = dict(self.settings)
        self.model_tile.say(config.model_title(self.settings["model"], "short"))
        w = self.worker = Worker(self.settings, engagement)
        w.ready.connect(self.on_ready)
        w.loading.connect(lambda percent: self.set_status(f"Starting {percent}%", "#9aa3ad"))
        w.warming.connect(lambda: self.set_status("Getting ready", "#9aa3ad"))
        w.failed.connect(self.on_failed)
        w.streamed.connect(self.on_text)
        w.said.connect(self.on_note)
        w.ran_.connect(self.on_ran)
        w.proposed.connect(self.on_proposal)
        w.undoable.connect(self.on_undoable)
        w.opened.connect(self.on_opened)
        w.idle.connect(self.on_idle)
        self.set_status("Starting", "#9aa3ad")
        self.down = False
        self.clear_action.setEnabled(True)
        self.start_next()

    def start_next(self):
        """Start the new worker once the old one is gone: two models at once may not fit into the memory."""
        self.leaving = [w for w in self.leaving if w.isRunning()]
        if not self.leaving and not self.worker.begun:
            self.worker.begun = True
            self.worker.start()

    # The line above the conversation: the client and the state of the model

    def make_head(self):
        row = QHBoxLayout()
        row.setContentsMargins(18, 6, 12, 0)
        self.client = QLabel(objectName="note")
        row.addWidget(self.client)
        row.addStretch()
        self.status = QToolButton()
        self.status.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.status.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.status.setMenu(self.make_menu())
        row.addWidget(self.status)
        self.settings_button = surface.IconButton("settings", "Settings and models", self.toggle_settings)
        row.addWidget(self.settings_button)
        return row

    def make_start(self):
        """What the window shows before the first question."""
        tiles = surface.Flow(170, most=2)
        for icon, title, words in (("activity", "Ask about this computer", "What uses my memory?"),
                                   ("palette", "Change its look", "Make it white")):
            tile = surface.Tile(icon, title, lambda words=words: self.suggest(words))
            tile.say(words)
            tiles.add(tile)
        client = surface.Tile("briefcase", "Work for a client", self.new_client)
        client.say("New client folder")
        self.model_tile = surface.Tile("cpu", "Model", self.open_settings)
        tiles.add(client)
        tiles.add(self.model_tile)
        return ui.Opening("mind", "Ask me anything", "I run on this computer only. Nothing you ask leaves it.", tiles,
                          wide=WIDE, least=150, most=230)

    def suggest(self, words):
        self.input.setText(words)
        self.send()

    def show_effort(self):
        level = self.settings["effort"].capitalize()
        self.effort_button.setText(f"{level}  ⌄")
        self.effort_button.setAccessibleName(f"Effort: {level}")

    # Settings, and loading the model again after a change to it

    @functools.cached_property
    def settings_page(self):
        """Built when it is first needed."""
        page = SettingsPage(self.settings, lambda: self.worker.model)
        page.effort_changed.connect(self.show_effort)
        self.pages.addWidget(page)
        return page

    def in_settings(self):
        return self.pages.currentWidget() not in (self.start_page, self.scroll)

    def toggle_settings(self):
        if self.in_settings():
            self.close_settings()
        else:
            self.open_settings()

    def open_settings(self):
        self.settings_page.refresh()
        self.pages.setCurrentWidget(self.settings_page)
        self.ask_box.setVisible(False)
        self.show_settings_button()
        self.settings_page.effort.setFocus()

    def close_settings(self):
        self.pages.setCurrentWidget(self.scroll if self.column.count() > 1 else self.start_page)
        self.ask_box.setVisible(True)
        self.show_settings_button()
        self.input.setFocus()
        if any(self.settings[key] != self.loaded[key] for key in config.RESTART):
            self.restart()

    def show_settings_button(self):
        back = self.in_settings()
        self.settings_button.icon_name = "arrow-left" if back else "settings"
        self.settings_button.setToolTip("Back" if back else "Settings and models")
        self.settings_button.setAccessibleName("Back" if back else "Settings and models")
        self.settings_button.update()

    def restart(self):
        """Load the model again. The conversation starts over; what is on the screen stays."""
        old = self.worker
        if self.again:
            self.again.setEnabled(False)
            self.again = None
        for signal in (old.ready, old.idle, old.warming, old.failed, old.streamed, old.said, old.ran_, old.opened,
                       old.proposed, old.undoable, old.loading):
            signal.disconnect()
        for button in getattr(self, "open_buttons", []):
            button.setEnabled(False)
        engagement = old.chat.engagement if old.chat else old.engagement
        old.finished.connect(self.start_next)
        self.leaving.append(old)
        old.end()
        self.busy, self.answer, self.undo_button = False, None, None
        self.input.setEnabled(True)
        self.show_send()
        if self.column.count() > 1:
            self.on_note(f"{config.model_title(self.settings['model'])} is loading. The conversation starts again.")
        self.start_worker(engagement)

    def make_menu(self):
        m = QMenu(self)
        about = m.addAction("")
        about.setEnabled(False)
        m.aboutToShow.connect(lambda: about.setText(f"{config.model_title(self.settings['model'])}, on this computer only"))
        m.addSeparator()
        m.addAction("New client folder...", self.new_client)
        m.addAction("Open client folder...", self.open_client)
        self.report_action = m.addAction("Draft report", self.report)
        self.report_action.setEnabled(False)
        m.addSeparator()
        m.addAction("Settings and models...", self.open_settings)
        self.clear_action = m.addAction("Clear conversation", self.clear)
        return m

    def set_status(self, text, colour):
        pix = QPixmap(20, 20)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(colour))
        p.drawEllipse(5, 5, 10, 10)
        p.end()
        self.status.setIcon(QIcon(pix))
        self.status.setText(f"{text}  ⌄")
        self.status.setAccessibleName(f"{text}, menu")

    def changeEvent(self, event):
        if event.type() == QEvent.Type.PaletteChange:  # another theme
            QTimer.singleShot(0, self, self.restyle)  # only then do all parts have the new colors
        super().changeEvent(event)

    def restyle(self):
        palette = QApplication.palette()
        self.colour = palette.color(QPalette.ColorRole.WindowText)
        self.accent = palette.color(QPalette.ColorRole.Highlight)
        self.frame.setStyleSheet("")  # with a style sheet, Qt keeps the colors that its parts had before
        self.frame.setStyleSheet(style(palette))
        for icon in self.messages.findChildren(QLabel, "person"):
            self.draw_person(icon)
        self.show_send()

    def draw_person(self, icon):
        icon.setPixmap(draw("person", self.colour, 26).pixmap(26, 26))

    def show_send(self):
        self.send_button.setIcon(draw("stop" if self.busy else "send", self.accent, 24))
        self.send_button.setAccessibleName("Stop" if self.busy else "Send")
        self.send_button.setToolTip("Stop" if self.busy else "Send")

    # Messages

    def add(self, widget, right=False, badge=False):
        if self.pages.currentWidget() is self.start_page:
            self.pages.setCurrentWidget(self.scroll)
        row = QHBoxLayout()
        row.setSpacing(12)
        if right:
            row.addStretch(1)
            row.addWidget(widget, 0)
        else:
            if badge:
                b = QLabel(objectName="badge", alignment=Qt.AlignmentFlag.AlignCenter)
                b.setFixedSize(38, 38)
                b.setPixmap(QIcon.fromTheme("valcon-ai", QIcon(LOGO)).pixmap(24, 24))
                row.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)
            else:
                row.addSpacing(50)
            row.addWidget(widget, 1)
        self.column.insertLayout(self.column.count() - 1, row)  # above the stretch
        return widget

    def bubble(self, name, badge=False):
        box = QFrame(objectName=name)
        inner = QVBoxLayout(box)
        inner.setContentsMargins(16, 11, 16, 11)
        inner.setSpacing(9)
        self.add(box, badge=badge)
        return inner

    def add_user(self, text):
        box = QFrame(objectName="user")
        row = QHBoxLayout(box)
        row.setContentsMargins(12, 9, 16, 9)
        row.setSpacing(12)
        icon = QLabel(objectName="person")
        self.draw_person(icon)
        row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        words = label(text)
        width = max(words.fontMetrics().horizontalAdvance(s) for s in text.splitlines()) + 8
        words.setMinimumWidth(min(width, 300))
        row.addWidget(words)
        self.add(box, right=True)

    def begin(self):
        """Make the bubble for the next answer, if there is none yet."""
        if self.answer is None:
            inner = self.bubble("answer", badge=True)
            self.answer, self.text = label("Thinking..."), ""
            inner.addWidget(self.answer)
            self.pills = inner

    def on_text(self, text):
        self.begin()
        self.text += text
        if self.text.strip():
            # Markdown, but with no HTML and no images.
            shown = self.text.strip().replace("&", "&amp;").replace("<", "&lt;").replace("![", "!\\[")
            self.answer.setTextFormat(Qt.TextFormat.MarkdownText)
            self.answer.setText(shown)

    def on_ran(self, what):
        self.begin()
        first = what.splitlines()[0]
        pill = label(f">_   {first[:56]}{' ...' if len(first) > 56 or first != what else ''}", "pill")
        pill.setWordWrap(False)
        pill.setToolTip(what[:600])
        self.pills.addWidget(pill, 0, Qt.AlignmentFlag.AlignLeft)

    def on_note(self, text):
        self.add(label(text, "note"))

    def on_undoable(self, title):
        self.begin()
        if self.undo_button:
            self.undo_button.setEnabled(False)  # only the latest change can be taken back
        button = self.undo_button = QPushButton("Undo", objectName="no")
        button.setToolTip(f"Undo {title}")
        button.setAutoDefault(False)
        button.setEnabled(not self.busy)

        def undo():
            if not self.busy:
                button.setEnabled(False)
                button.setText("Undone")
                self.undo_button = None
                self.answer = None
                self.do(lambda: self.worker.chat.undo(ask=False))
        button.clicked.connect(undo)
        self.pills.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)

    def on_proposal(self, p):
        if self.answer is not None and not self.text.strip():
            self.answer.setText("This needs your decision:")
        inner = self.bubble("proposal")
        title = label(p.title)
        title.setStyleSheet("font-weight: 600;")
        inner.addWidget(title)
        if p.command:
            inner.addWidget(label(p.command, "command"))
        for name, text in p.rows:
            inner.addWidget(label(name, "label"))
            inner.addWidget(label(text))
        inner.addWidget(label(p.question))
        row, buttons = QHBoxLayout(), []

        def reply(value):
            for b in buttons:
                b.setEnabled(False)
            buttons[0 if value else 1].setText("Approved" if value else "Declined")
            self.worker.replies.put(value)
        for name, text, value in (("yes", "Yes", True), ("no", "No", False)):
            b = QPushButton(text, objectName=name)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _, v=value: reply(v))
            buttons.append(b)
            row.addWidget(b)
        # A click or key press meant for something else must not approve it.
        buttons[0].setEnabled(False)
        QTimer.singleShot(700, lambda: buttons[1].isEnabled() and buttons[0].setEnabled(True))
        self.open_buttons = buttons
        row.addStretch()
        inner.addLayout(row)
        self.follow = True

    # Actions

    def do(self, job):
        """Give the worker one job at a time."""
        if not self.busy and not self.down:
            self.busy = True
            self.show_send()
            self.worker.jobs.put(job)

    def send(self):
        text = self.input.text().strip()
        if text and not self.busy and self.worker.isRunning():
            self.input.clear()
            self.follow = True
            self.add_user(text)
            self.answer = None
            self.begin()
            self.do(lambda: self.worker.chat.ask(text))

    def send_or_stop(self):
        if self.busy:
            for b in getattr(self, "open_buttons", []):
                b.setEnabled(False)
            self.worker.stop()
        else:
            self.send()

    def on_ready(self):
        self.worked = dict(self.loaded)
        self.set_status(f"Local • {config.model_title(self.settings['model'], 'short')}", "#35c759")

    def on_failed(self, text):
        self.set_status("Not running", "#e5484d")
        if self.worked and any(self.loaded[key] != self.worked[key] for key in config.RESTART):
            self.on_note(text)
            self.on_note("Going back to what worked before.")
            for key in config.RESTART:
                if self.settings[key] != self.worked[key]:
                    self.settings_page.save(key, self.worked[key])
            self.restart()
            return
        self.down = True
        self.clear_action.setEnabled(False)  # it would take "Try again" away
        self.report_action.setEnabled(False)
        self.input.setEnabled(False)
        card = self.bubble("answer")
        title = label("The assistant is not running")
        title.setStyleSheet("font-weight: 600;")
        card.addWidget(title)
        card.addWidget(label(text))
        self.again = surface.Button("Try again", self.restart, main=True)
        card.addLayout(ui.box(self.again, surface.Button("Settings and models", self.open_settings), 1, across=True))

    def on_idle(self):
        self.busy = False
        if self.undo_button:
            self.undo_button.setEnabled(True)
        if self.answer is not None and not self.text.strip():
            self.answer.setText("(no answer)")
        self.answer = None
        self.show_send()
        self.input.setFocus()

    def on_opened(self, e):
        self.client.setText(e.scope.client[:24] if e else "")
        self.report_action.setEnabled(e is not None and not self.down)
        if e:
            s = e.scope
            try:
                s.check_open()
                state = ""
            except ScopeError as err:
                state = f"\nNothing can run now: {err}"
            self.on_note(f"Client: {s.client}. Approved: {', '.join(s.targets)}."
                         + (f" Excluded: {', '.join(s.exclude)}." if s.exclude else "") + state)

    def open_engagement(self, e):
        if self.down:  # the next start takes it
            self.worker.chat, self.worker.engagement = None, e
            self.on_opened(e)
            return
        self.do(lambda: self.worker.open(e))

    def new_client(self):
        d = QDialog(self, windowTitle="New client folder")
        form = QFormLayout(d)
        form.addRow(QLabel("Enter only what the client has approved in writing."))
        fields = [QLineEdit() for _ in range(7)]
        for f, name in zip(fields, ("Folder name", "Client name", "Written permission", "Approved targets",
                                    "Excluded targets", "First day (2027-01-31)", "Last day (2027-01-31)")):
            form.addRow(name, f)
        fields[3].setPlaceholderText("example.com *.example.com 203.0.113.0/24")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        buttons.rejected.connect(d.reject)

        def accept():
            try:
                self.open_engagement(create(*(f.text() for f in fields)))
                d.accept()
            except (ScopeError, OSError) as e:
                QMessageBox.warning(d, "Check the details", clean(surface.reason(e)))
        buttons.accepted.connect(accept)
        d.exec()

    def open_client(self):
        folder = QFileDialog.getExistingDirectory(self, "Open client folder", str(HOME if HOME.is_dir() else Path.home()))
        if folder:
            try:
                self.open_engagement(Engagement(folder))
            except (ScopeError, OSError) as e:
                QMessageBox.warning(self, "This folder cannot be opened", clean(surface.reason(e)))

    def report(self):
        self.do(lambda: self.worker.say(f"Draft written to {self.worker.chat.report()}. Check every statement before you send it."))

    def clear(self):
        if self.busy or self.down:
            return
        self.do(lambda: self.worker.open(self.worker.chat.engagement))
        self.undo_button = None
        self.pages.setCurrentWidget(self.start_page)
        while self.column.count() > 1:
            row = self.column.takeAt(0).layout()
            while row and row.count():
                if w := row.takeAt(0).widget():
                    w.deleteLater()

    def closeEvent(self, event):
        self.hide()
        if "settings_page" in vars(self):
            self.settings_page.stop()
        self.worker.finish()
        for w in self.leaving:
            w.finish()
        event.accept()


def main(settings, engagement=None):
    app = QApplication(sys.argv[:1])
    surface.tell_when_the_disk_is_full()
    app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # the words are English
    app.setApplicationName("valcon-ai")
    app.setDesktopFileName("valcon-ai")
    w = Window(settings, engagement)
    w.show()
    return app.exec()
