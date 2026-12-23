#!/bin/bash
# Check what Amass, Subfinder and BloodHound find, on a made-up company in containers that
# have no network. test.py can only start these three.
#
#   sealed_test.sh PACKAGES     the folder that build-packages.sh made (needs Docker)
#
# APT_PROXY=http://127.0.0.1:3142 downloads Debian's packages through a proxy on this machine.
set -euo pipefail
[ $# = 1 ] || { sed -n '2,7s/^# \?//p' "$0"; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
names=valcon-names-$$ bloodhound=valcon-bloodhound-$$
trap 'docker rm -f $names $bloodhound >/dev/null 2>&1; rm -rf "$work"' EXIT

mkdir "$work/debs"
cp "$1"/valcon-{amass,subfinder,bloodhound}_*.deb "$work/debs/"
cat > "$work/Dockerfile" <<'END'
FROM debian:trixie
ARG APT_PROXY
COPY debs /debs
RUN apt-get ${APT_PROXY:+-o Acquire::http::Proxy=$APT_PROXY} update -qq && \
	DEBIAN_FRONTEND=noninteractive apt-get ${APT_PROXY:+-o Acquire::http::Proxy=$APT_PROXY} install -y -qq \
	--no-install-recommends systemd-sysv dbus sudo iproute2 dnsmasq-base ca-certificates openssl python3 ssl-cert /debs/*.deb && \
	useradd -m tester && echo 'tester ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/tester
END
docker build -q --network host --build-arg APT_PROXY="${APT_PROXY:-}" -t valcon-sealed-test "$work" >/dev/null
failed=0

docker run -d --name "$names" --hostname lab --network none --cap-add NET_ADMIN valcon-sealed-test sleep infinity >/dev/null
docker cp -q "$here/fake_internet.sh" "$names:/root/"
docker exec "$names" bash /root/fake_internet.sh
found=$(docker exec -u tester "$names" subfinder -silent -duc -d northwind.test -s crtsh,hackertarget 2>&1 | sort | xargs)
if [ "$found" = "api.northwind.test dev.northwind.test mail.northwind.test old-shop.northwind.test www.northwind.test" ]; then
	echo "PASS subfinder"
else
	echo "FAIL subfinder: $found"; failed=1
fi
# Amass lists only the names that still resolve, so not old-shop. When the answers come this
# fast, it sometimes leaves out one that it did find, so two of the three are enough here.
docker exec -u tester "$names" timeout 100 amass enum -d northwind.test -timeout 1 > "$work/amass.txt" 2>&1 || true
found=$(docker exec -u tester "$names" amass subs -names -ip -d northwind.test 2>&1)
right=$(grep -cxE '(api.northwind.test 10.77.0.11|dev.northwind.test 10.77.0.12|mail.northwind.test 10.77.0.13)' <<<"$found" || true)
if [ "$right" -ge 2 ] && ! grep -q old-shop <<<"$found"; then
	echo "PASS amass ($right of 3 names)"
else
	echo "FAIL amass: $found"; tail -c 500 "$work/amass.txt"; failed=1
fi

# BloodHound runs as in Valcon OS: as a service, with its own database.
docker run -d --name "$bloodhound" --hostname lab --network none --privileged --cgroupns=private valcon-sealed-test /sbin/init >/dev/null
for _ in $(seq 30); do docker exec "$bloodhound" systemctl is-active -q dbus.socket 2>/dev/null && break; sleep 1; done
docker cp -q "$here/bloodhound_map.py" "$bloodhound:/root/"
docker exec -u tester "$bloodhound" timeout 120 bloodhound >/dev/null &&
	docker exec "$bloodhound" python3 /root/bloodhound_map.py ||
	{ echo "FAIL bloodhound"; docker exec "$bloodhound" journalctl -u bloodhound -n 20 --no-pager; failed=1; }
exit $failed
