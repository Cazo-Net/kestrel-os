"""About Valcon and this computer."""
import contextlib
import pathlib
import re
import sys

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout

import surface
from icons import BY_TITLE
from system import Failed, as_admin, open_app, run
from widgets import Page, Row, button

sys.path.append("/usr/share/valcon")     # the check of the hardware, which the installer shows too

SITE = "https://valcon.cazonet.org"
SOURCE = "https://github.com/Cazo-Net/valcon-os"

REPORT = "One text file with this computer's parts, crashes and errors. Names, addresses and clients are taken out, and nothing is sent."

FOUND = {"works": "Works", "partly": "Works partly", "fails": "Doesn't work", "unsure": "Can't tell"}
DRAWINGS = BY_TITLE | {"Sound": "volume", "Camera": "video", "Sleep": "moon", "Touchpad": "hand-finger", "Network cable": "plug-connected",
                       "Starting up": "power", "Other devices": "device-usb"}


def first(path):
    try:
        return pathlib.Path(path).read_text(errors="replace").strip("\0\n ")
    except OSError:
        return ""


def release():
    return dict(re.findall(r'^(\w+)="?([^"\n]*)', first("/etc/os-release"), re.M))


def computer():
    """[(name, value)] of this computer. Reads files only, so the page opens at once."""
    brand = " ".join(dict.fromkeys(filter(None, (first("/sys/class/dmi/id/sys_vendor"), first("/sys/class/dmi/id/product_name")))))
    processor = re.search(r"^model name\s*: (.+)", first("/proc/cpuinfo"), re.M)
    cores = len(re.findall(r"^processor\s*:", first("/proc/cpuinfo"), re.M))
    memory = re.search(r"MemTotal:\s+(\d+)", first("/proc/meminfo"))
    graphics = [line.split(": ", 1)[1] for line in run("lspci", check=False).splitlines() if re.search("VGA|3D|Display", line.split(": ")[0])]
    up = int(float(first("/proc/uptime").split()[0]))
    secure = pathlib.Path("/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c")
    if not pathlib.Path("/sys/firmware/efi").is_dir():
        start = "BIOS"
    else:
        start = "UEFI, Secure Boot " + ("on" if secure.exists() and secure.read_bytes()[-1:] == b"\1" else "off")
    return [("Computer", brand), ("Processor", f"{processor[1]}, {cores} threads" if processor else ""),
            ("Memory", f"{int(memory[1]) / 2**20:.1f} GB" if memory else ""), ("Graphics", "\n".join(graphics)),
            ("Firmware", start), ("Running for", f"{up // 86400} days {up % 86400 // 3600} h" if up > 86400 else f"{up // 3600} h {up % 3600 // 60} min")]


def system():
    plasma = re.search(r"^X-KDE-PluginInfo-Version=(\S+)", first("/usr/share/wayland-sessions/plasma.desktop"), re.M)
    debian = first("/etc/debian_version")
    return [("Built on", f"Debian {debian}"), ("Desktop", f"KDE Plasma {plasma[1]}" if plasma else ""), ("Kernel", f"Linux {first('/proc/sys/kernel/osrelease')}")]


def works():
    """What works on this computer: a sentence, and [(part, one of FOUND, text)] with the problems first. Needs no password."""
    import hardware   # only when somebody asks, so that the window opens without it
    from pages.updates import live
    installed = not live()
    rows = hardware.check(hardware.Computer(installed=installed))
    return hardware.verdict(rows, installed), rows


