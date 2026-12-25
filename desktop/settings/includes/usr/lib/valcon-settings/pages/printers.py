"""Printers and scanners. CUPS prints; most printers of the last ten years need no driver."""
import re

from PySide6.QtWidgets import QInputDialog

from system import Failed, NoAnswer, as_admin, has, open_app, run
from widgets import Page, Row, Switch, button

ASKED = ("job-id", "job-name", "job-state", "job-printer-uri", "job-state-reasons")
SILENT = "It doesn't answer. Is it on, and in the same network?"
# What a printer reports, the worst first. It adds -error, -warning or -report, or nothing.
TROUBLES = (("media-empty|media-needed", "Out of paper."), ("media-jam", "Paper is stuck in it."), ("cover-open|door-open|interlock-open", "A cover is open."),
            ("input-tray-missing", "The paper tray is missing."), ("output-area-full|output-tray-missing", "The tray for printed pages is full or missing."),
            ("toner-empty|marker-supply-empty", "Out of ink or toner."), ("offline|connecting-to-device|timed-out|shutdown", SILENT),
            ("cups-missing-filter|cups-insecure-filter", "Its driver is missing or damaged. Remove the printer and add it again."),
            ("cups-pki-.*", "It does not prove who it is any more. If it was reset or replaced, remove it and add it again."),
            ("toner-low|marker-supply-low", "Ink or toner is running low."), ("media-low", "Paper is running low."))
STOPPED = 5


def trouble(state, message, reasons):
    """What keeps a printer from printing, in words for its owner, or nothing."""
    plain = [re.sub("-(error|warning|report)$", "", reason) for reason in ([reasons] if isinstance(reasons, str) else reasons)]
    for pattern, words in TROUBLES:
        if any(re.fullmatch(pattern, reason) for reason in plain):
            return words
    if re.search("may not exist|unavailable|not responding|unreachable|[Uu]nable to (connect|locate|resolve)|not connected", message):
        return SILENT
    return "Stopped after a fault." if state == STOPPED else ""


def printing():
    """({printer: what CUPS knows about it}, [page of mine that waits], {printers that refused my last page})."""
    import cups
    try:
        server = cups.Connection()
        known = server.getPrinters()
        for name, here in known.items():
            here |= server.getPrinterAttributes(name, requested_attributes=["printer-is-temporary"])
        waiting = server.getJobs(my_jobs=True, requested_attributes=list(ASKED))
        done = server.getJobs("completed", my_jobs=True, limit=20, requested_attributes=list(ASKED))
    except (RuntimeError, cups.IPPError) as problem:
        raise Failed("The printing service does not answer.") from problem

    def printer(job):
        return job["job-printer-uri"].rpartition("/")[2]
    last = {}
    for number in sorted(done):
        last[printer(done[number])] = done[number]
    refused = {name for name, job in last.items() if job["job-state"] == cups.IPP_JOB_ABORTED or "canceled-at-device" in job["job-state-reasons"]}
    return known, [(number, job.get("job-name") or "Untitled", printer(job), job["job-state"] == cups.IPP_JOB_PROCESSING)
                   for number, job in sorted(waiting.items())], refused


def printers():
    default = run("lpstat", "-d", check=False).partition(": ")[2]
    names = run("lpstat", "-e", check=False).split()
    known, waiting, refused = printing()
    found = []
    for name in names:
        here = known.get(name, {})
        problem = trouble(here.get("printer-state"), here.get("printer-state-message", ""), here.get("printer-state-reasons", ()))
        found.append({"name": name, "words": here.get("printer-info") or name.replace("_", " "), "default": name == default,
                      # CUPS forgets a printer that it only found on the network. A queue of its own stays.
                      "stays": bool(here) and not here.get("printer-is-temporary"), "used": bool(here), "stopped": here.get("printer-state") == STOPPED,
                      "trouble": problem or ("It refused the last pages." if name in refused else "")})
    return found, waiting


def looking():
    return run("systemctl", "is-enabled", "avahi-daemon.service", check=False) == "enabled"


def closed():
    """Security mode takes printing away."""
    return run("systemctl", "is-enabled", "cups.socket", check=False).startswith("masked")


def stop_looking(found):
    """Turn the search off, but keep the printers that are in use. Of many in an office, only those."""
    return as_admin("discovery", "off", *(each["name"] for each in found if not each["stays"] and (each["used"] or each["default"] or len(found) == 1)))


