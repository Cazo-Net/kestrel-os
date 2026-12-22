#!/bin/sh
# Run each test in its own throwaway Debian 13 container, several at a time.
# APT_PROXY is an optional HTTP proxy for package downloads.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
logs=$(mktemp -d)
docker build -q -t valcon-gaming-test --network host --build-arg "APT_PROXY=${APT_PROXY:-}" - >/dev/null <<'END'
FROM debian:trixie
ARG APT_PROXY
RUN [ -z "$APT_PROXY" ] || echo "Acquire::http::Proxy \"$APT_PROXY\";" > /etc/apt/apt.conf.d/99proxy; \
	echo 'APT::Install-Recommends "false";' > /etc/apt/apt.conf.d/50valcon; \
	echo force-unsafe-io > /etc/dpkg/dpkg.cfg.d/fast; \
	apt-get update && apt-get install -y python3 systemd-sysv dbus-user-session mesa-vulkan-drivers fontconfig procps cron && \
	useradd --create-home worker && echo secret > /home/worker/client.txt && chmod 644 /home/worker/client.txt
END
tests=${*:-$(sed -n 's/^    def \(test_[a-z0-9_]*\).*/\1/p' "$here/tests/test_gaming.py")}
printf '%s\n' $tests | xargs -P 4 -I{} sh -c '
	if docker run --rm --network host -v "$1/includes:/includes:ro" -v "$1/tests:/tests:ro" valcon-gaming-test \
		sh -c "cp -r /includes/. / && python3 -B /tests/test_gaming.py Gaming.{}" > "$2/{}.log" 2>&1
	then echo "PASS {}"; else echo "FAIL {}, see $2/{}.log"; exit 1; fi' sh "$here" "$logs"