class About(Page):
    name, title, icon, again = "about", "About Valcon", "help-about-symbolic", 0
    also = ("info", "hostname", "version")
    words = "name version processor memory graphics hardware model serial license cazo credits system information specs"

    def build(self):
        self.column.addWidget(self.hero())
        card = self.card("Valcon")
        self.version = {name: card.row(name) for name in ("Built on", "Desktop", "Kernel")}
        card.row("Website", SITE.removeprefix("https://"), button("Open", lambda: self.visit(SITE)))
        card.row("Source code and problems", SOURCE.removeprefix("https://"), button("Open", lambda: self.visit(SOURCE)), words="github bug report issue")

        card = self.card("This computer")
        self.host = card.row("Name", "Type a new one and press Enter. Other devices on the network may see it.", QLineEdit(), words="hostname rename computer")
        self.host.control.setMinimumWidth(220)
        self.host.control.setMaxLength(63)
        self.host.control.returnPressed.connect(self.rename)
        self.parts = {name: card.row(name) for name in ("Computer", "Processor", "Memory", "Graphics", "Firmware", "Running for")}
        self.facts = []
        card.row("Copy these details", "To send them to someone who helps you.", button("Copy", self.copy), words="support clipboard")
        card.row("Every part of this computer", "Disks, memory, USB, graphics, sound and network, in full.",
                 button("Open", lambda: self.do(lambda: open_app("kinfocenter"))), words="hardware usb pci devices details info center device manager")
        self.check = card.row("Check this computer's parts", "What works with Valcon and what doesn't. Nothing is changed or sent.",
                              button("Check", self.check_parts), words="hardware test driver wifi sound camera bluetooth touchpad compatible")
        self.checked = self.card("What works")

        card = self.card("Something is wrong?")
        self.report = card.row("Problem report", REPORT, button("Make a report", self.make_report), words="bug crash error log support help diagnose")

        card = self.card("License and credits")
        card.row("Free software", "Valcon's own code is under the GNU General Public License, version 3. You may use, study, share and change it. "
                 "It comes without any warranty. Copyright 2026 CAZO NET.",
                 button("Read", lambda: self.do(lambda: open_app("kioclient", "exec", "/usr/share/common-licenses/GPL-3"))), words="gpl open source")
        card.row("Built from the work of others", "Debian, the Linux kernel, KDE Plasma, Qt, Firefox and many more projects. Each keeps its own license, in "
                 "/usr/share/doc.", button("Show", lambda: self.do(lambda: open_app("valcon-files", "/usr/share/doc"))), words="credits thanks licenses")

    def hero(self):
        names = release()
        large = surface.Hero("glide", 232)
        inside = QVBoxLayout(large)
        inside.setContentsMargins(36, 30, 36, 28)
        inside.setSpacing(0)
        inside.addWidget(surface.Tag(f"Version {names.get('VERSION', '')}".strip()))
        inside.addSpacing(10)
        for label in (surface.words(names.get("NAME", "Valcon OS"), 2.45, 650, "loud"),
                      surface.words("For gaming and authorized security testing", 1.05, tone="soft"), surface.words("Made by CAZO NET", .9, tone="quiet")):
            label.setMaximumWidth(400)
            inside.addWidget(label)
            inside.addSpacing(4)
        inside.addStretch(1)
        inside.addSpacing(12)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addWidget(surface.Button("Copy the details", self.copy, main=True))
        buttons.addWidget(surface.Button("Open the website", lambda: self.visit(SITE)))
        buttons.addStretch(1)
        inside.addLayout(buttons)
        return large

    def visit(self, address):
        self.do(lambda: open_app("kioclient", "exec", address))

    def load(self):
        return first("/etc/hostname"), system(), computer()

    def show_state(self, state):
        host, mine, facts = state
        self.facts = [("System", release().get("PRETTY_NAME", "")), *mine, *facts]
        if not self.host.control.hasFocus():
            self.host.control.setText(host)
        for rows, pairs in ((self.version, mine), (self.parts, facts)):
            for name, value in pairs:
                rows[name].set_note(value)
                rows[name].set_available(value)

    def rename(self):
        name = self.host.control.text().strip().lower()

        def change():
            if not re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?", name):
                raise Failed("Use letters, digits and hyphens, with a letter or digit at both ends.")
            as_admin("name", name)
        self.host.control.clearFocus()
        self.do(change)

    def check_parts(self):
        def done(result):
            said, rows = result
            self.check.control.setEnabled(True)
            self.check.set_note(f"{said}. Nothing was changed or sent.")
            self.checked.replace_rows([Row(name, note, surface.words(FOUND[state], .92, 600, "loud" if state in ("fails", "partly") else "quiet"),
                                           icon=DRAWINGS.get(name, "database" if name.startswith("Disk") else "info-circle")) for name, state, note in rows])
        self.check.control.setEnabled(False)
        self.check.set_note("Looking at every part. This can take a moment.")
        self.do(works, done)

    def make_report(self):
        def make():
            import report   # it needs other pages, which need this one
            try:
                path = report.write()
            except Failed as why:
                return str(why)
            with contextlib.suppress(Failed):       # it is saved, so tell where, even if nothing can show it
                open_app("kioclient", "exec", str(path))
            return f"Saved as {path.name} in {path.parent.name}. Read it, add what happened, and send it to who helps you."

        def made(said):
            self.report.control.setEnabled(True)
            self.report.set_note(said)
        self.report.control.setEnabled(False)
        self.report.set_note("Looking for crashes and errors. This can take a minute.")
        self.do(make, made)

    def copy(self):
        QGuiApplication.clipboard().setText("\n".join(f"{name}: {value}" for name, value in self.facts if value))
