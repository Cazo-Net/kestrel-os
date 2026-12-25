"""Printers and scanners. CUPS prints; most printers of the last ten years need no driver."""
import pathlib
import re

from PySide6.QtWidgets import QInputDialog

from printing import REFUSED, STOPPED, look, trouble
from system import Failed, NoAnswer, as_admin, has, open_app, run
from widgets import Choice, Page, Row, Switch, button

READABLE = {"ara": "Arabic", "chi-sim": "Chinese, simplified", "chi-tra": "Chinese, traditional", "nld": "Dutch", "fra": "French", "deu": "German", "hin": "Hindi",
            "ind": "Indonesian", "ita": "Italian", "jpn": "Japanese", "kor": "Korean", "msa": "Malay", "pol": "Polish", "por": "Portuguese", "rus": "Russian",
            "spa": "Spanish", "tur": "Turkish", "ukr": "Ukrainian"}
AVAHI = pathlib.Path("/etc/systemd/system/multi-user.target.wants/avahi-daemon.service")   # there while the search is on


def printers():
    default = run("lpstat", "-d", check=False).partition(": ")[2]
    names = run("lpstat", "-e", check=False).split()
    known, waiting, refused = look()
    found = []
    for name in names:
        here = known.get(name, {})
        problem = trouble(here.get("printer-state"), here.get("printer-state-message", ""), here.get("printer-state-reasons", ()))
        found.append({"name": name, "words": here.get("printer-info") or name.replace("_", " "), "default": name == default,
                      # CUPS forgets a printer that it only found on the network. A queue of its own stays.
                      "stays": bool(here) and not here.get("printer-is-temporary"), "used": bool(here), "stopped": here.get("printer-state") == STOPPED,
                      "trouble": problem or (REFUSED if name in refused else "")})
    return found, waiting


def looking():
    # systemctl would say "masked" in security mode, whatever comes back after it.
    return AVAHI.is_symlink()


def read_already():
    """The languages whose text can be recognized in scans."""
    return {path.stem.replace("_", "-") for path in pathlib.Path("/usr/share/tesseract-ocr").glob("*/tessdata/*.traineddata")}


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
        self.reading = card.row("Recognize text in scans", "", Choice(), words="ocr tesseract language arabic german scanner")
        self.reading.control.chosen.connect(self.add_reading)
        self.shown = self.waiting = self.reads = None
        self.found = []

    def load(self):
        state = {"closed": closed(), "printers": [], "waiting": [], "look": looking(), "scan": has("skanpage"), "old": has("system-config-printer"),
                 "reads": read_already(), "scanner": any(file.stat().st_size for file in pathlib.Path("/etc/sane.d/airscan.d").glob("valcon-*.conf"))}
        if not state["closed"]:
            state["printers"], state["waiting"] = printers()
        return state

    def show_state(self, state):
        self.look.control.show_value(state["look"])
        self.scan.set_available(state["scan"])
        self.old.set_available(state["old"])
        self.scan.set_note("" if state["look"] or state["scanner"] else "For a scanner on the network, turn on the search for printers above.")
        self.found = state["printers"]
        self.reading.set_available(state["scan"] and "eng" in state["reads"])
        self.reading.control.set_options([("", "Add a language"), *((code, name) for code, name in READABLE.items() if code not in state["reads"])])
        self.reading.control.show_value("")
        if state["reads"] != self.reads:
            self.reads = state["reads"]
            self.reading.set_note("In " + ", ".join(["English", *(name for code, name in READABLE.items() if code in state["reads"])]) +
                                  ". Choose the language when you save a scan as a PDF.")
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

    def add_reading(self, code):
        if code:
            self.mend(lambda: as_admin("reading", code) and "", self.reading, f"Installing {READABLE[code]}. This needs the internet.")

    def ask_address(self):
        address, yes = QInputDialog.getText(self, "Add a printer", "Address of the printer, such as 192.168.1.20:")
        if yes and address.strip():
            self.mend(lambda: add_by_address(address), self.add, "Asking the printer. This can take half a minute.")

    def remove(self, name, words):
        if self.sure(f"Remove {words}?", "Pages that wait for it are not printed.", "Remove"):
            self.do(lambda: as_admin("printer", "remove", name))
