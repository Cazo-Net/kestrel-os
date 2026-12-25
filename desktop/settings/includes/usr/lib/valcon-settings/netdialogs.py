"""The small windows of the page Internet: networks with a user name, a company's VPN, the proxy, a fixed address, a network's code."""
import ctypes
import ipaddress
import pathlib
import re

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QLineEdit, QVBoxLayout, QWidget

import company
from system import Failed
from widgets import Choice, button, text


class Form(QDialog):
    """Questions below each other, and a button that works once they are answered."""

    def __init__(self, page, title, yes):
        super().__init__(page)
        self.setWindowTitle(title)
        self.setFixedWidth(500)
        self.box = QVBoxLayout(self)
        self.asked = {}
        self.build()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.go = buttons.addButton(yes, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.box.addStretch(1)   # KWin does not always let an open window become smaller
        self.box.addWidget(buttons)
        self.look()

    def ask(self, question, field, explain=""):
        """A question with its field. Both hide together."""
        parts = [text(question), field] + ([text(explain, quiet=True)] if explain else [])
        for part in parts:
            self.box.addWidget(part)
        field.setAccessibleName(question)
        if isinstance(field, QLineEdit):
            field.textChanged.connect(self.look)
        else:
            field.chosen.connect(self.look)
            field.setMaximumWidth(self.width())
        self.asked[field] = parts
        return field

    def show_only(self, field, on):
        for part in self.asked[field]:
            part.setVisible(on)

    def secret(self, question):
        field = QLineEdit()
        field.setEchoMode(QLineEdit.EchoMode.Password)
        self.ask(question, field)
        show = QCheckBox("Show the password")
        show.toggled.connect(lambda on: field.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        self.box.addWidget(show)
        return field

    def fit(self):
        """As high as what shows. Qt leaves out the lines that a long text wraps into."""
        self.box.invalidate()
        self.setFixedHeight(self.box.totalHeightForWidth(self.width()))

    def build(self):
        raise NotImplementedError

    def look(self, *_):
        """Show what fits the answers so far."""


class CompanyNetwork(Form):
    """Wi-Fi, or a cable when there is no name, with a user name and a password."""

    def __init__(self, page, network):
        self.network, self.known, self.key, self.guess = network, {}, "", ""
        super().__init__(page, "Connect to a network with a user name", "Connect")

    def build(self):
        self.box.addWidget(text(f"{self.network or 'This network'} wants a user name. If your university or company has a file for it, start with "
                                "that. For eduroam it is at cat.eduroam.org: choose Linux."))
        self.box.addWidget(button("Use a file…", self.take_file))
        self.found = text(quiet=True)
        self.found.hide()
        self.box.addWidget(self.found)
        self.user = self.ask("User name", QLineEdit())
        self.user.setPlaceholderText("anna@university.edu")
        self.way = self.ask("Way to sign in", Choice((("peap ttls mschapv2", "Password (most networks)"), ("ttls pap", "Password, TTLS with PAP"),
                                                      ("tls", "Personal certificate (.p12)"))))
        self.password = self.secret("Password")
        self.check = self.ask("How the network proves that it is the real one", Choice((
            ("system", "A well-known certificate"), ("file", "A certificate file that I have"), ("none", "Not at all: anyone could take the password"))))
        self.server = self.ask("Name of its server", QLineEdit(), "Your university or company can tell you. Often it ends like your user name.")
        self.warning = text("Without a check, someone nearby can put up a network with the same name and get your password. Use this only if nobody "
                            "can give you the certificate or the server's name.")
        self.box.addWidget(self.warning)

    def take_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "File for the network", "", "Files for Wi-Fi (*.eap-config *.py *.pem *.crt *.cer *.der *.p12 *.pfx);;All files (*)")
        if path:
            self.use(path)

    def use(self, path):
        said = ""
        if path.lower().endswith((".p12", ".pfx")):
            self.key = path
            self.way.show_value("tls")
            if self.known.get("servers"):   # the profile still says how to recognize the network
                self.known |= {"method": "tls", "inner": ""}
            said = f"Personal certificate: {pathlib.Path(path).name}"
        else:
            try:
                self.known = company.read(path)
            except (company.Unknown, OSError) as why:
                said = str(why)
            else:
                self.check.show_value("file")
                if servers := self.known.get("servers"):
                    said = f"For {self.known['from'] or 'this network'}. Its server has to be {', '.join(servers)}."
                else:
                    said = f"Certificate: {pathlib.Path(path).name}"
                if self.known.get("realm") and not self.user.text():
                    self.user.setPlaceholderText(f"your name@{self.known['realm']}")
        self.found.setText(said)
        self.found.show()
        self.look()

    def look(self, *_):
        whole = bool(self.known.get("servers"))     # the file says everything but who you are
        # People rarely know the server's name, and most often it ends like this.
        realm = self.user.text().rpartition("@")[2].strip() if "@" in self.user.text() else ""
        if realm != self.guess and self.server.text() == self.guess:
            self.guess = realm
            self.server.setText(realm)
        check = self.check.value()
        self.show_only(self.way, not whole)
        self.show_only(self.check, not whole)
        self.show_only(self.server, not whole and check != "none")
        self.warning.setVisible(not whole and check == "none")
        if hasattr(self, "go"):
            named = bool(company.NAME.fullmatch(self.server.text().strip()))
            safe = whole or check == "none" or named and (check == "system" or bool(self.known.get("certificate")))
            self.go.setEnabled(bool(self.user.text().strip() and self.password.text()) and safe and (self.way.value() != "tls" or bool(self.key)))
        self.fit()

    def wish(self):
        """What company.py needs to connect."""
        known, check = self.known, self.check.value()
        whole = bool(known.get("servers"))
        method, _, inner = self.way.value().rpartition(" ") if self.way.value() != "tls" else ("tls", "", "")
        return {"network": self.network, "user": self.user.text().strip(), "password": self.password.text(), "key": self.key,
                "method": known["method"] if whole else method, "inner": known["inner"] if whole else inner, "outer": known.get("outer", ""),
                "check": whole or check != "none", "certificate": known["certificate"] if whole or check == "file" else "",
                "servers": known.get("servers", []), "domain": "" if whole or check == "none" else self.server.text().strip()}


class CompanyVpn(Form):
    def __init__(self, page):
        super().__init__(page, "Add a company's VPN", "Add")

    def build(self):
        self.box.addWidget(text("Which program does your company or university name for it? Valcon connects by itself, without that program."))
        self.kind = self.ask("Kind", Choice((("file", "A file: OpenVPN (.ovpn) or WireGuard (.conf)"), *((kind, each[0]) for kind, each in company.VPNS.items()))))
        self.server = self.ask("Its address", QLineEdit())
        self.server.setPlaceholderText("vpn.company.com")
        self.user = self.ask("User name", QLineEdit())
        self.key = self.ask("Shared key", QLineEdit(), "Everyone in the company has the same one. It isn't your password.")
        self.after = text(quiet=True)
        self.box.addWidget(self.after)

    def look(self, *_):
        kind = self.kind.value()
        own = kind in ("ikev2", "l2tp")
        self.show_only(self.server, kind != "file")
        self.show_only(self.user, own)
        self.show_only(self.key, kind == "l2tp")
        self.after.setText("Valcon Privacy opens. Choose “Add a VPN” there." if kind == "file" else
                           "Valcon gets a small part for it from Debian first, and asks for your password." if own and not installed(kind) else
                           "The user name and password, or your company's sign-in page, come when you turn it on.")
        if hasattr(self, "go"):
            self.go.setText("Open" if kind == "file" else "Add")
            self.go.setEnabled(kind == "file" or bool(address(self.server.text())) and (not own or bool(self.user.text().strip()))
                               and (kind != "l2tp" or bool(self.key.text())))
        self.fit()

    def wish(self):
        server = address(self.server.text())
        return {"vpn": self.kind.value(), "server": server, "name": server.partition("/")[0], "user": self.user.text().strip(), "key": self.key.text()}


def address(typed):
    """"vpn.company.com/staff" from what somebody typed or copied, or "" when it can't be one."""
    typed = typed.strip().removeprefix("https://").rstrip("/")
    return typed if re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:\d{1,5})?(/[\w./~-]*)?", typed, re.A) else ""


