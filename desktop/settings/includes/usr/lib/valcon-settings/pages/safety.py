"""How safe this computer is, on one page: what protects it, what is missing, and where to change it."""
import configparser
import datetime
import os
import pathlib
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

from pages.about import first
from pages.security import firewall, lock_after, ports, strict
from pages.updates import by_itself, checked, live, restart, waiting
from system import as_root, has, read_bool, run
from widgets import Page, Row, Switch, button

EFI = pathlib.Path("/sys/firmware/efi")
SECURE = EFI / "efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
WEAKNESSES = pathlib.Path("/sys/devices/system/cpu/vulnerabilities")
SHIPPED_KEY = "/etc/valcon-disk/key"     # a ready-made machine without encryption: its key lies beside the lock
LOGIN = (pathlib.Path("/usr/lib/sddm/sddm.conf.d"), pathlib.Path("/etc/sddm.conf.d"), pathlib.Path("/etc/sddm.conf"))
LOCKER = "/usr/lib/valcon-settings/start-lock"
LOCKED = pathlib.Path("/etc/valcon-start/lock")
OLD = 14    # days without a look for updates
GOOD, INFO, CARE = "shield-check", "info-circle", "alert-triangle"


# Each check returns (GOOD, INFO or CARE, what to say, the page that changes it or None).

def disk():
    if live():
        return INFO, "Valcon runs from a stick, and the stick is not encrypted. USB Storage, in the Start menu, keeps your files on it encrypted.", None
    source = run("findmnt", "-nvro", "SOURCE", "/", check=False)
    kinds = run("lsblk", "-nrso", "TYPE", source, check=False).split() if source.startswith("/dev/") else []
    if not kinds:
        return INFO, "This computer doesn't tell whether its disk is encrypted.", None
    if "crypt" in kinds and not os.path.exists(SHIPPED_KEY):
        return GOOD, "Encrypted. Without your password nobody can read this disk.", None
    # The owner's own choice, so it is said and not warned about.
    return INFO, "Not encrypted. Whoever has this disk can read everything on it. Encryption is chosen while setting up Valcon.", None


def virtual():
    return run("systemd-detect-virt", "--vm", check=False).strip() not in ("", "none")


def secure_boot():
    machine = virtual()
    if not EFI.is_dir():
        return INFO, "This virtual machine starts without Secure Boot." if machine else "This computer starts in the old way (BIOS), which has no Secure Boot.", None
    try:
        on = SECURE.read_bytes()[-1:] == b"\1"
    except OSError:
        on = False
    if on:
        return GOOD, "On. Only a signed boot loader and a signed kernel can start.", None
    return INFO if machine else CARE, "Off. Other software could start before Valcon. Turn it on in the setup of the computer, often with F2 or Del while it starts.", None


def wall():
    if not firewall():
        return CARE, "Off. Other computers can reach every program that listens on this one.", "security"
    there = ports()
    if there:
        return INFO, f"On, with openings for {', '.join(there[:5])}{' and more' if len(there) > 5 else ''}. Close what you don't use any more.", "security"
    return GOOD, "On. Other computers can't connect to this one.", None


def updates():
    if live():
        return INFO, "Valcon runs from a stick, which stays as it is. Use a new image now and then.", None
    when = checked()
    safety = sum(security for _name, _version, security in waiting())
    if safety:
        return CARE, f"{'One update closes' if safety == 1 else f'{safety} updates close'} a security hole and {'waits' if safety == 1 else 'wait'} to be installed.", "updates"
    if restart():
        return CARE, "Installed, but an update takes effect only after a restart.", "updates"
    if not when or datetime.datetime.now() - when > datetime.timedelta(days=OLD):
        return CARE, "Valcon has not looked for updates for a while. Connect to the internet and check now.", "updates"
    if not by_itself():
        return CARE, "Nothing is missing now, but security updates don't install by themselves.", "updates"
    return GOOD, "Nothing is missing, and security updates install by themselves.", None


def without_password():
    """Whether the login screen lets somebody in without a password."""
    file = configparser.RawConfigParser(strict=False, interpolation=None)
    for place in LOGIN:
        try:
            file.read(sorted(place.glob("*.conf")) if place.is_dir() else place)
        except (OSError, configparser.Error, UnicodeDecodeError):
            continue
    return bool(file.get("Autologin", "User", fallback=""))


def lock():
    if without_password() and not live():
        return CARE, "Valcon opens your account at the start without asking for a password.", None
    minutes = lock_after()
    if not minutes:
        return CARE, "The screen never locks by itself.", "security"
    if not read_bool("kscreenlockerrc", "Daemon", "LockOnResume", default=True):
        return CARE, "After sleep the computer opens without your password.", "security"
    if minutes > 15:
        return INFO, f"The screen locks after {minutes} minutes. A shorter time is safer where other people are.", "security"
    return GOOD, f"The screen locks after {minutes} minute{'s' * (minutes > 1)}, and after sleep.", None


def named(file):
    """spec_store_bypass as people read it."""
    return " ".join(word.upper() if len(word) < 4 else word.capitalize() for word in file.split("_"))


