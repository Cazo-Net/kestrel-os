#!/bin/sh
# A service whose account is missing doesn't start: no Wi-Fi, no Bluetooth. So each account that a service here runs
# as must be made in an image and by an update, before systemd reads the services again. It changes nothing.
set -eu
top=$(cd "$(dirname "$0")/../../.." && pwd)
files=$top/desktop/security/includes/usr
post=$top/packaging/valcon-system.postinst
bad=0 seen=0
fail() { echo "FAIL  $1"; bad=1; }
line() { grep -nE "$1" "$post" | head -n 1 | cut -d: -f1; }
for unit in "$files"/lib/systemd/system/*.service.d/50-valcon-sandbox.conf; do
	user=$(sed -n 's/^User=//p' "$unit")
	[ -n "$user" ] || continue
	seen=$((seen + 1))
	grep -q "^u $user " "$files/lib/sysusers.d/$user.conf" || fail "$user is in no file for systemd-sysusers"
	grep -q "<policy user=\"$user\">" "$files/share/dbus-1/system.d/$user.conf" || fail "$user may not offer its service"
	grep -qE "^systemd-sysusers .*\b$user\.conf" "$top"/desktop/security/hooks/*.hook.chroot || fail "an image has no $user"
	made=$(line "^systemd-sysusers .*\b$user\.conf") again=$(line 'systemctl daemon-reload')
	[ "${made:-9999}" -lt "$again" ] || fail "an update makes $user too late or not at all"
done
[ $seen -gt 0 ] || fail "no service has an account of its own"
[ $bad = 0 ] && echo "PASS  $seen services have an account of their own, in an image and after an update"
exit $bad
