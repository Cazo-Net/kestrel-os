#!/bin/sh
# The first program in a client's workspace. It starts the programs that are asked for on its
# input, and ends all of them when the input ends. See valcon_recon/sealed.py.
cd "$HOME"
cp -r --update=none /etc/skel/. .
cp -r --remove-destination /run/valcon-look/. .
[ -e client ] || [ -L client ] || ln -s /client client
# A bus of its own: programs here find each other, and nothing on the desktop.
DBUS_SESSION_BUS_ADDRESS=$(dbus-daemon --config-file=/run/valcon-bus.conf --fork --print-address)
export DBUS_SESSION_BUS_ADDRESS
if [ -x /usr/lib/valcon-recon/xwayland-satellite ]; then
	export DISPLAY=:77 _JAVA_AWT_WM_NONREPARENTING=1
	python3 -I -S /usr/lib/valcon-recon/x11.py >/dev/null 2>&1
fi
echo ready
exec >/dev/null 2>&1

while read -r app; do
	case $app in
	terminal) konsole -p "LocalTabTitleFormat=$VALCON_CLIENT: %d : %n" & ;;
	browser) firefox-esr & ;;
	zap) zaproxy & ;;
	burp) "$BURP_JAVA" -jar "$BURP_JAR" & ;;
	caido) WEBKIT_DISABLE_DMABUF_RENDERER=1 caido & ;;
	files) valcon-files --new-window "$HOME" & ;;
	esac
done

trap '' TERM
kill -TERM -1
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25; do
	set -- /proc/[0-9]*
	[ $# -gt 2 ] || break   # only this script and the sandbox's own first process are left
	sleep .2
done