def weaknesses(folder=WEAKNESSES, options=pathlib.Path("/proc/cmdline")):
    """Known faults of processors, such as Spectre, and whether the kernel keeps programs from using them."""
    found = {path.name: first(path) for path in sorted(folder.glob("*"))}
    if not found:
        return INFO, "This processor doesn't tell which known weaknesses it has.", None
    if re.search(r"(^|\s)mitigations=off(\s|$)", first(options)):
        return CARE, "The protection against weaknesses of the processor was turned off with a start option (mitigations=off).", None
    outdated = found.pop("old_microcode", "").startswith("Vulnerable")
    open_ones = [named(name) for name, state in found.items() if state.startswith("Vulnerable")]
    closed = sum(state.startswith("Mitigation") for state in found.values())
    if (open_ones or outdated) and virtual():
        return INFO, "This is a virtual machine. How well the processor is protected depends on the updates of the computer that runs it.", None
    if open_ones:
        return CARE, f"Not protected against {', '.join(open_ones[:4])}{' and more' if len(open_ones) > 4 else ''}. " \
                     "Install all updates, also those of the computer's maker.", "updates"
    if outdated:
        return CARE, "The processor runs with old microcode, so newer faults may be open. Install all updates, also those of the computer's maker.", "updates"
    return GOOD, f"This processor has {closed} known weakness{'es' * (closed != 1)}, and Valcon keeps programs from using {'them' if closed != 1 else 'it'}." if closed else \
        "This processor has none of the known weaknesses.", None


def borders():
    """AppArmor. Debian loads its rules on installed systems only."""
    if live():
        return None
    on = first("/sys/module/apparmor/parameters/enabled") == "Y" and run("systemctl", "is-active", "apparmor.service", check=False) == "active"
    return (GOOD, "On. AppArmor keeps a number of programs to the files that they need.", None) if on else \
        (CARE, "AppArmor is off, so no program is kept to the files that it needs.", None)


def mode():
    found = strict()
    if found is None:
        return None
    return {"on": (GOOD, "On. Every protection is as strict as it can be.", None),
            "paused": (CARE, "Paused by a start option.", "security")}.get(
                found.get("mode"), (INFO, "Off. Turn it on when you work in a network you don't trust.", "security"))


CHECKS = (("Disk", disk), ("Start of the computer", secure_boot), ("Firewall", wall), ("Security updates", updates), ("Login and screen lock", lock),
          ("Processor", weaknesses), ("Borders between programs", borders), ("Security mode", mode))


def look():
    """[(title, level, words, page)]. What can't be read is said so, and never counts as safe."""
    found = []
    for title, check in CHECKS:
        try:
            said = check()
        except Exception as why:
            said = INFO, f"This could not be checked. {why}", None
        if said:
            found.append((title, *said))
    return found


class Safety(Page):
    name, title, icon, again = "safety", "Safety check", "security-high-symbolic", 0
    also = ("check",)
    note = "What protects this computer, and what is missing."
    words = "secure boot encryption encrypted spectre meltdown vulnerabilities apparmor overview status protected audit"

    def build(self):
        self.whole = self.card().row("Looking at each protection…", "", button("Check again", self.refresh), icon="shield-lock")
        self.care, self.rest = self.card("Needs your attention"), self.card("Everything else")
        self.care.set_available(False)
        for title, _check in CHECKS:       # so that the search finds them before the first look
            self.rest.row(title)

        card = self.card("Start menu")
        self.menu = card.row("Lock the start menu", "", Switch(), words="grub boot password code bootloader kernel options console")
        self.menu.control.chosen.connect(self.turn_menu)

    def load(self):
        return {"found": look(), "menu": os.path.exists("/usr/sbin/update-grub") and not live(), "locked": LOCKED.exists()}

    def turn_menu(self, on):
        if on and not self.sure("Lock the start menu?", "Valcon makes a code of 12 digits. Whoever wants to change how this computer starts then needs it, "
                                "you too. Valcon starts as before, and going back to before an update needs no code.", "Lock"):
            return self.refresh()
        self.do(lambda: as_root(LOCKER, "on" if on else "off"), self.show_code if on else None)

    def show_code(self, code):
        """Shown once. Valcon itself keeps only a hash of it."""
        box = QMessageBox(QMessageBox.Icon.Information, self.window().windowTitle(), f"Write down this code: {' '.join(code[at:at + 4] for at in range(0, 12, 4))}", parent=self)
        box.setInformativeText("It is not shown again. The start menu asks for a name and a password: the name is 1, the password is the code, "
                               "without spaces. If you lose it, turn the lock off and on again here.")
        box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.exec()

    def show_state(self, state):
        found = state["found"]
        self.menu.set_available(state["menu"])
        self.menu.control.show_value(state["locked"])
        self.menu.set_note("Changing how this computer starts needs your code. Someone who can start it from a USB stick gets around that: "
                           "close that way with a password in the setup of the computer." if state["locked"] else
                           "Anyone at this computer can change how it starts. With the lock that needs a code.")
        care = [each for each in found if each[1] == CARE]
        self.whole.title.setText("Nothing needs your attention" if not care else "One thing needs your attention" if len(care) == 1 else
                                 f"{len(care)} things need your attention")
        self.whole.set_note(f"Checked at {datetime.datetime.now():%H:%M}. No check proves that a computer is safe. It shows what is known to be missing.")
        self.care.set_available(care)
        for card, rows in ((self.care, care), (self.rest, [each for each in found if each[1] != CARE])):
            card.replace_rows([Row(title, words, button("Open", lambda page=page: self.window_.open(page)) if page else None, icon=level)
                               for title, level, words, page in rows])
