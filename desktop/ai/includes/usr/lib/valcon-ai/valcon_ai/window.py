"""The assistant's window."""
import queue
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                             QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget)

from . import config
from .chat import Chat
from .cli import HOME, create
from .engagement import Engagement
from .model import Model, ModelError
from .scope import ScopeError
from .text import clean

LOGO = "/usr/share/icons/hicolor/scalable/apps/valcon.svg"  # for a desktop without an icon theme
EDGE = 6  # width of the border that resizes the window


def mix(a, b, part):
    """part of colour a over colour b."""
    return QColor(*(round(x * part + y * (1 - part)) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3]))).name()


def style(palette):
    back, text = palette.color(QPalette.ColorRole.Window), palette.color(QPalette.ColorRole.WindowText)
    accent = palette.color(QPalette.ColorRole.Highlight)
    on_accent = palette.color(QPalette.ColorRole.HighlightedText)
    return f"""
    #window {{ background: {back.name()}; border: 1px solid {mix(text, back, .22)}; border-radius: 10px; }}
    #window[full="true"] {{ border-radius: 0; border: none; }}
    #titlebar {{ border: none; border-bottom: 1px solid {mix(text, back, .16)}; }}
    #title {{ font-weight: 600; font-size: 11pt; }}
    #user, #answer, #proposal {{ background: {mix(text, back, .07)}; border: 1px solid {mix(text, back, .12)}; border-radius: 10px; }}
    #user {{ background: {mix(text, back, .15)}; }}
    #proposal {{ border-color: {accent.name()}; }}
    #badge {{ background: {mix(text, back, .07)}; border: 1px solid {mix(text, back, .14)}; border-radius: 19px; }}
    #pill {{ background: {mix(text, back, .13)}; border-radius: 10px; padding: 3px 10px; color: {mix(text, back, .8)}; font-size: 9pt; }}
    #command {{ font-family: monospace; background: {mix(text, back, .12)}; border-radius: 6px; padding: 8px; }}
    #note, #label {{ color: {mix(text, back, .65)}; font-size: 9pt; }}
    #ask {{ background: {mix(text, back, .05)}; border: 1px solid {accent.name()}; border-radius: 8px; }}
    #ask QLineEdit {{ background: transparent; border: none; padding: 10px 6px 10px 12px; font-size: 10.5pt; }}
    QToolButton {{ background: transparent; border: none; border-radius: 6px; padding: 5px; }}
    QToolButton:hover, QToolButton:focus {{ background: {mix(text, back, .14)}; }}
    QToolButton::menu-indicator {{ image: none; }}
    QPushButton#yes {{ background: {accent.name()}; color: {on_accent.name()}; }}
    QPushButton#yes, QPushButton#no {{ border: 1px solid {accent.name()}; border-radius: 6px; padding: 6px 16px; }}
    QPushButton:disabled {{ color: {mix(text, back, .4)}; background: transparent; border-color: {mix(text, back, .2)}; }}
    QScrollArea, #messages {{ background: transparent; border: none; }}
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

    def path(*points):
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
    if kind == "minimise":
        path((4.5, 7), (9, 11.5), (13.5, 7))
    elif kind == "maximise":
        path((4.5, 11), (9, 6.5), (13.5, 11))
    elif kind == "close":
        path((4.5, 4.5), (13.5, 13.5))
        path((13.5, 4.5), (4.5, 13.5))
    elif kind == "stop":
        p.setBrush(colour)
        p.drawRoundedRect(QRectF(5, 5, 8, 8), 1.5, 1.5)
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
            self.failed.emit(clean(str(e)))
            return
        try:
            self.model.wait(self.loading.emit)
            self.warming.emit()   # loaded; reading the instructions takes a while on a slow computer
            self.open(self.engagement)
            self.ready.emit()
            while (job := self.jobs.get()) is not None:
                try:
                    job()
                except (ScopeError, OSError, ValueError) as e:
                    self.said.emit(clean(str(e)))
                except KeyboardInterrupt:
                    self.said.emit("Stopped.")
                self.idle.emit()
        except (ModelError, KeyboardInterrupt) as e:
            self.failed.emit(clean(str(e)))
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

    def finish(self):
        self.jobs.put(None)
        self.stop()
        if not self.wait(8000) and self.model:
            self.model.proc.kill()
            self.wait(2000)


class Window(QWidget):
    def __init__(self, settings, engagement=None):
        super().__init__()
        self.settings, self.answer, self.pills, self.text, self.busy = settings, None, None, "", False
        self.undo_button = None
        self.setWindowTitle(settings["name"])
        self.setWindowIcon(QIcon.fromTheme("valcon", QIcon(LOGO)))
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumSize(380, 320)
        self.resize(546, 460)
        self.setMouseTracking(True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.frame = QFrame(objectName="window")
        self.frame.setMouseTracking(True)
        outer.addWidget(self.frame)
        body = QVBoxLayout(self.frame)
        body.setContentsMargins(1, 1, 1, 1)
        body.setSpacing(0)
        body.addWidget(self.make_titlebar())

        self.messages = QWidget(objectName="messages")
        self.column = QVBoxLayout(self.messages)
        self.column.setContentsMargins(18, 18, 18, 8)
        self.column.setSpacing(14)
        self.column.addStretch()
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.messages)
        self.follow = True
        bar = self.scroll.verticalScrollBar()
        bar.valueChanged.connect(lambda v: setattr(self, "follow", v >= bar.maximum() - 30))
        bar.rangeChanged.connect(lambda _, top: self.follow and bar.setValue(top))
        body.addWidget(self.scroll, 1)

        ask = QFrame(objectName="ask")
        row = QHBoxLayout(ask)
        row.setContentsMargins(2, 2, 6, 2)
        self.input = QLineEdit(placeholderText=f"Ask {settings['name'].split()[0]}...")
        self.input.setAccessibleName("Your question")
        self.input.returnPressed.connect(self.send)
        self.send_button = QToolButton()
        self.send_button.setIconSize(QSize(24, 24))
        self.send_button.clicked.connect(self.send_or_stop)
        row.addWidget(self.input)
        row.addWidget(self.send_button)
        holder = QHBoxLayout()
        holder.setContentsMargins(18, 8, 18, 18)
        holder.addWidget(ask)
        body.addLayout(holder)
        self.restyle()

        self.start_worker(engagement)
        self.input.setFocus()

    def start_worker(self, engagement):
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
        w.start()

    def retry(self, button):
        button.setEnabled(False)
        self.worker.wait(8000)
        self.busy, self.answer = False, None
        self.input.setEnabled(True)
        self.show_send()
        self.start_worker(self.worker.engagement)

    # Title bar

    def make_titlebar(self):
        self.titlebar = QFrame(objectName="titlebar")
        self.titlebar.setFixedHeight(43)
        row = QHBoxLayout(self.titlebar)
        row.setContentsMargins(24, 0, 10, 0)
        row.setSpacing(4)
        logo = QLabel()
        logo.setPixmap(QIcon.fromTheme("valcon", QIcon(LOGO)).pixmap(28, 28))
        row.addWidget(logo)
        row.addSpacing(8)
        row.addWidget(QLabel(self.settings["name"], objectName="title"))
        self.client = QLabel(objectName="note")
        row.addSpacing(8)
        row.addWidget(self.client)
        row.addStretch()
        self.status = QToolButton()
        self.status.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.status.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.status.setMenu(self.make_menu())
        row.addWidget(self.status)
        row.addSpacing(8)
        self.window_buttons = []
        for kind, name, action in (("minimise", "Minimise", self.showMinimized), ("maximise", "Maximise", self.toggle),
                                   ("close", "Close", self.close)):
            b = QToolButton(toolTip=name)
            b.setAccessibleName(name)
            b.clicked.connect(action)
            row.addWidget(b)
            self.window_buttons.append((kind, b))
        return self.titlebar

    def make_menu(self):
        m = QMenu(self)
        about = m.addAction(f"{config.model_title(self.settings['model'])}, on this computer only")
        about.setEnabled(False)
        m.addSeparator()
        m.addAction("New client folder...", self.new_client)
        m.addAction("Open client folder...", self.open_client)
        self.report_action = m.addAction("Draft report", self.report)
        self.report_action.setEnabled(False)
        m.addSeparator()
        m.addAction("Clear conversation", self.clear)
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

    def toggle(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def edges(self, pos):
        e = Qt.Edge(0)
        if not self.isMaximized():
            e |= Qt.Edge.LeftEdge if pos.x() < EDGE else Qt.Edge(0)
            e |= Qt.Edge.RightEdge if pos.x() >= self.width() - EDGE else Qt.Edge(0)
            e |= Qt.Edge.TopEdge if pos.y() < EDGE else Qt.Edge(0)
            e |= Qt.Edge.BottomEdge if pos.y() >= self.height() - EDGE else Qt.Edge(0)
        return e

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if e := self.edges(pos):
                self.windowHandle().startSystemResize(e)
            elif pos.y() <= self.titlebar.height():
                self.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, event):
        if event.position().y() <= self.titlebar.height():
            self.toggle()

    def mouseMoveEvent(self, event):
        e, E = self.edges(event.position().toPoint()), Qt.Edge
        shape = Qt.CursorShape.ArrowCursor
        if e in (E.LeftEdge | E.TopEdge, E.RightEdge | E.BottomEdge):
            shape = Qt.CursorShape.SizeFDiagCursor
        elif e in (E.RightEdge | E.TopEdge, E.LeftEdge | E.BottomEdge):
            shape = Qt.CursorShape.SizeBDiagCursor
        elif e & (E.LeftEdge | E.RightEdge):
            shape = Qt.CursorShape.SizeHorCursor
        elif e:
            shape = Qt.CursorShape.SizeVerCursor
        self.setCursor(shape)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            self.restyle()
        elif event.type() == QEvent.Type.WindowStateChange:
            self.frame.setProperty("full", self.isMaximized())
            self.restyle()
        super().changeEvent(event)

    def restyle(self):
        palette = QApplication.palette()
        self.colour = palette.color(QPalette.ColorRole.WindowText)
        self.accent = palette.color(QPalette.ColorRole.Highlight)
        self.frame.setStyleSheet(style(palette))
        for kind, b in self.window_buttons:
            b.setIcon(draw(kind, self.colour))
        self.show_send()

    def show_send(self):
        self.send_button.setIcon(draw("stop" if self.busy else "send", self.accent, 24))
        self.send_button.setAccessibleName("Stop" if self.busy else "Send")
        self.send_button.setToolTip("Stop" if self.busy else "Send")

    # Messages

    def add(self, widget, right=False, badge=False):
        row = QHBoxLayout()
        row.setSpacing(12)
        if right:
            row.addStretch(1)
            row.addWidget(widget, 0)
        else:
            if badge:
                b = QLabel(objectName="badge", alignment=Qt.AlignmentFlag.AlignCenter)
                b.setFixedSize(38, 38)
                b.setPixmap(QIcon.fromTheme("valcon", QIcon(LOGO)).pixmap(24, 24))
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
        icon = QLabel()
        icon.setPixmap(draw("person", self.colour, 26).pixmap(26, 26))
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
        if not self.busy:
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
        self.set_status(f"Local • {config.model_title(self.settings['model'], 'short')}", "#35c759")

    def on_failed(self, text):
        self.set_status("Not running", "#e5484d")
        self.on_note(text)
        self.input.setEnabled(False)
        again = QPushButton("Try again", objectName="no")
        again.clicked.connect(lambda: self.retry(again))
        self.add(again)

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
        self.report_action.setEnabled(e is not None)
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
                QMessageBox.warning(d, "Check the details", clean(str(e)))
        buttons.accepted.connect(accept)
        d.exec()

    def open_client(self):
        folder = QFileDialog.getExistingDirectory(self, "Open client folder", str(HOME if HOME.is_dir() else Path.home()))
        if folder:
            try:
                self.open_engagement(Engagement(folder))
            except (ScopeError, OSError) as e:
                QMessageBox.warning(self, "This folder cannot be opened", clean(str(e)))

    def report(self):
        self.do(lambda: self.worker.say(f"Draft written to {self.worker.chat.report()}. Check every statement before you send it."))

    def clear(self):
        if self.busy:
            return
        self.do(lambda: self.worker.open(self.worker.chat.engagement))
        self.undo_button = None
        while self.column.count() > 1:
            row = self.column.takeAt(0).layout()
            while row and row.count():
                if w := row.takeAt(0).widget():
                    w.deleteLater()

    def closeEvent(self, event):
        self.hide()
        self.worker.finish()
        event.accept()


def main(settings, engagement=None):
    app = QApplication(sys.argv[:1])
    app.setApplicationName("valcon-ai")
    app.setDesktopFileName("valcon-ai")
    w = Window(settings, engagement)
    w.show()
    return app.exec()
