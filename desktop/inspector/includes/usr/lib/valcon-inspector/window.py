"""The report window. It shows checked results only; the file itself never reaches Qt."""
import json
import os

from PySide6.QtCore import QStandardPaths, Qt, QThread, Signal
from PySide6.QtGui import QFont, QGuiApplication, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                               QProgressBar, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget)

import catalogue
import inspector
import malware
import report as reports
from sandbox import InspectorError, clean

COLOURS = {catalogue.HIGH: "#f06262", catalogue.MEDIUM: "#f09e48", catalogue.NOTE: "#8e9bad"}


class Work(QThread):
    progress = Signal(str)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, path, parent):
        super().__init__(parent)
        self.path = path

    def run(self):
        try:
            self.done.emit(inspector.inspect(self.path, self.progress.emit))
        except InspectorError as e:
            self.failed.emit(str(e))
        except Exception as e:
            self.failed.emit(f"The Inspector itself failed, so there is no report ({type(e).__name__}).")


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


def label(text, size=0, bold=False, dim=False, mono=False):
    """Text is always plain, so nothing in a report can be read as formatting or a link."""
    w = QLabel()
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setText(text)
    w.setWordWrap(True)
    w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    font = QFont("JetBrains Mono") if mono else w.font()
    font.setPointSizeF(max(8.0, w.font().pointSizeF() + size))
    font.setBold(bold)
    w.setFont(font)
    if dim:
        w.setForegroundRole(w.foregroundRole().PlaceholderText)
    return w


def breakable(text):
    """Let long names, hashes and addresses wrap."""
    return "\u200b".join(text[i:i + 24] for i in range(0, len(text), 24)) if max(map(len, text.split(" "))) > 40 else text


