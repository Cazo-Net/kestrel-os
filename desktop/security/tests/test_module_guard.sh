#!/bin/sh
# Which kernels may load a module with a known hole. It loads nothing.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)/includes/usr/lib
guard=$here/valcon/module-guard
bad=0
expect() {
	answer=out
	! "$guard" tls "$2" || answer=in
	[ "$answer" = "$1" ] && echo "PASS  $2 $1" || { echo "FAIL  $2 is $answer, not $1"; bad=1; }
}
for version in 6.12.121+deb13-amd64 7.3.4+deb13-amd64 7.3.8+deb13-amd64 7.2.12+deb13-amd64 6.18.5+deb13-amd64; do expect out $version; done
for version in 6.12.122+deb13-amd64 6.12.130+deb13-amd64 7.3.9+deb13-amd64 7.3.10+deb13-amd64 7.4.0+deb13-amd64 7.10.2+deb13-amd64 8.0.1+deb13-amd64; do expect in $version; done
! "$guard" ext4 7.3.4 2>/dev/null && echo "PASS  an unknown module is refused" || { echo "FAIL  an unknown module got an answer"; bad=1; }
grep -q '^install tls /usr/lib/valcon/module-guard tls$' "$here/modprobe.d/valcon-tls.conf" || { echo "FAIL  modprobe doesn't ask the guard"; bad=1; }
exit $bad
