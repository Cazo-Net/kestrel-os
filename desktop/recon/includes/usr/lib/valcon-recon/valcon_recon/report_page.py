"""Where the hunter writes a report to a bug bounty program: the form, what is still missing, and how it will read."""
from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QCheckBox, QComboBox, QCompleter, QLineEdit, QMessageBox, QPlainTextEdit, QWidget

from valcon_ai.scope import Scope, ScopeError
from valcon_ai.text import clean, line

from . import bounty, drafts, platforms
from .hunt_look import Preview, between
from .look import label, surface, ui
from .space import Busy

TEXTS = (("summary", "What is wrong", "One or two sentences: which part is weak, and why.", 84),
         ("steps", "Steps to repeat it", "1. Open https://...\n2. Change the number in the address to that of another account.\n3. The other account's data appears.", 168),
         ("impact", "What an attacker gains", "Whose data or money is at risk, and what the attacker needs for it.", 92),
         ("evidence", "Evidence", "Requests, answers or code. Leave out passwords, cookies and other people's data.", 112))


PICTURES = 8        # that are offered, the newest ones


def pays(program, severity):
    """What the program's table says for a severity, over all its groups, or an empty text."""
    found = [(low, high) for _, amounts in program["rewards"] for s, low, high in amounts if s == severity]
    if not found:
        return ""
    return between(min(low for low, _ in found), max(high for _, high in found), program["currency"])


