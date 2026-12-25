"""Read and prepare the VPN connections of the privacy switch, through NetworkManager."""
import ipaddress
import os
import pwd
import re
import socket
import tempfile

import gi

gi.require_version("NM", "1.0")
from gi.repository import Gio, GLib, NM  # noqa: E402

# All VPNs of the switch use this one network device, so the block can name it, and only
# one of them can be on.
TUNNEL = "valcon-vpn"
OPENVPN = "org.freedesktop.NetworkManager.openvpn"
# Where the server's name stays when its address takes its place.
NAMES = "valcon.servers"


class Problem(Exception):
    """Something the user should read."""


def wait(start, finish, *args):
    """Call one of libnm's asynchronous functions and wait for its result."""
    loop, result = GLib.MainLoop(), []

    def done(source, answer, *_):
        try:
            result.append(finish(answer))
        except GLib.Error as e:
            result.append(e)
        loop.quit()
    start(*args, None, done, None)
    loop.run()
    if isinstance(result[0], GLib.Error):
        raise Problem(result[0].message)
    return result[0]


def is_ours(connection):
    if connection.get_connection_type() == "wireguard":
        return connection.get_interface_name() == TUNNEL
    vpn = connection.get_setting_vpn()
    return bool(vpn) and vpn.get_service_type() == OPENVPN and vpn.get_data_item("dev") == TUNNEL


def split(text, port="1194", protocol="udp"):
    """"host:port:proto" or "[address]:port:proto", as NetworkManager's OpenVPN plugin writes it."""
    if text.count(":") > 2 and not text.startswith("["):  # a bare IPv6 address
        return text, int(port), protocol
    m = re.fullmatch(r"(\[[^]]+\]|[^:]+)(?::(\d*))?(?::([a-z0-9-]*))?", text)
    if not m:
        raise Problem(f"The server address {text!r} is not understood.")
    protocol = m[3] or protocol
    return m[1].strip("[]"), int(m[2] or port), "tcp" if protocol.startswith("tcp") else "udp"


def join(host, port):
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def servers(connection):
    """[(host, port, "udp" or "tcp")] of the VPN's servers."""
    if wireguard := connection.get_setting_by_name("wireguard"):
        ends = [wireguard.get_peer(i).get_endpoint() for i in range(wireguard.get_peers_len())]
        return [split(e) for e in ends if e]
    vpn = connection.get_setting_vpn()
    if vpn.get_data_item("proxy-type"):
        raise Problem("This VPN goes through a proxy, which the privacy switch does not support.")
    protocol = "tcp" if vpn.get_data_item("proto-tcp") == "yes" else "udp"
    return [split(r, vpn.get_data_item("port") or "1194", protocol)
            for r in re.split(r"[,\s]+", vpn.get_data_item("remote") or "") if r]


def look_up(host):
    try:
        ipaddress.ip_address(host)
        return [host]
    except ValueError:
        pass
    try:
        found = socket.getaddrinfo(host, None, type=socket.SOCK_DGRAM)
    except OSError:
        raise Problem(f"The address of the VPN server {host} could not be found. Check the internet connection.")
    return list(dict.fromkeys(a[4][0] for a in found))


def known(connection):
    """Whether the servers' addresses are already in place of their names."""
    try:
        return all(ipaddress.ip_address(host) for host, _, _ in servers(connection))
    except ValueError:
        return False


def pin(connection):
    """Replace the servers' names by their addresses, looked up now.

    Behind the block there is no way to look a name up until the VPN is on. The names are
    kept, and looked up again the next time.
    """
    user = connection.get_setting_by_name("user")
    if not user:
        user = NM.SettingUser.new()
        connection.add_setting(user)
    if not user.get_data(NAMES):
        user.set_data(NAMES, " ".join(join(h, p) + ":" + proto for h, p, proto in servers(connection)))
    named = [split(n) for n in user.get_data(NAMES).split()]
    changed = False
    if wireguard := connection.get_setting_by_name("wireguard"):
        named = iter(named)
        for i in range(wireguard.get_peers_len()):
            if wireguard.get_peer(i).get_endpoint():
                host, port, _ = next(named)
                end = join(look_up(host)[0], port)
                if end != wireguard.get_peer(i).get_endpoint():
                    peer = wireguard.get_peer(i).new_clone(True)
                    peer.set_endpoint(end, False)
                    wireguard.set_peer(peer, i)
                    changed = True
        return changed
    vpn = connection.get_setting_vpn()
    remote = ", ".join(f"{join(a, port)}:{proto}" for host, port, proto in named for a in look_up(host))
    if remote != vpn.get_data_item("remote"):
        vpn.add_data_item("remote", remote)
        changed = True
    return changed


