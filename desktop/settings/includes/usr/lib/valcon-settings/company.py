#!/usr/bin/python3 -I
"""Wi-Fi and VPNs of companies and universities, where everyone has a user name of their own.

Wi-Fi of this kind is called WPA Enterprise, for example eduroam. Such a network has to prove who it is before it gets the password. Otherwise anyone can put up one with the same name and
collect passwords. So one of these is checked: a certificate that the company hands out, or a well-known certificate for
the company's own server name.

As a program it joins the network, or adds the VPN. What it needs comes as JSON through a pipe, where other programs can't read it.
"""
import ast
import base64
import json
import re
import ssl
import sys
import tempfile
import xml.etree.ElementTree as ET

METHODS = {13: "tls", 21: "ttls", 25: "peap"}
INNER = {1: "pap", 2: "mschap", 3: "mschapv2", 26: "mschapv2"}
LARGEST = 1_000_000
NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+")


# How a company's VPN is called by its maker: {kind: (words, NetworkManager's name, its settings)}
OPENCONNECT = "org.freedesktop.NetworkManager.openconnect"
VPNS = {
    "anyconnect": ("Cisco AnyConnect or Secure Client", OPENCONNECT, {}),
    "gp": ("GlobalProtect (Palo Alto)", OPENCONNECT, {}),
    "fortinet": ("FortiClient (Fortinet), SSL VPN", OPENCONNECT, {}),
    "pulse": ("Ivanti or Pulse Secure", OPENCONNECT, {}),
    "f5": ("BIG-IP (F5)", OPENCONNECT, {}),
    "ikev2": ("IKEv2 with a user name", "org.freedesktop.NetworkManager.strongswan",
              {"method": "eap", "virtual": "yes", "encap": "no", "ipcomp": "no", "proposal": "no", "password-flags": "1"}),
    "l2tp": ("L2TP with a shared key", "org.freedesktop.NetworkManager.l2tp",
             {"ipsec-enabled": "yes", "machine-auth-type": "psk", "password-flags": "1", "ipsec-psk-flags": "0"}),
}


class Unknown(Exception):
    """This file has nothing that can be used. The text is shown to the user."""


def names(found):
    """Server names, without anything that wpa_supplicant would read as something else."""
    return [name for name in found if NAME.fullmatch(name)]


def certificates(data):
    """The certificates in a file, as PEM text."""
    found = re.findall(r"-----BEGIN CERTIFICATE-----[\sA-Za-z0-9+/=]+-----END CERTIFICATE-----", data.decode("latin-1"))
    if not found and data[:1] == b"\x30":
        found = [ssl.DER_cert_to_PEM_cert(data)]
    try:
        for each in found:
            ssl.create_default_context(cadata=each)
    except (ssl.SSLError, ValueError):
        found = []
    if not found:
        raise Unknown("There is no certificate in this file. Ask for the certificate of the Wi-Fi (.pem, .crt or .cer).")
    return "\n".join(each.strip() for each in found) + "\n"


def from_profile(data):
    """An .eap-config file, the form that eduroam and others use for every system."""
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, ValueError):
        raise Unknown("This file is damaged. Download it again.") from None
    for each in root.iter():   # some have a namespace
        each.tag = str(each.tag).rpartition("}")[2]
    for way in root.iter("AuthenticationMethod"):   # in the order that the university prefers
        method = METHODS.get(int(way.findtext("EAPMethod/Type") or 0))
        if method not in ("peap", "ttls"):
            continue
        inner = next((int(each.text or 0) for path in ("InnerAuthenticationMethod/EAPMethod/Type", "InnerAuthenticationMethod/NonEAPAuthMethod/Type")
                      for each in way.iterfind(path)), 26)
        side = way.find("ServerSideCredential")
        if inner not in INNER or side is None:
            continue
        trusted = "".join(ssl.DER_cert_to_PEM_cert(base64.b64decode(ca.text or "")) for ca in side.iterfind("CA"))
        client = way.find("ClientSideCredential")
        return {"method": method, "inner": INNER[inner], "certificate": trusted and certificates(trusted.encode()),
                "servers": names((s.text or "").strip() for s in side.iterfind("ServerID")),
                "outer": (client.findtext("OuterIdentity") or "") if client is not None else "",
                "realm": (client.findtext("InnerIdentitySuffix") or "") if client is not None else "",
                "networks": [s.text for s in root.iter("SSID") if s.text], "from": root.findtext(".//ProviderInfo/DisplayName") or ""}
    raise Unknown("This file is for a way of signing in that can't be set up here.")