class Page(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(16, 16, 16, 16)
        self.box.setSpacing(12)
        self.setWidget(inner)


def card(level, *widgets):
    frame = QFrame()
    frame.setObjectName("card")
    frame.setStyleSheet(f"#card {{ border: 1px solid palette(mid); border-left: 4px solid {COLOURS[level]};"
                        " border-radius: 6px; background: palette(base); }")
    box = QVBoxLayout(frame)
    box.setContentsMargins(14, 10, 14, 12)
    box.setSpacing(4)
    for w in widgets:
        box.addWidget(w)
    return frame


def finding_card(f):
    level = label(catalogue.LEVEL_NAMES[f["level"]], -1, bold=True)
    level.setStyleSheet(f"color: {COLOURS[f['level']]}")
    parts = [level, label(f["title"], 1, bold=True), label(f["meaning"])]
    for e in f["evidence"]:
        where, what = reports.evidence_text(e)
        parts += [label(where, -1, dim=True), label(breakable(what), -1, mono=True)]
    if reports.more(f):
        parts.append(label(reports.more(f), -1, dim=True))
    return card(f["level"], *parts)


class Window(QWidget):
    def __init__(self, path):
        super().__init__()
        self.path, self.report, self.work = path, None, None
        self.setWindowTitle(f"{clean(os.path.basename(path), 80)} - Valcon Inspector")
        self.resize(860, 720)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        QShortcut(QKeySequence.StandardKey.Close, self, self.close)
        QShortcut(QKeySequence("Esc"), self, self.close)
        self.inspect()

    def page(self):
        """Replace what the window shows with an empty page below the file's name."""
        if old := self.layout().takeAt(0):
            old.widget().hide()
            old.widget().deleteLater()
        body = QWidget()
        self.box = QVBoxLayout(body)
        self.box.setContentsMargins(20, 18, 20, 16)
        self.box.setSpacing(12)
        self.box.addWidget(label(breakable(clean(os.path.basename(self.path))), 5, bold=True))
        self.layout().addWidget(body)

    def busy(self, work, finished):
        """Show the progress of a thread, then go on with `finished` or the failure."""
        self.page()
        status = label("Starting")
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        self.box.addWidget(status)
        self.box.addWidget(bar)
        self.box.addStretch()
        self.work = work
        work.progress.connect(status.setText)
        work.done.connect(finished)
        work.start()

    def inspect(self):
        work = Work(self.path, self)
        work.failed.connect(self.show_failure)
        self.busy(work, self.show_report)

    def show_failure(self, text):
        self.page()
        self.box.addWidget(card(catalogue.MEDIUM, label("No report", 1, bold=True), label(text)))
        self.box.addStretch()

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
        self.busy(work, self.inspect)
        stop = QPushButton("Stop")
        stop.clicked.connect(work.requestInterruption)
        self.box.addWidget(stop, 0, Qt.AlignmentFlag.AlignRight)

    def update_failed(self, text):
        self.show_report(self.report)
        QMessageBox.warning(self, "Malware database", text)

    def database_row(self):
        state = self.report["malware_database"]
        text = f"Malware database: {malware.age_text(state)}." if state else \
            "Known malware was not checked, because the malware database is not on this computer."
        if state and state["old"]:
            text += " Newer malware may be missed."
        row = QHBoxLayout()
        row.addWidget(label(text, -1), 1)
        button = QPushButton("Update database" if state else "Download database")
        button.clicked.connect(self.update_database)
        row.addWidget(button)
        return row

    def show_report(self, r):
        self.page()
        self.report = r
        level = r["summary"]["level"]
        if level == catalogue.NOTE and r["summary"]["incomplete"]:
            level = catalogue.MEDIUM
        self.box.addWidget(card(level, label(r["summary"]["text"], 1, bold=True)))

        findings = Page()
        for f in r["findings"]:
            findings.box.addWidget(finding_card(f))
        if not r["findings"]:
            findings.box.addWidget(label("Nothing was found by the checks that ran. The Not checked tab lists what they "
                                         "could not see."))
        findings.box.addStretch()

        facts = Page()
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        for n, (k, v) in enumerate(reports.file_rows(r)):
            grid.addWidget(label(k, dim=True), n, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(label(breakable(v), mono=k.startswith(("SHA", "MD5"))), n, 1)
        grid.setColumnMinimumWidth(0, 200)
        facts.box.addLayout(grid)
        facts.box.addStretch()

        gaps = Page()
        gaps.box.addWidget(label("This report cannot tell you about the following.", bold=True))
        for n in r["not_checked"]:
            gaps.box.addWidget(label("•  " + n))
        gaps.box.addWidget(label("Checks that ran", bold=True))
        for c in r["checks"]:
            gaps.box.addWidget(label(f"•  {c['title']}: " + ("finished" if c["status"] == "done"
                                                             else "did not finish. " + c["detail"])))
        gaps.box.addStretch()

        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tabs.addTab(findings, f"Findings ({len(r['findings'])})")
        tabs.addTab(facts, "File details")
        tabs.addTab(gaps, "Not checked")
        self.box.addWidget(tabs, 1)

        self.box.addLayout(self.database_row())
        row = QHBoxLayout()
        row.addWidget(label("Analyzed on this computer. The file was not opened, run, changed or sent.", -1, dim=True), 1)
        copy = QPushButton("Copy SHA-256")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(r["file"]["sha256"]))
        save = QPushButton(QIcon.fromTheme("document-save"), "Save report")
        save.clicked.connect(self.save)
        row.addWidget(copy)
        row.addWidget(save)
        self.box.addLayout(row)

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
        self.work.requestInterruption()
        self.work.wait()        # every step has a time limit
        event.accept()


def main(args):
    app = QApplication(args[:1])
    app.setApplicationName("valcon-inspector")
    app.setApplicationDisplayName("Valcon Inspector")
    app.setDesktopFileName("valcon-inspector")
    app.setWindowIcon(QIcon.fromTheme("valcon", QIcon.fromTheme("document-preview")))
    paths = args[1:] or QFileDialog.getOpenFileName(None, "Choose a file to inspect", os.path.expanduser("~"))[:1]
    windows = [Window(p) for p in paths if p]
    for w in windows:
        w.show()
    return app.exec() if windows else 0
