"""Printers and scanners. CUPS prints; most printers of the last ten years need no driver."""
import pathlib

from system import as_admin, has, open_app, open_module, run
from widgets import Page, Row, Switch, button


AVAHI = pathlib.Path("/etc/systemd/system/multi-user.target.wants/avahi-daemon.service")   # there while the search is on


def printers():
    default = run("lpstat", "-d", check=False).partition(": ")[2]
    return [(name, name == default) for name in run("lpstat", "-e", check=False).split()]


def looking():
    # systemctl would say "masked" in security mode, whatever comes back after it.
    return AVAHI.is_symlink()


class Printers(Page):
    name, title, icon = "printers", "Printers and scanners", "printer-symbolic"
    also = ("printer", "scanner")
    note = "Printers connected by cable or over the network."
    words = "print scan paper cups"
    more = (("kcm_printer_manager", "Printer options and queue"),)

    def build(self):
        self.list = self.card()
        card = self.card()
        self.add = card.row("Add a printer", "", button("Add", lambda: self.do(lambda: open_module("kcm_printer_manager"))), words="new install")
        self.look = card.row("Look for printers on the network", "Finds printers and scanners by themselves. While it is on, "
                             "other devices on the network can see this computer's name.", Switch(), words="discover wifi airprint avahi mdns")
        self.look.control.chosen.connect(lambda on: self.do(lambda: as_admin("discovery", "on" if on else "off")))
        self.scan = card.row("Scan a page", "", button("Open", lambda: self.do(lambda: open_app("skanpage"))), words="scanner copy")
        self.shown = None

    def load(self):
        return {"printers": printers(), "look": looking(), "scan": has("skanpage")}

    def show_state(self, state):
        self.look.control.show_value(state["look"])
        self.add.set_note("" if state["look"] else "For a printer on the network, turn on the switch below first.")
        self.scan.set_available(state["scan"])
        if state["printers"] != self.shown:
            self.shown = state["printers"]
            self.list.replace_rows([self.printer_row(*each) for each in self.shown] or
                                   [Row("No printer yet", "A printer with a cable appears by itself. For one on the network, let Valcon look for it.")])

    def printer_row(self, name, default):
        row = Row(name.replace("_", " "), "Used unless you choose another" if default else "", icon="printer")
        if not default:
            row.line.addWidget(button("Use by default", lambda: self.do(lambda: run("lpoptions", "-d", name))))
        row.line.addWidget(button("Test page", lambda: self.do(lambda: run("lp", "-d", name, "/usr/share/cups/data/default-testpage.pdf", timeout=30))))
        return row
