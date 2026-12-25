"""The report window. It shows checked results only; the file itself never reaches Qt."""
import json
import locale
import os
import sys

from PySide6.QtCore import QStandardPaths, Qt, QThread, Signal
from PySide6.QtGui import QFontDatabase, QGuiApplication, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFileDialog, QGridLayout, QMessageBox, QProgressBar, QStackedWidget, QVBoxLayout, QWidget

import catalogue
import inspector
import malware
import report as reports
from sandbox import InspectorError, clean

sys.path.append("/usr/lib/valcon-apps")
from valcon_apps import ui  # noqa: E402
from valcon_apps.ui import surface  # noqa: E402

ICONS = {catalogue.HIGH: "alert-triangle", catalogue.MEDIUM: "zoom-in", catalogue.NOTE: "info-circle"}


class Work(QThread):
    progress = Signal(str)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, path, parent):
        super().__init__(parent)
        self.path = path

    def run(self):
        try:
            self.done.emit(inspector.inspect(self.path, self.tell))
        except InspectorError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(f"Fahson itself failed, so there is no report ({type(e).__name__}).")


    def tell(self, text):
        if self.isInterruptionRequested():      # copying a very large file, or waiting for another check, can take long
            raise InspectorError("The inspection was stopped.")
        self.progress.emit(text)


class Update(QThread):
    progress = Signal(str)
    done = Signal()
    failed = Signal(str)

    def run(self):
        try:
            malware.update(self.progress.emit, self.isInterruptionRequested)
            self.done.emit()
        except InspectorError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(f"The malware database could not be updated ({type(e).__name__}).")


def label(text, kind="", muted=False, mono=False):
    """Text is always plain, so nothing in a report can be read as formatting or a link."""
    w = ui.label(text, kind, muted, select=True)
    if mono:
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSizeF(font.pointSizeF() * .92)
        w.setFont(font)
    return w


def breakable(text):
    """Let long names, hashes and addresses wrap."""
    return "\u200b".join(text[i:i + 24] for i in range(0, len(text), 24)) if max(map(len, text.split(" "))) > 40 else text


def finding_card(f):
    words = [surface.words(catalogue.LEVEL_NAMES[f["level"]], .86, 600, "quiet" if f["level"] == catalogue.NOTE else "text"),
             label(f["title"], "heading"), label(f["meaning"])]
    for e in f["evidence"]:
        where, what = reports.evidence_text(e)
        words += [label(where, "note"), label(breakable(what), mono=True)]
    if reports.more(f):
        words.append(label(reports.more(f), "note"))
    badge = surface.Badge(ICONS[f["level"]])
    return ui.Card(ui.box(badge, 1), ui.page(*words, gap=5), across=True, gap=16,
                   warm={catalogue.HIGH: .16, catalogue.MEDIUM: .07}.get(f["level"], 0))


def middle(*parts):
    """A page that scrolls, with its parts below each other in the middle of the window."""
    column = ui.page(*parts, 1, gap=12)
    column.setMaximumWidth(1000)
    side = ui.box(across=True, margins=(28, 14, 28, 24))
    side.addStretch(1)
    side.addWidget(column, 1000)
    side.addStretch(1)
    page = QWidget()
    page.setLayout(side)
    return ui.Scroll(page)


