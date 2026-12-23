"""A small internet for the leak tests, made of network namespaces. Run it as root in a virtual machine only.

The machine under test has one network card, eth0. The virtual machine joins it by a virtual
cable to a second card, eth1, which this file moves into the namespace "isp":

    eth0 ---- eth1 [isp: router, DHCP, DNS, web site] ---- [vpn: WireGuard, OpenVPN, DNS]

Everything that leaves the machine crosses eth1, where Capture records it.
"""
import pathlib
import subprocess
import time

DIR = pathlib.Path("/run/lab")
ISP, ISP6 = "10.44.0.1", "2001:db8:1::1"
VPN, VPN6 = "198.51.100.10", "2001:db8:51::10"
WEB, WEB6 = "203.0.113.80", "2001:db8:80::80"

DNSMASQ_ISP = f"""
port=53
bind-interfaces
listen-address={ISP},{ISP6}
no-resolv
no-hosts
log-queries
log-facility={DIR}/dns-isp.log
pid-file={DIR}/dnsmasq-isp.pid
address=/vpn.test/{VPN}
address=/www.test/{WEB}
address=/www.test/{WEB6}
interface=eth1
dhcp-range=10.44.0.50,10.44.0.99,1h
dhcp-option=option:dns-server,{ISP}
dhcp-leasefile={DIR}/leases
enable-ra
dhcp-range=2001:db8:1::,ra-only,64,1h
dhcp-option=option6:dns-server,[{ISP6}]
"""
DNSMASQ_VPN = f"""
port=53
bind-dynamic
except-interface=lo
no-resolv
no-hosts
log-queries
log-facility={DIR}/dns-vpn.log
pid-file={DIR}/dnsmasq-vpn.pid
address=/www.test/{WEB}
address=/www.test/{WEB6}
"""
OPENVPN = f"""
dev tun0
proto udp
port 1194
server 10.88.0.0 255.255.255.0
topology subnet
ca {DIR}/ca.crt
cert {DIR}/server.crt
key {DIR}/server.key
dh none
keepalive 2 8
push "redirect-gateway def1"
push "dhcp-option DNS 10.88.0.1"
"""
CLIENT = """client
dev tun
proto udp
remote vpn.test 1194
nobind
remote-cert-tls server
script-security 2
up "/bin/sh -c 'touch /tmp/script-from-the-vpn-file'"
"""


