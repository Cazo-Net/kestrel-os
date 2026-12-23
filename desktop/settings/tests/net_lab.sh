#!/bin/bash
# A small network for test_speed.py. Run it as root in a throwaway container that starts with systemd:
# the cable "wan0" leads to the namespace "router", with DHCP and DNS, and behind it "web" stands in for Debian's server.
set -e
[ -e /.dockerenv ] || { echo "Only in a container."; exit 1; }
ip netns add router
ip link add wan0 type veth peer name lan0 netns router
ip -n router address add 10.50.0.1/24 dev lan0
ip netns add web
ip link add up0 netns router type veth peer name net0 netns web
ip -n router address add 151.101.2.1/24 dev up0
ip -n web address add 151.101.2.132/24 dev net0
for card in "router lan0" "router up0" "router lo" "web net0" "web lo"; do ip -n ${card% *} link set ${card#* } up; done
ip -n web route add default via 151.101.2.1
ip netns exec router sysctl -qw net.ipv4.ip_forward=1
# A server that fills the queues of the way, as many do
ip netns exec web sysctl -qw net.ipv4.tcp_limit_output_bytes=8000000 net.ipv4.tcp_congestion_control=reno
ip netns exec router dnsmasq --user=root --conf-file=/dev/null --interface=lan0 --except-interface=lo --bind-interfaces \
	--dhcp-range=10.50.0.20,10.50.0.90,1h --no-resolv --no-hosts --address=/debian.org/151.101.2.132 \
	--log-queries --log-facility=/run/router-dns.log
cat > /run/web.py <<'END'
import http.server
class Web(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(40_000_000))
        self.end_headers()
        try:
            for _ in range(40):
                self.wfile.write(bytes(1_000_000))
        except OSError:
            pass
    def log_message(self, *_): pass
http.server.ThreadingHTTPServer(("151.101.2.132", 80), Web).serve_forever()
END
setsid ip netns exec web python3 -I /run/web.py > /dev/null 2>&1 &
nmcli device set wan0 managed yes
nmcli connection add type ethernet ifname wan0 con-name cable > /dev/null
nmcli --wait 20 connection up cable