class Window(ui.ThemeWatch, QWidget):
    def __init__(self, path=""):
        super().__init__()
        self.path, self.report, self.work = path, None, None
        self.resize(900, 760)
        self.setAcceptDrops(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        QShortcut(QKeySequence.StandardKey.Close, self, self.close)
        QShortcut(QKeySequence("Esc"), self, self.close)
        self.inspect() if path else self.show_start()

    def page(self, page):
        """Replace what the window shows."""
        if old := self.layout().takeAt(0):
            old.widget().hide()
            old.widget().deleteLater()
        self.layout().addWidget(page)

    def show_start(self):
        self.setWindowTitle(ui.names.name("inspector"))
        self.page(ui.Opening("paper", "What is in this file?", "Choose a file, or drop it here. Nothing in it is opened, run or sent anywhere.",
                             ui.points(("bug", "Known malware", "Compared with a database that stays on this computer."),
                                       ("eye", "Tricks that hide", "False names, hidden programs, and scripts inside documents."),
                                       ("file-report", "A report with proof", "Each finding shows where in the file it stands, and what was not checked.")),
                             actions=[surface.Button("Choose a file", self.choose, "folder", main=True)]))

    def choose(self):
        path = QFileDialog.getOpenFileName(self, "Choose a file to inspect", os.path.dirname(self.path) or os.path.expanduser("~"))[0]
        if path:
            self.look_at(path)

    def look_at(self, path):
        self.path = path
        self.inspect()

    def busy_now(self):
        return bool(self.work and self.work.isRunning())

    def dragEnterEvent(self, event):
        if not self.busy_now() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        event.acceptProposedAction()
        self.look_at(next(url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()))

    def name(self):
        return clean(os.path.basename(self.path), 80)

    def busy(self, work, finished, *parts):
        """Show the progress of a thread, then go on with `finished` or the failure."""
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        page = ui.Opening("paper", breakable(self.name()), "Starting", bar, *parts)
        self.page(page)
        self.work = work
        work.progress.connect(page.note.setText)
        work.done.connect(finished)
        work.start()

    def inspect(self):
        self.setWindowTitle(f"{self.name()} - {ui.names.name('inspector')}")
        work = Work(self.path, self)
        work.failed.connect(self.show_failure)
        self.busy(work, self.show_report)

    def show_failure(self, text):
        self.page(ui.Opening("paper", "No report", text, label(breakable(self.name()), "strong"),
                             actions=[surface.Button("Choose another file", self.choose, "folder", main=True)]))

    def update_database(self):
        ask = QMessageBox(QMessageBox.Icon.Question, "Malware database", malware.ABOUT_UPDATE, parent=self)
        ask.setTextFormat(Qt.TextFormat.PlainText)
        download = ask.addButton("Download", QMessageBox.ButtonRole.AcceptRole)
        ask.addButton(QMessageBox.StandardButton.Cancel)
        ask.exec()
        if ask.clickedButton() is not download:
            return
        work = Update(self)
        work.failed.connect(self.update_failed)
        self.busy(work, self.inspect, ui.box(1, ui.button("Stop", work.requestInterruption), across=True))

    def update_failed(self, text):
        self.show_report(self.report)
        QMessageBox.warning(self, "Malware database", text)

    def database_row(self):
        state = self.report["malware_database"]
        text = f"{malware.age_text(state)}." if state else "It is not on this computer, so known malware was not checked."
        if state and state["old"]:
            text += " Newer malware may be missed."
        return surface.Rows(surface.Row("Malware database", text[:1].upper() + text[1:],
                                        ui.button("Update" if state else "Download", self.update_database), "database"))

    def show_report(self, r):
        self.report = r
        level = r["summary"]["level"]
        if level == catalogue.NOTE and r["summary"]["incomplete"]:
            level = catalogue.MEDIUM
        copy = ui.button("Copy SHA-256", lambda: QGuiApplication.clipboard().setText(r["file"]["sha256"]))
        verdict = ui.Card(ui.box(surface.Badge(ICONS[level]), 1),
                          ui.page(surface.words(breakable(self.name()), 1.5, 600, "loud"), label(r["summary"]["text"]),
                                  ui.box(surface.Button("Save report", self.save, "download", main=True), copy,
                                         ui.button("Another file", self.choose), 1, across=True, margins=(0, 10, 0, 0), gap=10), gap=6),
                          across=True, margins=22, gap=18, warm={catalogue.HIGH: .2, catalogue.MEDIUM: .09}.get(level, 0))

        findings = [finding_card(f) for f in r["findings"]] or [ui.Card(label(
            "Nothing was found by the checks that ran. The page \"Not checked\" lists what they could not see."))]
        if not r["malware_database"] or r["malware_database"]["old"]:
            findings.append(self.database_row())
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        for n, (k, v) in enumerate(reports.file_rows(r)):
            grid.addWidget(label(k, muted=True), n, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(label(breakable(v), mono=k.startswith(("SHA", "MD5"))), n, 1)
        grid.setColumnMinimumWidth(0, 170)
        gaps = [ui.Card(label("This report cannot tell you", "heading"), *(label("•  " + n) for n in r["not_checked"]))] if r["not_checked"] else []
        ran = [surface.Row(c["title"], "" if c["status"] == "done" else "Did not finish. " + c["detail"],
                           icon="shield-check" if c["status"] == "done" else "alert-triangle") for c in r["checks"]]

        pages = QStackedWidget()
        for parts in (findings, [ui.Card(grid)], [*gaps, label("Checks that ran", "heading"), surface.Rows(*ran), self.database_row()]):
            pages.addWidget(middle(*parts))
        names = (f"Findings ({len(r['findings'])})", "File details", "Not checked")
        tabs = surface.Segments(enumerate(names))
        tabs.show_value(0)
        tabs.chosen.connect(pages.setCurrentIndex)
        note = label("Checked on this computer. The file was not opened, run, changed or sent.", "note")
        note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row = ui.box(tabs, note, across=True, gap=14)
        row.setStretch(1, 1)
        head = ui.page(verdict, row, gap=14)
        head.setMaximumWidth(1000)
        across = ui.box(across=True, margins=(28, 24, 28, 0))
        across.addStretch(1)
        across.addWidget(head, 1000)
        across.addStretch(1)
        whole = QWidget()
        column = ui.box(gap=0)
        column.addLayout(across)
        column.addWidget(pages, 1)
        whole.setLayout(column)
        self.page(whole)

    def save(self):
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation) or os.path.expanduser("~")
        # The inspected name is left out: it may be built to mislead.
        start = os.path.join(folder, f"valcon-report-{self.report['file']['sha256'][:12]}.html")
        path, kind = QFileDialog.getSaveFileName(self, "Save report", start, "Web page (*.html);;Text (*.txt);;JSON (*.json)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += {"T": ".txt", "J": ".json"}.get(kind[:1], ".html")
        body = json.dumps(self.report, indent=2) if path.endswith(".json") else \
            reports.as_text(self.report) if path.endswith(".txt") else reports.as_html(self.report)
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(body)
        except OSError as e:
            QMessageBox.warning(self, "Save report", f"The report could not be saved: {e.strerror}.")

    def closeEvent(self, event):
        self.hide()
        if self.work:
            self.work.requestInterruption()
            self.work.wait()        # every step has a time limit
        event.accept()


def main(args):
    app = QApplication(args[:1])
    surface.tell_when_the_disk_is_full()
    app.setLayoutDirection(Qt.LayoutDirection.LeftToRight)      # its text is English
    locale.setlocale(locale.LC_TIME, "C")      # and so are the months in it
    app.setApplicationName("valcon-inspector")
    app.setApplicationDisplayName(ui.names.name("inspector"))
    app.setDesktopFileName("valcon-inspector")
    app.setWindowIcon(QIcon.fromTheme("valcon", QIcon.fromTheme("document-preview")))
    windows = [Window(p) for p in args[1:]] or [Window()]
    for w in windows:
        w.show()
    return app.exec()