class Editor(QWidget):
    closed = Signal()
    asked = Signal(object)          # a function that asks a platform, and may take a while

    def __init__(self):
        super().__init__()
        self.draft = self.program = self.folder = self.scope = None
        self.others, self.sending = [], False
        self.later = QTimer(self, singleShot=True, interval=500)
        self.later.timeout.connect(self.keep)
        self.narrow = False
        self.back = surface.Button("", self.close_it, "arrow-left", name="Back")
        self.head, self.sub = surface.Line("", 1.5, 600, "loud"), surface.Line("", .95, tone="quiet")
        self.away = surface.Button("Delete", self.remove, "trash", name="Delete")
        self.copy = surface.Button("Copy the text", self.copy_text, "clipboard", name="Copy the text")
        self.go = surface.Button("", self.finish, "send", main=True)
        self.note = ui.box(gap=12)
        self.form = ui.box(gap=7)
        self.checks = ui.box(gap=8)
        self.check_card = ui.Card(self.checks)
        self.preview = Preview()
        left = ui.Card(self.form, 1)
        right = ui.page(self.check_card, ui.Card(label("How it will read", "heading"), self.preview, gap=10), 1, gap=16)
        self.sides = ui.Sides(left, right, (5, 4), least=820)
        self.top = ui.page(ui.box(self.back, ui.box(self.head, self.sub, gap=1), self.away, self.copy, self.go, across=True, gap=10))
        column = ui.page(self.top, self.note, self.sides, 1, gap=16)
        column.setMaximumWidth(1100)
        across = ui.box(across=True)
        across.addStretch(1)
        across.addWidget(column, 1000)
        across.addStretch(1)
        self.view = ui.Scroll(ui.page(across, 1, margins=(28, 20, 28, 28)))
        self.setLayout(ui.box(self.view))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.narrow != (self.width() < 820):     # leave room for the title
            self.narrow = not self.narrow
            for b, words in ((self.away, "Delete"), (self.copy, "Copy the text")):
                b.setText("" if self.narrow else words)
                b.updateGeometry()

    # Opening

    def open(self, folder, draft, others=()):
        """Show a report. A new one becomes a file with the first change."""
        self.program, self.scope = bounty.load(folder), Scope.load(folder / "scope.toml")
        if self.program is None:
            raise ScopeError("This workspace is not for a bug bounty program.")
        self.folder, self.draft, self.others = folder, draft, list(others)
        self.platform = platforms.named(self.program["key"])
        self.fill()
        self.view.verticalScrollBar().setValue(0)

    def can_send(self):
        try:
            return bool(self.platform and self.platform.sends and self.program["number"] and self.platform.saved())
        except platforms.PlatformError:
            return False

    def fill(self):
        d, p = self.draft, self.program
        self.head.setText(f"Report to {line(p['name'], 60)}")
        fresh = d.state == "draft"
        self.away.setVisible(fresh and bool(d.number))
        self.go.setVisible(fresh)
        self.go.setText(f"Send to {self.platform.title}" if self.can_send() else "Copy and open the page")
        self.go.updateGeometry()
        self.copy.setVisible(self.can_send() or not fresh)
        self.show_state()
        ui.clear(self.form)
        self.inputs = {}
        add = self.form.addWidget
        if d.issue:
            add(label(f"It began with a scan's result: {d.issue}. Check it by hand before you report it.", "small"))
        self.inputs["title"] = title = QLineEdit(d.title)
        title.setPlaceholderText("Anyone can read other people's invoices at /api/invoices")
        title.setMaxLength(250)
        self.inputs["target"] = target = QLineEdit(d.target)
        target.setPlaceholderText("https://...")
        known = QCompleter([line(e.text, 200) for e in p["entries"] if e.inside][:2000], target)
        known.setFilterMode(Qt.MatchFlag.MatchContains)
        known.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        target.setCompleter(known)
        for name, words, w in (("title", "Title", title), ("target", "Where the bug is", target)):
            self.name(words, w)
            add(w)
            w.textChanged.connect(self.changed)
        self.belongs = label("", "small")
        add(self.belongs)
        self.severity = surface.Segments([(s, s.capitalize()) for s in drafts.SEVERITIES])
        self.severity.setAccessibleName("How serious it is")
        self.severity.show_value(d.severity)
        self.severity.chosen.connect(self.changed)
        self.worth = label("", "small")
        self.name("How serious it is")
        self.form.addLayout(ui.box(self.severity, 1, across=True))
        add(self.worth)
        self.weakness = None
        if p["weaknesses"]:
            self.weakness = w = QComboBox()
            w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(18)
            w.setEditable(True)
            w.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            w.addItem("", "")
            for number, name in sorted(p["weaknesses"], key=lambda x: x[1].lower()):
                w.addItem(name, number)
            w.completer().setFilterMode(Qt.MatchFlag.MatchContains)
            w.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
            w.lineEdit().setPlaceholderText("Type to search")
            w.setCurrentIndex(max(0, w.findData(d.weakness)))
            w.editTextChanged.connect(self.changed)
            self.name("Kind of weakness", w)
            add(w)
        for key, words, hint, high in TEXTS:
            self.inputs[key] = w = QPlainTextEdit(getattr(d, key))
            w.setPlaceholderText(hint)
            w.setFixedHeight(high)
            w.setTabChangesFocus(True)
            w.textChanged.connect(self.changed)
            self.name(words, w)
            add(w)
        self.show_pictures()
        self.answers = {q["id"]: self.question(q) for q in p["questions"]}
        for w in (*self.pictures.values(), *self.inputs.values(), self.severity, self.weakness, *self.answers.values()):
            if w is not None:
                w.setEnabled(fresh)
        self.changed(keep=False)

    def show_pictures(self):
        """Pictures that prove it. The platforms take files only on their own pages, so the hunter adds them there."""
        self.pictures, there = {}, drafts.pictures(self.folder)
        shown = [n for n in self.draft.pictures if n in there]
        shown += [n for n in there if n not in shown][:max(0, PICTURES - len(shown))]
        if not shown:
            return
        self.name("Pictures and recordings")
        for n in shown:
            self.pictures[n] = w = QCheckBox(line(n, 80).replace("&", "&&"))
            w.setChecked(n in self.draft.pictures)
            w.toggled.connect(self.changed)
            self.form.addWidget(w)
        self.form.addWidget(label("Tick what belongs to this report. You add the files on the platform's page, and Valcon reminds you of them.", "small"))

    def reminder(self):
        """The files that still have to be added by hand, as parts of a card."""
        if not self.draft.pictures:
            return []
        return [label("Add these files on its page: " + ", ".join(line(n, 80) for n in self.draft.pictures)),
                ui.box(surface.Button("Show the files", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder / drafts.PICTURES))), "folder"), 1, across=True)]

    def name(self, words, widget=None):
        self.form.addSpacing(6)
        self.form.addWidget(label(words, "strong"))
        if widget is not None:
            widget.setAccessibleName(words)

    def question(self, q):
        """What the program itself asks."""
        given = self.draft.answers.get(q["id"], "")
        if q["kind"] == "checkbox":
            w = QCheckBox(line(q["label"], 120).replace("&", "&&"))
            w.setChecked(given == "true")
            w.toggled.connect(self.changed)
            self.form.addSpacing(6)
        else:
            self.name(q["label"] + ("" if q["required"] else " (optional)"))
            if q["items"]:
                w = QComboBox()
                w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                w.addItems(["", *q["items"]])
                w.setCurrentText(given)
                w.setAccessibleDescription(q["label"])      # its name on Linux is its value
                w.currentIndexChanged.connect(self.changed)
            else:
                w = QLineEdit(given)
                w.textChanged.connect(self.changed)
            w.setAccessibleName(q["label"])
        if q["help"]:
            self.form.addWidget(label(q["help"], "small"))
        self.form.addWidget(w)
        return w

    def show_state(self):
        """What became of a report that is no draft any more."""
        ui.clear(self.note)
        d, name = self.draft, self.program["platform"] or "the program"
        see = surface.Button("Open it" if d.sent else "Open my reports", self.open_reports, "link")
        if d.state == "sent":
            self.sub.setText("Sent")
            words = f"Sent on {d.day}" + (f", report {d.sent} on {name}" if d.sent else "")
            self.note.addWidget(ui.Card(label(words, "strong"), *([see] if self.address() else []), across=True, gap=12))
            if self.draft.pictures:
                self.note.addWidget(ui.Card(*self.reminder(), gap=10))
        elif d.state == "sending":
            self.sub.setText("Nobody knows yet whether it arrived")
            self.note.addWidget(ui.Card(
                label(f"Did {name} get this report?", "heading"),
                label("The connection broke while it was being sent. Look at your reports there first, so that it isn't sent twice.", "muted"),
                ui.box(*([see] if self.address() else []), surface.Button("It is there", lambda: self.settle(True)), surface.Button("It is not there", lambda: self.settle(False)), 1,
                       across=True, margins=(0, 6, 0, 0)), warm=.10))
        else:
            self.sub.setText("Draft. It stays on this computer until you send it.")

    # Changing

    def take(self):
        """Put what the form says into the draft. Returns whether that changed it."""
        d, before = self.draft, repr(self.draft)
        for key, w in self.inputs.items():
            setattr(d, key, clean(w.text() if isinstance(w, QLineEdit) else w.toPlainText()))
        d.severity = self.severity.value() or ""
        if self.weakness is not None:
            at = self.weakness.findText(self.weakness.currentText(), Qt.MatchFlag.MatchFixedString)
            d.weakness = self.weakness.itemData(at) if at > 0 else ""
        d.pictures = [n for n, w in self.pictures.items() if w.isChecked()]
        for number, w in self.answers.items():
            value = ("true" if w.isChecked() else "") if isinstance(w, QCheckBox) else w.currentText() if isinstance(w, QComboBox) else clean(w.text())
            if value:
                d.answers[number] = value
            else:
                d.answers.pop(number, None)
        return repr(d) != before

    def changed(self, *_, keep=True):
        d, p = self.draft, self.program
        if d.state == "draft" and self.take() and keep:
            self.later.start()
        self.missing, self.hints = drafts.check(d, p, self.scope, self.others)
        a = drafts.asset(d.target, p["entries"])
        self.belongs.setText(" · ".join(filter(None, (f"Belongs to {line(a.text, 80)}", f"up to {a.most}" if a.most in drafts.SEVERITIES else "",
                                                      {True: "pays bounties", False: "pays no bounty"}.get(a.pays, "")))) if a else "")
        self.belongs.setVisible(bool(a))
        worth = pays(p, d.severity)
        self.worth.setText(f"This program's table says {worth} for {d.severity}." + ("" if p["currency"] else " Its page says in which currency.") if worth else "")
        self.worth.setVisible(bool(worth))
        ui.clear(self.checks)
        add = self.checks.addWidget
        if d.state == "draft":
            add(label("Still missing" if self.missing else "Ready to send", "heading"))
            for text in self.missing:
                add(label(f"•  {text}"))
            if not self.missing:
                add(label("Read it once more as someone who has never seen this site.", "muted"))
        if self.hints and d.state == "draft":
            add(label("Think about", "strong"))
            for text in self.hints:
                add(label(f"•  {text}", "muted"))
        self.check_card.setVisible(d.state == "draft")
        self.go.setEnabled(not self.missing and not self.sending)
        self.preview.show_text(self.words())

    def words(self):
        """The whole report as one text."""
        d = self.draft
        impact = f"\n\n## Impact\n\n{d.impact.strip()}" if self.program["key"] == "hackerone" and d.impact.strip() else ""
        return f"# {d.title.strip() or 'Without a title'}\n\n{drafts.whole(d, self.program['key'])}{impact}"

    def keep(self):
        """Save the draft now."""
        self.later.stop()
        if self.draft is None or self.draft.state != "draft":
            return True
        try:
            drafts.save(self.folder, self.draft)
        except OSError as e:
            ui.tell(self, "The report was not saved", clean(surface.reason(e)))
            return False
        self.away.setVisible(True)
        return True

    def close_it(self):
        if self.later.isActive() and not self.keep():
            return
        self.closed.emit()

    def flush(self):
        """Before the window closes."""
        if self.later.isActive():
            self.keep()

    def remove(self):
        if ui.ask(self, "Delete this report?", "It is deleted from this computer. It can't be brought back.", "Delete", danger=True):
            self.later.stop()
            drafts.delete(self.folder, self.draft)
            self.closed.emit()

    # Sending

    def address(self):
        """Where the hunter sees this report, or all of them."""
        if self.platform is None:
            return self.program["link"]
        if self.platform.key == "hackerone":
            return f"https://hackerone.com/reports/{self.draft.sent}" if self.draft.sent.isdigit() else "https://hackerone.com/bugs"
        return self.platform.site + "/submissions"

    def open_reports(self):
        QDesktopServices.openUrl(QUrl(self.address()))

    def copy_text(self):
        QGuiApplication.clipboard().setText(self.words())
        self.sub.setText("Copied. The first line is the title.")

    def finish(self):
        if self.missing or self.sending or not self.keep():
            return
        if self.can_send():
            self.send()
            return
        self.copy_text()
        if self.program["link"]:
            QDesktopServices.openUrl(QUrl(self.program["link"]))
        ui.clear(self.note)
        self.note.addWidget(ui.Card(
            label("The text is copied", "heading"),
            label(f"Paste it into the report form of {self.program['platform'] or 'the program'}. Its first line is the title. Add your pictures there.", "muted"), *self.reminder(),
            ui.box(surface.Button("I sent it", lambda: self.settle(True)), 1, across=True, margins=(0, 6, 0, 0)), warm=.10))
        self.view.verticalScrollBar().setValue(0)

    def agreed(self):
        """The last question before a report leaves the computer. It can't be taken back afterwards."""
        m = QMessageBox(QMessageBox.Icon.Question, "Send the report?", "", parent=self)
        m.setTextFormat(Qt.TextFormat.PlainText)
        m.setText(f"Send this report to {self.program['name']}?")
        more = "\n\n".join(["It goes to the program through your HackerOne account, exactly as the preview shows it. It can't be taken back. "
                            "Pictures and videos can be added on its page afterwards.", *self.hints])
        m.setInformativeText(more)
        sure = QCheckBox("I repeated these steps myself, and they work")
        m.setCheckBox(sure)
        go = m.addButton("Send", QMessageBox.ButtonRole.AcceptRole)
        stay = m.addButton(QMessageBox.StandardButton.Cancel)
        m.setDefaultButton(stay)
        m.setEscapeButton(stay)
        go.setEnabled(False)
        sure.toggled.connect(go.setEnabled)
        m.exec()
        return m.clickedButton() is go and sure.isChecked()

    def send(self):
        if not self.agreed():
            return
        self.sending = True
        self.go.setEnabled(False)
        self.sides.setEnabled(False)
        self.top.setEnabled(False)
        self.sub.setText("Sending...")
        folder, d, p, platform = self.folder, self.draft, self.program, self.platform

        def job():
            try:
                return drafts.send(folder, d, p, platform), None
            except (platforms.PlatformError, ScopeError, OSError, Busy) as e:
                return None, clean(surface.reason(e))
        self.asked.emit(job)

    def after(self, answer):
        """The platform has answered, or can't be reached."""
        self.sending = False
        self.sides.setEnabled(True)
        self.top.setEnabled(True)
        _, problem = answer
        self.fill()
        if problem and self.draft.state == "draft":
            self.note.addWidget(ui.Card(label("It was not sent", "heading"), label(problem, "muted"), warm=.10))
        self.view.verticalScrollBar().setValue(0)

    def settle(self, arrived):
        try:
            drafts.settle(self.folder, self.draft, arrived)
        except OSError as e:
            ui.tell(self, "This was not saved", clean(surface.reason(e)))
        self.fill()
