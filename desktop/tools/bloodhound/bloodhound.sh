#!/bin/sh
# Start BloodHound and open it in the browser. "bloodhound stop" stops it again.
set -e
if [ "$1" = stop ]; then
	exec sudo systemctl stop bloodhound postgresql
fi
echo "Starting BloodHound. The first start takes a minute."
sudo systemctl start bloodhound
until curl -fso /dev/null http://127.0.0.1:8080/ui/login; do
	systemctl is-active --quiet bloodhound || { echo "BloodHound stopped. See: journalctl -u bloodhound" >&2; exit 1; }
	sleep 1
done
echo "BloodHound is at http://127.0.0.1:8080/"
echo "First login: user admin, password $(sudo sed -n 's/^bhe_default_admin_password=//p' /var/lib/bloodhound/first-login)"
echo "It asks you to choose your own password. Run \"bloodhound stop\" when you have finished."
[ -z "$DISPLAY$WAYLAND_DISPLAY" ] || xdg-open http://127.0.0.1:8080/ >/dev/null 2>&1 &
