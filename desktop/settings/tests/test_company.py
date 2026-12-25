#!/usr/bin/env python3
"""Networks and VPNs of companies, the proxy, fixed addresses and codes: python3 test_company.py. Needs PySide6 and a system's certificates, but no network."""
import base64
import os
import pathlib
import re
import ssl
import sys
import tempfile
import unittest
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
os.environ.pop("XDG_CONFIG_HOME", None)
HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path[:0] = [str(PROGRAM), "/usr/lib/valcon"]
sys.dont_write_bytecode = True
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])
import company  # noqa: E402
import fixes  # noqa: E402
import netdialogs  # noqa: E402
import proxy  # noqa: E402
from pages import network  # noqa: E402
from system import Cancelled, Failed  # noqa: E402

CERTIFICATE = re.search("-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", pathlib.Path("/etc/ssl/certs/ca-certificates.crt").read_text(), re.S)[0]
SCRIPT = f'''import os
os.mkdir("was-run")
class Config:
    pass
Config.instname = "Example University"
Config.eap_outer = "PEAP"
Config.eap_inner = "MSCHAPV2"
Config.ssids = ["eduroam"]
Config.servers = ["DNS:radius.uni.example", "x;y"]
Config.anonymous_identity = "anonymous@uni.example"
Config.user_realm = "uni.example"
Config.CA = """{CERTIFICATE}
"""
Config.user_realm2 = os.getcwd()
'''
PROFILE = f'''<?xml version="1.0"?><EAPIdentityProviderList><EAPIdentityProvider><AuthenticationMethods>
<AuthenticationMethod><EAPMethod><Type>13</Type></EAPMethod></AuthenticationMethod>
<AuthenticationMethod><EAPMethod><Type>21</Type></EAPMethod>
<ServerSideCredential><CA format="X.509" encoding="base64">{base64.b64encode(ssl.PEM_cert_to_DER_cert(CERTIFICATE)).decode()}</CA><ServerID>radius.uni.example</ServerID></ServerSideCredential>
<ClientSideCredential><OuterIdentity>anonymous@uni.example</OuterIdentity><InnerIdentitySuffix>uni.example</InnerIdentitySuffix></ClientSideCredential>
<InnerAuthenticationMethod><NonEAPAuthMethod><Type>1</Type></NonEAPAuthMethod></InnerAuthenticationMethod></AuthenticationMethod>
</AuthenticationMethods><CredentialApplicability><IEEE80211><SSID>eduroam</SSID></IEEE80211></CredentialApplicability>
<ProviderInfo><DisplayName>Example University</DisplayName></ProviderInfo></EAPIdentityProvider></EAPIdentityProviderList>'''


def file(words, name="file"):
    path = pathlib.Path(home.name, name)
    path.write_bytes(words if isinstance(words, bytes) else words.encode())
    return str(path)


class Files(unittest.TestCase):
    def test_the_universitys_program_is_read_and_never_run(self):
        os.chdir(home.name)
        found = company.read(file(SCRIPT))
        self.assertFalse(pathlib.Path(home.name, "was-run").exists())
        self.assertEqual((found["method"], found["inner"], found["servers"]), ("peap", "mschapv2", ["radius.uni.example"]))
        self.assertEqual((found["realm"], found["outer"], found["from"]), ("uni.example", "anonymous@uni.example", "Example University"))
        self.assertIn("BEGIN CERTIFICATE", found["certificate"])

    def test_a_profile(self):
        for words in (PROFILE, PROFILE.replace("<EAPIdentityProviderList>", '<EAPIdentityProviderList xmlns="urn:RFC4282:realm">')):
            found = company.read(file(words))
            self.assertEqual((found["method"], found["inner"], found["servers"], found["networks"]), ("ttls", "pap", ["radius.uni.example"], ["eduroam"]))

    def test_a_file_that_does_not_say_how_to_recognize_the_network(self):
        for words in (SCRIPT.replace("DNS:radius.uni.example", "*"), PROFILE.replace("<ServerID>radius.uni.example</ServerID>", ""), PROFILE.replace("<CA ", "<No ").replace("</CA>", "</No>")):
            with self.assertRaisesRegex(company.Unknown, "isn't safe"):
                company.read(file(words))

    def test_other_files(self):
        self.assertIn("BEGIN CERTIFICATE", company.read(file(CERTIFICATE))["certificate"])
        self.assertIn("BEGIN CERTIFICATE", company.read(file(ssl.PEM_cert_to_DER_cert(CERTIFICATE)))["certificate"])
        for words in ("Hello", "", b"\x30\x82junk", "Config.eap_outer = ", "Config.eap_outer = {[]: 1}", "<EAPIdentityProvider", PROFILE.replace("<Type>21", "<Type>x"), PROFILE.replace("base64\">", "base64\">A"), "x" * (company.LARGEST + 1)):
            with self.assertRaises(company.Unknown):
                company.read(file(words))