def add_by_address(address):
    """Set up the printer at an address, the way that every printer of the last ten years understands."""
    host = re.sub("^[a-z]+://", "", address.strip()).split("/")[0]
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*(:\d{1,5})?", host, re.ASCII):
        raise Failed("That is not an address. It looks like 192.168.1.20 and stands in the network menu of the printer.")
    for uri in (f"ipp://{host}/ipp/print", f"ipps://{host}/ipp/print"):
        try:
            said = run("ipptool", "-T", "6", "-tv", uri, "get-printer-attributes.test", check=False, timeout=25)
        except NoAnswer:
            continue
        if model := re.search(r"printer-make-and-model \(\w+\) = (.+)", said):
            as_admin("printer", "add", re.sub(r"[^A-Za-z0-9.-]+", "_", model[1]).strip("_-.")[:60] or "Printer", uri)
            return "It is in the list above now."
    raise Failed(f"No printer answers at {host}. Is it on, and in the same network? One from before 2010 or so needs its own driver: "
                 "use \"Older printers and options\".")


class Printers(Page):
    name, title, icon = "printers", "Printers and scanners", "printer-symbolic"
    also = ("printer", "scanner")
    note = "Printers connected by cable or over the network."
    words = "print scan paper cups"

    def build(self):
        self.list = self.card()
        self.queue = self.card("Waiting to be printed")
        card = self.card()
        self.look = card.row("Look for printers on the network", "Finds printers and scanners by themselves. While it is on, "
                             "other devices on the network can see this computer's name.", Switch(), words="discover wifi airprint avahi mdns add new")
        self.look.control.chosen.connect(self.turn_look)
        self.add = card.row("Add a printer by its address", "For a printer on the network that is not found by itself. Its own menu shows the address.",
                            button("Add", self.ask_address), words="new install ip network")
        self.old = card.row("Older printers and options", "Printers that need their own driver, paper trays and other options.",
                            button("Open", lambda: self.do(lambda: open_app("system-config-printer"))), words="add new install driver ppd tray duplex queue")
        self.scan = card.row("Scan a page", "", button("Open", lambda: self.do(lambda: open_app("skanpage"))), words="scanner copy")
        self.shown = self.waiting = None
        self.found = []

    def load(self):
        state = {"closed": closed(), "printers": [], "waiting": [], "look": looking(), "scan": has("skanpage"), "old": has("system-config-printer")}
        if not state["closed"]:
            state["printers"], state["waiting"] = printers()
        return state

    def show_state(self, state):
        self.look.control.show_value(state["look"])
        self.scan.set_available(state["scan"])
        self.old.set_available(state["old"])
        self.found = state["printers"]
        if (state["closed"], state["look"], state["printers"]) != self.shown:
            self.shown = state["closed"], state["look"], state["printers"]
            self.list.replace_rows([self.printer_row(each) for each in state["printers"]] or [
                Row("Printing is off", "Security mode turns it off.") if state["closed"] else
                Row("No printer yet", "A printer with a cable appears by itself. " + (
                    "One on the network can take a minute. It has to be on, and in the same network." if state["look"] else "For one on the network, let Valcon look for it."))])
        self.queue.set_available(state["waiting"])
        if state["waiting"] != self.waiting:
            self.waiting = state["waiting"]
            self.queue.replace_rows([self.page_row(*each) for each in self.waiting])

    def printer_row(self, each):
        name = each["name"]
        row = Row(each["words"], each["trouble"] or ("Used unless you choose another" if each["default"] else ""), icon="printer")
        if each["stopped"]:
            row.line.addWidget(button("Start again", lambda: self.do(lambda: as_admin("printer", "resume", name))))
        if not each["default"]:
            row.line.addWidget(button("Use by default", lambda: self.do(lambda: run("lpoptions", "-d", name))))
        row.line.addWidget(button("Test page", lambda: self.do(
            lambda: run("lp", "-d", name, "-t", "Test page", "/usr/share/cups/data/default-testpage.pdf", timeout=30))))
        if each["stays"]:
            row.line.addWidget(button("Remove", lambda: self.remove(name, each["words"])))
        return row

    def page_row(self, number, title, printer, now):
        row = Row(title, printer.replace("_", " ") + (", printing now" if now else ""), icon="file-text")
        row.line.addWidget(button("Cancel", lambda: self.do(lambda: run("cancel", number))))
        return row

    def turn_look(self, on):
        found = self.found
        self.do(lambda: as_admin("discovery", "on") if on else stop_looking(found), then=self.say)

    def ask_address(self):
        address, yes = QInputDialog.getText(self, "Add a printer", "Address of the printer, such as 192.168.1.20:")
        if yes and address.strip():
            self.mend(lambda: add_by_address(address), self.add, "Asking the printer. This can take half a minute.")

    def remove(self, name, words):
        if self.sure(f"Remove {words}?", "Pages that wait for it are not printed.", "Remove"):
            self.do(lambda: as_admin("printer", "remove", name))