def from_script(text):
    """The program that cat.eduroam.org offers for Linux. It is only read here, never run."""
    found = {}
    try:
        for line in ast.parse(text).body:
            if isinstance(line, ast.Assign) and ast.unparse(line.targets[0]).startswith("Config."):
                try:
                    found[line.targets[0].attr] = ast.literal_eval(line.value)
                except (ValueError, TypeError):
                    pass
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        pass

    def word(key):
        return found[key] if isinstance(found.get(key), str) else ""

    def words(key):
        return [each for each in found[key] if isinstance(each, str)] if isinstance(found.get(key), list) else []
    method, inner = word("eap_outer").lower(), word("eap_inner").lower()
    if method not in ("peap", "ttls") or inner not in INNER.values():
        raise Unknown("This file is for a way of signing in that can't be set up here.")
    return {"method": method, "inner": inner, "certificate": certificates(word("CA").encode()),
            "servers": names([s.removeprefix("DNS:") for s in words("servers")]), "outer": word("anonymous_identity"),
            "realm": word("user_realm"), "networks": words("ssids"), "from": word("instname")}


def read(path):
    """What a file from a university or company says about its Wi-Fi."""
    with open(path, "rb") as file:
        data = file.read(LARGEST + 1)
    if len(data) > LARGEST:
        raise Unknown("This file is too large for a Wi-Fi certificate or profile.")
    if b"EAPIdentityProvider" in data:
        try:
            found = from_profile(data)
        except ValueError:   # a number or a certificate in it is none
            raise Unknown("This file is damaged. Download it again.") from None
    elif b"Config.eap_outer" in data:
        found = from_script(data.decode("utf-8", "replace"))
    else:
        return {"certificate": certificates(data)}
    if not found["certificate"] or not found["servers"]:
        raise Unknown("This file doesn't say how to recognize the network, so it isn't safe to use. Ask for a newer one.")
    for each in ("from", "realm"):   # these are shown
        found[each] = "".join(filter(str.isprintable, found[each]))[:100]
    return found


def connection(NM, GLib, wish):
    """What NetworkManager saves."""
    new = NM.SimpleConnection.new()
    main = NM.SettingConnection.new()
    main.props.id, main.props.uuid = wish["network"] or "Cable with a user name", NM.utils_uuid_generate()
    main.props.type = "802-11-wireless" if wish["network"] else "802-3-ethernet"
    if wish.get("private"):
        main.add_permission("user", wish["private"], None)
    who = NM.Setting8021x.new()
    who.props.identity = wish["user"]
    if wish.get("outer"):
        who.props.anonymous_identity = wish["outer"]
    if wish["method"] == "tls":
        who.set_private_key(wish["key"], wish["password"], NM.Setting8021xCKScheme.BLOB, NM.Setting8021xCKFormat.UNKNOWN)
        who.add_eap_method("tls")
    else:
        for method in wish["method"].split():
            who.add_eap_method(method)
        who.props.phase2_auth = wish["inner"]
        who.props.password = wish["password"]
    # NetworkManager keeps copies of the files, so the person's own can move.
    if wish["certificate"]:
        with tempfile.NamedTemporaryFile("w", suffix=".pem") as file:
            file.write(wish["certificate"])
            file.flush()
            who.set_ca_cert(file.name, NM.Setting8021xCKScheme.BLOB, NM.Setting8021xCKFormat.UNKNOWN)
    elif wish["check"]:
        who.props.system_ca_certs = True
    if wish["servers"]:   # exactly these, from the university's own file
        who.props.domain_match = ";".join(wish["servers"])
    elif wish.get("domain"):
        who.props.domain_suffix_match = wish["domain"]
    if wish["network"]:
        wifi = NM.SettingWireless.new()
        wifi.props.ssid = GLib.Bytes.new(wish["network"].encode())
        wifi.props.hidden = bool(wish.get("hidden"))
        lock = NM.SettingWirelessSecurity.new()
        lock.props.key_mgmt = "wpa-eap"
        new.add_setting(wifi)
        new.add_setting(lock)
    else:
        new.add_setting(NM.SettingWired.new())
    for part in (main, who):
        new.add_setting(part)
    return new


