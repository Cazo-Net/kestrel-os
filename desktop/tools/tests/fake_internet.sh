#!/bin/bash
# A made-up internet for sealed_test.sh: DNS servers and two public name sources, with the
# company "northwind.test". It changes the network settings, so it only runs in a container
# that has no network.
set -euo pipefail
[ "$(ls /sys/class/net)" = lo ] || { echo "Not a container without a network" >&2; exit 1; }

# Amass spreads its questions over these public DNS servers (its baselineResolvers); here their
# addresses belong to dnsmasq. If one is missing, Amass can miss names.
dns="8.8.8.8 95.85.95.85 2.56.220.2 76.76.2.0 76.76.10.0 9.9.9.9 149.112.112.112
	208.67.222.222 208.67.220.220 1.1.1.1 1.0.0.1 185.228.168.9 185.228.169.9 76.76.19.19
	76.223.122.150 94.140.14.14 94.140.15.15 176.103.130.130 176.103.130.131 8.26.56.26
	8.20.247.20 205.171.3.65 205.171.2.65 64.6.64.6 64.6.65.6 209.244.0.3 209.244.0.4
	149.112.121.10 149.112.122.10 138.197.140.189 162.243.19.47 216.87.84.211 23.90.4.6
	216.146.35.35 216.146.36.36 91.239.100.100 89.233.43.71 77.88.8.8 77.88.8.1 74.82.42.42
	94.130.180.225 78.47.64.161 80.80.80.80 80.80.81.81 84.200.69.80 84.200.70.40
	156.154.70.5 156.157.71.5 81.218.119.11 209.88.198.133 37.235.1.177 38.132.106.139"
for address in $dns 10.77.0.1; do ip addr add "$address/32" dev lo; done
echo nameserver 8.8.8.8 > /etc/resolv.conf

# The last line is the NS record "ns1.northwind.test": without one, Amass doesn't connect
# the names that it finds to the domain. It looks up bgp.tools before it starts.
cat > /tmp/dns.conf <<'END'
no-resolv
no-hosts
bind-interfaces
local=/#/
host-record=bgp.tools,crt.sh,api.hackertarget.com,10.77.0.1
host-record=northwind.test,www.northwind.test,ns1.northwind.test,10.77.0.10
host-record=api.northwind.test,10.77.0.11
host-record=dev.northwind.test,10.77.0.12
host-record=mail.northwind.test,10.77.0.13
mx-host=northwind.test,mail.northwind.test,10
dns-rr=northwind.test,2,036e7331096e6f72746877696e64047465737400
END
/usr/sbin/dnsmasq --conf-file=/tmp/dns.conf --user=root

mkdir /tmp/web
cd /tmp/web
openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=Sealed test" -keyout ca.key -out ca.crt 2>/dev/null
openssl req -newkey rsa:2048 -nodes -subj /CN=crt.sh -keyout web.key -out web.csr 2>/dev/null
openssl x509 -req -in web.csr -CA ca.crt -CAkey ca.key -days 2 -out web.crt \
	-extfile <(echo "subjectAltName=DNS:crt.sh,DNS:api.hackertarget.com") 2>/dev/null
cp ca.crt /usr/local/share/ca-certificates/sealed-test.crt
update-ca-certificates >/dev/null 2>&1

cat > web.py <<'END'
import http.server, json, ssl

CERTIFICATES = ["northwind.test\napi.northwind.test\n*.dev.northwind.test", "mail.northwind.test", "old-shop.northwind.test"]


class Sources(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") == "crt.sh":
            body = json.dumps([{"id": i, "name_value": names} for i, names in enumerate(CERTIFICATES)])
        else:
            body = "www.northwind.test,10.77.0.10\ndev.northwind.test,10.77.0.12\n"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body.encode())


server = http.server.ThreadingHTTPServer(("10.77.0.1", 443), Sources)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("web.crt", "web.key")
server.socket = context.wrap_socket(server.socket, server_side=True)
server.serve_forever()
END
nohup python3 web.py >web.log 2>&1 &
sleep 1