def installed(kind):
    # An earlier version left out the package that signs in with a user name.
    if kind == "ikev2" and not pathlib.Path("/usr/lib/ipsec/plugins/libstrongswan-eap-mschapv2.so").exists():
        return False
    return pathlib.Path(f"/usr/lib/NetworkManager/VPN/nm-{company.VPNS[kind][1].rpartition('.')[2]}-service.name").exists()


class Proxy(Form):
    def __init__(self, page, kind, where):
        self.before = kind, where
        super().__init__(page, "Proxy", "Save")

    def build(self):
        self.box.addWidget(text("Some companies let programs onto the internet only through a computer of theirs, the proxy. Ask them for its address."))
        kind, where = self.before
        self.kind = self.ask("Use", Choice((("off", "No proxy"), ("address", "This proxy"), ("file", "A file that says which one (.pac)"))))
        self.kind.show_value(kind if kind != "other" else "off")
        self.where = self.ask("Address", QLineEdit(where))

    def look(self, *_):
        kind = self.kind.value()
        self.show_only(self.where, kind != "off")
        self.where.setPlaceholderText("proxy.company.com:8080" if kind == "address" else "http://proxy.company.com/proxy.pac")
        if hasattr(self, "go"):
            self.go.setEnabled(kind == "off" or bool(self.where.text().strip()))
        self.fit()