def add_vpn(wish):
    """Save a VPN. The desktop asks for the password when it is turned on, and shows a company's own sign-in page."""
    import gi
    gi.require_version("NM", "1.0")
    from gi.repository import GLib, NM
    client, loop, said = NM.Client.new(None), GLib.MainLoop(), []
    _words, service, data = VPNS[wish["vpn"]]
    main, vpn = NM.SettingConnection.new(), NM.SettingVpn.new()
    main.props.id, main.props.uuid, main.props.type = wish["name"], NM.utils_uuid_generate(), "vpn"
    main.props.autoconnect = False
    main.add_permission("user", wish["owner"], None)
    vpn.props.service_type = service
    for key, value in data.items():
        vpn.add_data_item(key, value)
    vpn.add_data_item("address" if wish["vpn"] == "ikev2" else "gateway", wish["server"])
    if service == OPENCONNECT:
        vpn.add_data_item("protocol", wish["vpn"])
        vpn.add_data_item("cookie-flags", "2")
        vpn.add_secret("autoconnect", "yes")   # or its window waits for a click on a button without words
    else:
        vpn.add_data_item("user", wish["user"])
    if wish["vpn"] == "l2tp":
        vpn.add_secret("ipsec-psk", wish["key"])
    new = NM.SimpleConnection.new()
    for part in (main, vpn, NM.SettingIP4Config(method="auto"), NM.SettingIP6Config(method="auto")):
        new.add_setting(part)

    def done(_client, answer):
        try:
            client.add_connection_finish(answer)
            said.append("")
        except GLib.Error as why:
            said.append(why.message)
        loop.quit()
    client.add_connection_async(new, True, None, done)
    loop.run()
    return said[0]


def join(wish):
    """Connect, and keep the network only when that worked."""
    import gi
    gi.require_version("NM", "1.0")
    from gi.repository import GLib, NM
    client, loop, said = NM.Client.new(None), GLib.MainLoop(), []
    kind = NM.DeviceWifi if wish["network"] else NM.DeviceEthernet
    device = next((d for d in client.get_devices() if isinstance(d, kind) and wish.get("device") in (None, d.get_iface())), None)
    if not device:
        return "No network adapter was found."
    active = None

    def end(words):
        if not said:
            said.append(words)
            loop.quit()

    def look(*_):
        state = active.get_state()
        if state == NM.ActiveConnectionState.ACTIVATED:
            end("")
        elif state == NM.ActiveConnectionState.DEACTIVATED or device.get_state() == NM.DeviceState.NEED_AUTH:
            end("refused")   # it asks again after a refusal

    def watch():
        device.connect("notify::state", look)
        look()

    def started(_client, answer):
        nonlocal active
        try:
            active = client.add_and_activate_connection_finish(answer)
        except GLib.Error as why:
            end(why.message)
            return
        active.connect("notify::state", look)
        # It passes through "needs a password" once at the start, before it takes the one that it has.
        GLib.timeout_add(3000, watch)
    try:
        new = connection(NM, GLib, wish)
    except GLib.Error:   # a personal certificate is locked with a password of its own
        return "The personal certificate can't be opened. Check its password."
    client.add_and_activate_connection_async(new, device, None, None, started)
    GLib.timeout_add_seconds(45, end, "refused")
    loop.run()
    if said[0] and active and (kept := active.get_connection()):
        kept.delete_async(None, lambda source, answer: (source.delete_finish(answer), loop.quit()))
        GLib.timeout_add_seconds(5, loop.quit)
        loop.run()
    return said[0]


if __name__ == "__main__":
    wish = json.load(sys.stdin)
    answer = add_vpn(wish) if "vpn" in wish else join(wish)
    print(answer, end="", file=sys.stderr)
    sys.exit(1 if answer else 0)