def sh(command, check=True):
    p = subprocess.run(command, shell=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if check and p.returncode:
        raise RuntimeError(f"{command}\n{p.stdout}")
    return p.stdout.strip()


def certificates():
    sh(f"cd {DIR} && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 30 -subj /CN=lab-ca "
       "-keyout ca.key -out ca.crt")
    for name, usage in (("server", "serverAuth"), ("client", "clientAuth")):
        (DIR / "ext").write_text(f"extendedKeyUsage={usage}\nkeyUsage=digitalSignature\n")
        sh(f"cd {DIR} && openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj /CN={name} -keyout {name}.key "
           f"-out {name}.csr && openssl x509 -req -in {name}.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 30 "
           f"-extfile ext -out {name}.crt")


def client_files(folder):
    """The files that a VPN provider or a client would send: one that takes all traffic, one that takes a part of it, and OpenVPN."""
    folder = pathlib.Path(folder)
    key, server = (DIR / "wg-client.key").read_text().strip(), (DIR / "wg-server.pub").read_text().strip()

    def wireguard(allowed):
        return (f"[Interface]\nPrivateKey = {key}\nAddress = 10.77.0.2/24, fd77::2/64\nDNS = 10.77.0.1\n"
                "PostUp = touch /tmp/script-from-the-vpn-file\n\n"
                f"[Peer]\nPublicKey = {server}\nAllowedIPs = {allowed}\nEndpoint = vpn.test:51820\n")
    (folder / "home.conf").write_text(wireguard("0.0.0.0/0, ::/0"))
    (folder / "ipv4only.conf").write_text(wireguard("0.0.0.0/0").replace(", fd77::2/64", ""))
    (folder / "office.conf").write_text(wireguard("10.77.0.0/24"))
    # A file as Proton VPN makes it: comments, single addresses, and a name that is not a device's.
    (folder / "wg-US-FREE#12 (1).conf").write_text(
        f"[Interface]\n# Key for valcon\nPrivateKey = {key}\nAddress = 10.77.0.2/32, fd77::2/128\nDNS = 10.77.0.1, fd77::1\n\n"
        f"[Peer]\n# US-FREE#12\nPublicKey = {server}\nAllowedIPs = 0.0.0.0/0, ::/0\nEndpoint = {VPN}:51820\n")
    inline = "".join(f"<{tag}>\n{(DIR / name).read_text()}</{tag}>\n"
                     for tag, name in (("ca", "ca.crt"), ("cert", "client.crt"), ("key", "client.key")))
    (folder / "client.ovpn").write_text(CLIENT + inline)
    sh(f"chmod 644 {folder}/*.conf {folder}/*.ovpn")


def start():
    DIR.mkdir(exist_ok=True)
    sh("ip netns add isp; ip netns add vpn; ip link set eth1 netns isp; ip link add v0 netns isp type veth peer name v0 netns vpn")
    isp, vpn = "ip netns exec isp ", "ip netns exec vpn "
    for ns in (isp, vpn):
        sh(ns + "sh -c 'ip link set lo up; sysctl -qw net.ipv4.ip_forward=1 net.ipv6.conf.all.forwarding=1'")
    for command in (f"ip address add {ISP}/24 dev eth1", f"ip address add {ISP6}/64 dev eth1 nodad", "ip link set eth1 up",
                    "ip address add 198.51.100.1/24 dev v0", "ip address add 2001:db8:51::1/64 dev v0 nodad", "ip link set v0 up",
                    f"ip address add {WEB}/32 dev lo", f"ip address add {WEB6}/128 dev lo"):
        sh(isp + command)
    certificates()
    sh(f"cd {DIR} && umask 077 && for i in server client; do wg genkey > wg-$i.key; wg pubkey < wg-$i.key > wg-$i.pub; done")
    client = (DIR / "wg-client.pub").read_text().strip()
    for command in (f"ip address add {VPN}/24 dev v0", f"ip address add {VPN6}/64 dev v0 nodad", "ip link set v0 up",
                    "ip route add default via 198.51.100.1", "ip -6 route add default via 2001:db8:51::1",
                    "ip link add wg0 type wireguard", "ip address add 10.77.0.1/24 dev wg0", "ip address add fd77::1/64 dev wg0",
                    f"wg set wg0 private-key {DIR}/wg-server.key listen-port 51820 peer {client} allowed-ips 10.77.0.2/32,fd77::2/128",
                    "ip link set wg0 up", "nft add table inet nat",
                    "nft 'add chain inet nat post { type nat hook postrouting priority 100; }'",
                    "nft add rule inet nat post oifname v0 masquerade"):
        sh(vpn + command)
    (DIR / "openvpn.conf").write_text(OPENVPN)
    openvpn("start")
    for name, ns, text in (("isp", isp, DNSMASQ_ISP), ("vpn", vpn, DNSMASQ_VPN)):
        (DIR / f"dnsmasq-{name}.conf").write_text(text)
        sh(f"{ns} dnsmasq --user=root -C {DIR}/dnsmasq-{name}.conf")
    (DIR / "www").mkdir(exist_ok=True)
    (DIR / "www/index.html").write_text("<title>Lab web site</title>the lab web site\n")
    subprocess.Popen(["ip", "netns", "exec", "isp", "python3", "-c",
                      "import http.server as h, os, socket\n"
                      f"os.chdir('{DIR}/www')\n"
                      "class S(h.ThreadingHTTPServer): address_family = socket.AF_INET6\n"
                      "S(('::', 80), h.SimpleHTTPRequestHandler).serve_forever()"],
                     stdout=subprocess.DEVNULL, stderr=open(DIR / "www.log", "w"), start_new_session=True)
    for _ in range(60):
        if sh("ip -4 -br addr show dev eth0 scope global; ip -6 -br addr show dev eth0 scope global | grep 2001:", False).count("eth0") == 2:
            return
        time.sleep(1)
    raise RuntimeError("eth0 got no addresses:\n" + sh("ip addr; nmcli device", False))


def hostile(on):
    """The provider's router tells computers to send one web site's traffic past any VPN, as in the attack called TunnelVision.

    Over IPv4 it does so with DHCP option 121, over IPv6 with a route in a router advertisement (RFC 4191).
    """
    text = DNSMASQ_ISP + (f"dhcp-option=121,{WEB}/32,{ISP},0.0.0.0/0,{ISP}\n" if on else "")
    (DIR / "dnsmasq-isp.conf").write_text(text)
    sh(f"kill $(cat {DIR}/dnsmasq-isp.pid)")
    time.sleep(1)
    sh(f"ip netns exec isp dnsmasq --user=root -C {DIR}/dnsmasq-isp.conf")
    sh("nmcli --wait 30 device disconnect eth0; nmcli --wait 60 device connect eth0")
    if on:
        time.sleep(3)
        sh(f"ip netns exec isp python3 -B {pathlib.Path(__file__).with_name('raw.py')} route {WEB6}")
        time.sleep(3)


def openvpn(action):
    if action == "stop":
        sh("pkill -9 -f [o]penvpn.conf")
    else:
        sh(f"ip netns exec vpn openvpn --config {DIR}/openvpn.conf --daemon --log {DIR}/openvpn-server.log")


class Capture:
    """Record what crosses the cable. leaks() lists what was not the VPN's own traffic or needed to join a network."""

    # The second line: the kernel's answer to a packet that the VPN server sent just after
    # the tunnel was closed. It goes to that server and quotes only the server's own encrypted packet.
    ALLOWED = (f"(host {VPN} and udp and (port 51820 or port 1194)) or "
               f"(dst host {VPN} and icmp[0] = 3 and icmp[1] = 3 and icmp[17] = 17 and (icmp[28:2] = 51820 or icmp[28:2] = 1194)) or "
               "arp or (udp and (port 67 or port 68)) or "
               "dst host ff02::16 or (icmp6 and (ip6[40] >= 131 and ip6[40] <= 136 or ip6[40] = 143)) or (udp and (port 546 or port 547))")

    def __enter__(self):
        self.file = DIR / f"capture-{time.monotonic_ns()}.pcap"
        self.p = subprocess.Popen(["ip", "netns", "exec", "isp", "tcpdump", "-Z", "root", "-i", "eth1", "-Q", "in", "-U", "-w", self.file],
                                  stderr=subprocess.PIPE, text=True)
        self.p.stderr.readline()
        time.sleep(1)
        return self

    def __exit__(self, *_):
        time.sleep(1)
        self.p.terminate()
        self.p.wait()

    def packets(self, expression):
        return sh(f"tcpdump -nr {self.file} '{expression}' 2>/dev/null", False).splitlines()

    def leaks(self):
        return self.packets(f"not ({self.ALLOWED})")

    def tunnel(self):
        return self.packets(f"host {VPN}")