class Address(Form):
    """An address that the network doesn't give, for networks where somebody assigns them."""

    def __init__(self, page, fixed, now):
        self.before = fixed, now
        super().__init__(page, "Address of this computer", "Save")

    def build(self):
        fixed, now = self.before
        self.kind = self.ask("The address comes from", Choice((("auto", "The network (usual)"), ("manual", "What I type here"))))
        self.kind.show_value("manual" if fixed else "auto")
        self.own = self.ask("Address", QLineEdit(now.get("IP4.ADDRESS", "").split(",")[0]), "With the size of the network after a slash, such as 192.168.1.20/24. "
                            "For the mask 255.255.255.0 it is 24.")
        self.router = self.ask("Router", QLineEdit(now.get("IP4.GATEWAY", "")))
        self.dns = self.ask("DNS servers", QLineEdit(now.get("IP4.DNS", "")))

    def look(self, *_):
        manual = self.kind.value() == "manual"
        for field in (self.own, self.router, self.dns):
            self.show_only(field, manual)
        if hasattr(self, "go"):
            self.go.setEnabled(not manual or bool(self.own.text().strip()))
        self.fit()

    def settings(self):
        """For nmcli. Says what is wrong before anything changes."""
        if self.kind.value() == "auto":
            return "ipv4.method", "auto", "ipv4.addresses", "", "ipv4.gateway", "", "ipv4.dns", "", "ipv4.ignore-auto-dns", "no"
        typed, router = self.own.text().strip(), self.router.text().strip()
        try:
            own = ipaddress.IPv4Interface(typed)
        except ValueError:
            raise Failed(f"{typed} is not an address. It looks like 192.168.1.20/24.") from None
        if "/" not in typed:
            raise Failed(f"The size of the network is missing. Most often it is {own.ip}/24.")
        try:
            if router and ipaddress.IPv4Address(router) not in own.network:
                raise Failed(f"The router {router} is not in the network of {own}, so nothing would get through.")
            dns = [str(ipaddress.IPv4Address(each)) for each in re.split(r"[\s,;]+", self.dns.text().strip()) if each]
        except ValueError as why:
            raise Failed(f"This is not an address: {str(why).split()[0]}") from None
        return "ipv4.addresses", str(own), "ipv4.gateway", router, "ipv4.dns", ",".join(dns), "ipv4.method", "manual"


# The code that phones read to join a network

class _Code(ctypes.Structure):
    _fields_ = [("version", ctypes.c_int), ("width", ctypes.c_int), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def code(words):
    """The rows of a QR code, each a list of dark or not."""
    library = ctypes.CDLL("libqrencode.so.4")
    library.QRcode_encodeString8bit.restype = ctypes.POINTER(_Code)
    library.QRcode_free.argtypes = [ctypes.POINTER(_Code)]
    made = library.QRcode_encodeString8bit(words.encode(), 0, 1)
    if not made:
        raise Failed("This network's name or password is too long for a code.")
    size = made.contents.width
    rows = [[bool(made.contents.data[y * size + x] & 1) for x in range(size)] for y in range(size)]
    library.QRcode_free(made)
    return rows


def join_words(name, password):
    """What phones expect in the code."""
    def plain(part):
        return re.sub(r'([\\;,:"])', r"\\\1", part)
    return f"WIFI:T:WPA;S:{plain(name)};P:{plain(password)};;" if password else f"WIFI:T:nopass;S:{plain(name)};;"


class _Picture(QWidget):
    def __init__(self, rows, words):
        super().__init__()
        self.rows = rows
        self.setAccessibleName(words)
        self.setFixedSize(QSize(260, 260))

    def paintEvent(self, _event):
        painter, room = QPainter(self), len(self.rows) + 8   # phones need the white edge
        painter.fillRect(self.rect(), QColor("white"))
        painter.scale(self.width() / room, self.height() / room)
        for y, row in enumerate(self.rows):
            for x, dark in enumerate(row):
                if dark:
                    painter.fillRect(x + 4, y + 4, 1, 1, QColor("black"))


class Share(QDialog):
    def __init__(self, page, name, password):
        super().__init__(page)
        self.setWindowTitle("Share this network")
        box = QVBoxLayout(self)
        box.addWidget(text(f"Point a phone's camera here to join {name}."))
        box.addWidget(_Picture(code(join_words(name, password)), f"Code to join {name}"), 0, Qt.AlignmentFlag.AlignHCenter)
        if password:
            words = text(f"Password: {password}")
            words.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            box.addWidget(words)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
