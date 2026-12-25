#!/bin/sh
# Which kernels may load a module with a known hole. It loads nothing.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)/includes/usr/lib
guard=$here/valcon/module-guard
bad=0
expect() {
	answer=out
	! "$guard" "$1" "$3" || answer=in
	[ "$answer" = "$2" ] && echo "PASS  $1 $3 $2" || { echo "FAIL  $1 $3 is $answer, not $2"; bad=1; }
}
for module in tls af_key rxrpc; do
	for version in 7.3.4+deb13-amd64 7.3.8+deb13-amd64 7.2.12+deb13-amd64 6.18.5+deb13-amd64; do expect $module out $version; done
	for version in 6.12.122+deb13-amd64 6.12.130+deb13-amd64 7.3.9+deb13-amd64 7.3.10+deb13-amd64 7.4.0+deb13-amd64 7.10.2+deb13-amd64 8.0.1+deb13-amd64; do expect $module in $version; done
done
for module in tls af_key; do expect $module out 6.12.121+deb13-amd64; done
expect rxrpc in 6.12.121+deb13-amd64    # Linux 6.12 never had this hole
! "$guard" ext4 7.3.4 2>/dev/null && echo "PASS  an unknown module is refused" || { echo "FAIL  an unknown module got an answer"; bad=1; }
for module in tls af_key rxrpc; do
	cat "$here"/modprobe.d/valcon-*.conf | grep -q "^install $module /usr/lib/valcon/module-guard $module\$" || { echo "FAIL  modprobe doesn't ask the guard for $module"; bad=1; }
	grep -q "^for module in .*\b$module\b.*; do\$" "$here/../../../../../packaging/valcon-system.postinst" || { echo "FAIL  the update leaves a loaded $module in"; bad=1; }
done
exit $bad