def load(path):
    """Read a WireGuard or OpenVPN file. Commands inside it are not kept: NetworkManager never runs them."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read(1_000_000)
    except OSError as e:
        raise Problem(f"{path}: {e.strerror}")
    try:
        if re.search(r"^\s*\[Interface\]", text, re.M | re.I):
            # libnm wants a file named like a network device, which "wg-US-FREE#12.conf" and
            # "home (1).conf" are not. The connection keeps the file's own name.
            with tempfile.TemporaryDirectory() as folder:
                copy = os.path.join(folder, TUNNEL + ".conf")
                with open(copy, "x", encoding="utf-8") as f:
                    f.write(text)
                connection = NM.conn_wireguard_import(copy)
            connection.get_setting_connection().props.id = os.path.basename(path).removesuffix(".conf")
        else:
            plugin = NM.VpnPluginInfo.new_search_file(None, OPENVPN)
            if not plugin:
                raise Problem("OpenVPN support is not installed.")
            connection = plugin.load_editor_plugin().import_(path)
    except GLib.Error as e:
        raise Problem(f"This is not a WireGuard or OpenVPN file that can be used: {e.message}")
    return connection


def asks_name(connection):
    """Whether its server wants a user name that the file doesn't have. The desktop asks only for the password."""
    vpn = connection.get_setting_vpn()
    return bool(vpn) and vpn.get_data_item("connection-type") in ("password", "password-tls") and not vpn.get_data_item("username")


def prepare(connection, name, user):
    """Settings that every VPN of the switch gets."""
    main = connection.get_setting_connection()
    main.props.id = name
    main.props.uuid = NM.utils_uuid_generate()
    main.props.autoconnect = False  # NetworkManager would connect right away
    main.add_permission("user", user, None)  # other accounts can't use or see it
    if vpn := connection.get_setting_vpn():
        vpn.add_data_item("dev", TUNNEL)
        vpn.add_data_item("dev-type", "tun")
    else:
        main.props.interface_name = TUNNEL
        wireguard = connection.get_setting_by_name("wireguard")
        for i in range(wireguard.get_peers_len()):
            peer = wireguard.get_peer(i)
            if peer.get_endpoint() and not peer.get_persistent_keepalive():
                # Regular traffic, so that a server that stopped answering shows within minutes.
                peer = peer.new_clone(True)
                peer.set_persistent_keepalive(25)
                wireguard.set_peer(peer, i)
    for ip, kind in ((connection.get_setting_ip4_config(), NM.SettingIP4Config), (connection.get_setting_ip6_config(), NM.SettingIP6Config)):
        if not ip:
            ip = kind.new()
            ip.props.method = "auto"
            connection.add_setting(ip)
        # Without this, the network's own DNS server stays as a second choice and gets asked
        # when the VPN's one is slow.
        ip.props.dns_priority = -50
    servers(connection)  # says so now if there is something the switch can't do


class Switch:
    def __init__(self):
        try:
            self.client = NM.Client.new(None)
        except GLib.Error as e:
            raise Problem(f"The network service does not answer: {e.message}")
        self.user = pwd.getpwuid(os.getuid()).pw_name

    def all(self):
        return sorted((c for c in self.client.get_connections() if is_ours(c)), key=lambda c: c.get_id().lower())

    def find(self, name):
        for c in self.all():
            if name in (c.get_id(), c.get_uuid()):
                return c
        raise Problem(f"There is no VPN called {name}.")

    def active(self):
        """The VPN of the switch that is on or starting, if any."""
        for a in self.client.get_active_connections():
            if a.get_connection() and is_ours(a.get_connection()) and a.get_state() != NM.ActiveConnectionState.DEACTIVATED:
                return a
        return None

    def add(self, path, name=None, login=None):
        connection = load(path)
        if asks_name(connection):
            if not login:
                raise Problem("The server of this VPN wants a user name. Add it: valcon-privacy import FILE NAME USER")
            connection.get_setting_vpn().add_data_item("username", login)
        taken = {c.get_id() for c in self.client.get_connections()}
        base = name or connection.get_id() or "VPN"
        name = next(n for n in (base, *(f"{base} {i}" for i in range(2, 1000))) if n not in taken)
        prepare(connection, name, self.user)
        wait(lambda *a: self.client.add_connection_async(connection, True, *a), self.client.add_connection_finish)
        return name

    def pin(self, connection):
        if connection.get_setting_by_name("wireguard"):
            # A saved connection comes without its secrets. Saving it back needs them.
            wait(lambda *a: connection.get_secrets_async("wireguard", *a),
                 lambda r: connection.update_secrets("wireguard", connection.get_secrets_finish(r)))
        try:
            changed = pin(connection)
        except Problem:
            if known(connection):
                return  # behind the block no name can be looked up; the last address may still be right
            raise
        if changed:
            wait(lambda *a: connection.commit_changes_async(True, *a), connection.commit_changes_finish)

    def remove(self, connection):
        wait(lambda *a: connection.delete_async(*a), connection.delete_finish)
