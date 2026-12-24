#!/bin/sh
xsetroot -solid '#0b0d10'
# Virtual machines often begin with a very small screen.
if [ "$(xrandr | sed -n 's/.*current \([0-9]*\) x.*/\1/p')" -lt 1280 ]; then
	screen=$(xrandr | awk '/ connected/ {print $1; exit}')
	for mode in 1440x900 1280x800 1280x720; do xrandr --output "$screen" --mode $mode 2>/dev/null && break; done
fi
xset s off -dpms
amixer -q sset Master 80% unmute 2>/dev/null
amixer -q sset PCM 90% unmute 2>/dev/null
dbus-update-activation-environment --systemd DISPLAY XAUTHORITY PATH 2>/dev/null
openbox &
# Windows' own background programs stay ready, so that the first Windows app opens quickly.
(sleep 3; wineserver -p; wine wineboot.exe) >/dev/null 2>&1 &
# If the home screen ever crashes, it comes back.
while :; do /usr/lib/valcon-lab/home.py; sleep 1; done
