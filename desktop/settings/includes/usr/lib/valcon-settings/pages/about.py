"""About Valcon and this computer."""
import pathlib
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from system import Failed, has, open_app, run
from widgets import Page, button, scaled, text

SITE = "https://valcon.cazonet.org"
SOURCE = "https://github.com/Cazo-Net/valcon-os"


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
    plasma = re.search(r"[\d.]+", run("plasmashell", "--version", check=False)) if has("plasmashell") else None
    debian = first("/etc/debian_version")
    return [("Built on", f"Debian {debian}"), ("Desktop", f"KDE Plasma {plasma[0]}" if plasma else ""), ("Kernel", f"Linux {first('/proc/sys/kernel/osrelease')}")]


class About(Page):
    name, title, icon, again = "about", "About Valcon", "help-about-symbolic", 0
    also = ("info", "hostname", "version")
    words = "name version processor memory graphics hardware model serial license cazo credits"

    def build(self):
        names = release()
        head = QHBoxLayout()
        head.setSpacing(20)
        picture = QLabel()
        picture.setPixmap(QIcon.fromTheme("valcon").pixmap(96, 96))
        lines = QVBoxLayout()
        lines.setSpacing(4)
        lines.addWidget(scaled(text(names.get("NAME", "Valcon OS")), 1.7, 600))
        lines.addWidget(text(f"Version {names.get('VERSION', '')}" + (f", {names['VARIANT'].lower()}" if names.get("VARIANT") else "")))
        lines.addWidget(text("A desktop for authorized security testing. Made by CAZO NET.", quiet=True))
        head.addWidget(picture, 0, Qt.AlignmentFlag.AlignTop)
        head.addLayout(lines, 1)
        self.column.addLayout(head)

        card = self.card("Valcon")
        self.version = {name: card.row(name) for name in ("Built on", "Desktop", "Kernel")}
        card.row("Updates", "", button("Open", lambda: self.window_.open("updates")))
        card.row("Website", SITE.removeprefix("https://"), button("Open", lambda: self.visit(SITE)))
        card.row("Source code and problems", SOURCE.removeprefix("https://"), button("Open", lambda: self.visit(SOURCE)), words="github bug report issue")

        card = self.card("This computer")
        self.host = card.row("Name", "Other devices on the network may see it.", QLineEdit(), words="hostname rename")
        self.host.control.setMinimumWidth(220)
        self.host.control.setMaxLength(63)
        self.host.control.returnPressed.connect(self.rename)
        self.parts = {name: card.row(name) for name in ("Computer", "Processor", "Memory", "Graphics", "Firmware", "Running for")}
        self.facts = []
        card.row("Copy these details", "To send them to someone who helps you.", button("Copy", self.copy), words="support clipboard")
        card.row("Every part of this computer", "Disks, memory, USB, graphics, sound and network, in full.",
                 button("Open", lambda: self.do(lambda: open_app("kinfocenter"))), words="hardware usb pci devices details info center")
        card.row("Energy", "Battery and power use.", button("Open", lambda: self.window_.open("energy")))

        card = self.card("License and credits")
        card.row("Free software", "Valcon's own code is under the GNU General Public License, version 3. You may use, study, share and change it. "
                 "It comes without any warranty. Copyright 2026 CAZO NET.",
                 button("Read", lambda: self.do(lambda: open_app("kioclient", "exec", "/usr/share/common-licenses/GPL-3"))), words="gpl open source")
        card.row("Built from the work of others", "Debian, the Linux kernel, KDE Plasma, Qt, Firefox and many more projects. Each keeps its own license, in "
                 "/usr/share/doc.", button("Show", lambda: self.do(lambda: open_app("dolphin", "/usr/share/doc"))), words="credits thanks licenses")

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
            run("hostnamectl", "set-hostname", name, timeout=120)
        self.host.control.clearFocus()
        self.do(change)

    def copy(self):
        QGuiApplication.clipboard().setText("\n".join(f"{name}: {value}" for name, value in self.facts if value))