class Dialogs(unittest.TestCase):
    def open(self, kind, *args):
        dialog = kind(None, *args)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_a_network_is_checked_unless_the_person_says_otherwise(self):
        dialog = self.open(netdialogs.CompanyNetwork, "Office")
        dialog.user.setText("anna@company.com")
        dialog.password.setText("secret")
        self.assertEqual(dialog.server.text(), "company.com")
        wish = dialog.wish()
        self.assertTrue(dialog.go.isEnabled() and wish["check"])
        self.assertEqual((wish["method"], wish["inner"], wish["domain"]), ("peap ttls", "mschapv2", "company.com"))
        dialog.server.setText("")
        self.assertFalse(dialog.go.isEnabled(), "a certificate alone, which anyone can buy, proves nothing")
        dialog.check.show_value("file")
        dialog.server.setText("company.com")
        self.assertFalse(dialog.go.isEnabled(), "the file is missing")
        dialog.use(file(CERTIFICATE, "ca.pem"))
        self.assertTrue(dialog.go.isEnabled())
        dialog.check.show_value("none")
        dialog.look()
        self.assertFalse(dialog.warning.isHidden())
        self.assertFalse(dialog.wish()["check"])

    def test_the_universitys_file_answers_the_rest(self):
        dialog = self.open(netdialogs.CompanyNetwork, "eduroam")
        dialog.use(file(SCRIPT, "eduroam.py"))
        dialog.user.setText("anna@uni.example")
        dialog.password.setText("secret")
        wish = dialog.wish()
        self.assertTrue(dialog.go.isEnabled() and dialog.check.isHidden())
        self.assertEqual((wish["servers"], wish["outer"], wish["method"]), (["radius.uni.example"], "anonymous@uni.example", "peap"))
        dialog.use("/home/anna/anna.p12")
        wish = dialog.wish()
        self.assertEqual((wish["servers"], wish["method"], wish["key"]), (["radius.uni.example"], "tls", "/home/anna/anna.p12"))

    def test_the_vpns_address(self):
        for typed, right in (("https://vpn.company.com/", "vpn.company.com"), (" vpn.company.com:8443/staff ", "vpn.company.com:8443/staff"),
                             ("vpn company", ""), ("-x", ""), ("a\nb", ""), ("", "")):
            self.assertEqual(netdialogs.address(typed), right, typed)

    def test_a_fixed_address(self):
        dialog = self.open(netdialogs.Address, True, {"IP4.ADDRESS": "10.0.0.5/24", "IP4.GATEWAY": "10.0.0.1", "IP4.DNS": "10.0.0.1, 9.9.9.9"})
        self.assertEqual(dialog.settings(), ("ipv4.addresses", "10.0.0.5/24", "ipv4.gateway", "10.0.0.1", "ipv4.dns", "10.0.0.1,9.9.9.9", "ipv4.method", "manual"))
        for field, typed, said in ((dialog.own, "10.0.0.5", "size"), (dialog.own, "10.0.0", "not an address"), (dialog.router, "10.9.0.1", "not in the network"),
                                   (dialog.dns, "dns.example", "not an address")):
            before = field.text()
            field.setText(typed)
            with self.assertRaisesRegex(Failed, said):
                dialog.settings()
            field.setText(before)
        dialog.kind.show_value("auto")
        self.assertIn("auto", dialog.settings())

    def test_the_code_for_phones(self):
        self.assertEqual(netdialogs.join_words("Café; 🌴", 'a"b\\c:d'), 'WIFI:T:WPA;S:Café\\; 🌴;P:a\\"b\\\\c\\:d;;')
        self.assertEqual(netdialogs.join_words("Open", ""), "WIFI:T:nopass;S:Open;;")
        try:
            rows = netdialogs.code(netdialogs.join_words("Café", "secret 1"))
        except OSError:
            self.skipTest("libqrencode is not here")
        self.assertEqual({len(row) for row in rows}, {len(rows)})
        self.assertTrue(all(rows[0][:7]) and not rows[0][7], "the square in the corner")


