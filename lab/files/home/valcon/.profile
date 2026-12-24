export PATH="/opt/wine/bin:$PATH"
if [ "$(tty)" = /dev/tty1 ] && [ -z "$DISPLAY" ]; then
	exec startx > "$HOME/.xsession.log" 2>&1
fi