class Proxy(unittest.TestCase):
    def setUp(self):
        self.said, self.asked = [], []
        for part, new in ((proxy, {"run": lambda *c, **_: self.said.append(c) or "", "as_admin": lambda *c: self.asked.append(c), "APT": pathlib.Path(home.name, "apt")}),
                          (proxy.system, {"write": lambda *c: self.said.append(c)})):
            patch = mock.patch.multiple(part, **new)
            patch.start()
            self.addCleanup(patch.stop)

    def test_every_program_is_told(self):
        proxy.choose("address", " http://proxy.company.com:8080/ ")
        self.assertEqual(self.asked, [("proxy", "proxy.company.com:8080")])
        self.assertIn(("gsettings", "set", "org.gnome.system.proxy", "mode", "manual"), self.said)
        self.assertIn((*proxy.GROUP, "httpProxy", "http://proxy.company.com 8080"), self.said)
        self.assertIn("https_proxy=http://proxy.company.com:8080\n", proxy.environment().read_text())
        (proxy.APT).touch()
        proxy.choose("off")
        self.assertEqual(self.asked[-1], ("proxy", "off"))
        self.assertFalse(proxy.environment().exists())

    def test_what_is_no_address_changes_nothing(self):
        for kind, typed in (("address", "proxy.company.com"), ("address", "a b:80"), ("address", "p:99999"), ("address", "user:word@p:80"), ("file", "file:///etc/x"), ("file", "")):
            with self.assertRaises(Failed):
                proxy.choose(kind, typed)
        self.assertEqual((self.said, self.asked), ([], []))

    def test_without_the_administrator(self):
        with mock.patch.object(proxy, "as_admin", side_effect=Cancelled("")):
            self.assertIn("Updates", proxy.choose("address", "p:80"))

    def test_fix_it_names_the_proxy(self):
        for answers, internet, word in ((False, "yes", "does not answer"), (True, "no", "except through a proxy")):
            with mock.patch.object(proxy, "now", return_value=("address", "p:80")), mock.patch.object(proxy, "answers", return_value=answers), \
                    mock.patch.object(fixes, "answer", return_value=internet), mock.patch.object(fixes, "has", return_value=False), \
                    mock.patch.object(network, "devices", return_value=[{"name": "eth0", "kind": "ethernet", "state": "connected", "connection": "Cable"}]), \
                    mock.patch.object(network, "saved", return_value=[]), mock.patch.object(network, "details", return_value={}), \
                    mock.patch.object(fixes, "run", return_value=""):
                self.assertIn(word, fixes.internet()[0])


class Page(unittest.TestCase):
    def test_a_refusal_says_what_may_be_wrong(self):
        for check in (True, False):
            with mock.patch.object(network, "run", side_effect=Failed("refused")), mock.patch.object(network, "may_share", return_value=True):
                with self.assertRaisesRegex(Failed, "Office did not let") as said:
                    network.join_company({"network": "Office", "check": check})
            self.assertEqual("may not be the real network" in str(said.exception), check)

    def test_the_password_is_not_among_the_arguments(self):
        with mock.patch.object(network, "run", return_value="") as run, mock.patch.object(network, "may_share", return_value=False):
            network.join_company({"network": "Office", "check": True, "password": "secret"})
        self.assertNotIn("secret", " ".join(run.call_args.args))
        self.assertIn("private", run.call_args.kwargs["give"])

    def test_a_companys_vpn_never_opens_the_block(self):
        for block, runs in (("on", False), ("off", True)):
            with mock.patch.object(network, "run", return_value="") as run, mock.patch.object(network, "has", return_value=True), \
                    mock.patch.object(network, "privacy", return_value={"block": block}):
                try:
                    network.turn_vpn("Work", "u-1", True)
                except Failed as why:
                    self.assertIn("block", str(why))
            self.assertEqual(run.called, runs, block)

    def test_a_network_for_a_code(self):
        for said, right in (("Home\nwpa-psk\na:b\\c", ("Home", "a:b\\c")), ("Open\n\n", ("Open", "")), ("Home\nsae\n", None), ("eduroam\nwpa-eap\n", None)):
            with mock.patch.object(network, "run", return_value=said):
                if right:
                    self.assertEqual(network.password_of("u-1"), right)
                else:
                    self.assertRaises(Failed, network.password_of, "u-1")


if __name__ == "__main__":
    unittest.main()
