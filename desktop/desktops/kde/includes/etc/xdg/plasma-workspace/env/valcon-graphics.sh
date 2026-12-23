# Plasma reads this before it starts the desktop. Without 3D acceleration, as in most virtual
# machines, OpenGL runs on the processor and takes most of it. KWin and Qt Quick each have a
# way to draw that is made for this case, and it is many times lighter.
# To choose yourself, set VALCON_GRAPHICS to "gpu" or "software" in /etc/environment.
if [ -z "$VALCON_GRAPHICS" ]; then
	# valcon-drawing.service has the answer, unless the desktop starts without a login.
	read -r VALCON_GRAPHICS 2>/dev/null </run/valcon-drawing || VALCON_GRAPHICS=$(/usr/lib/valcon/graphics-check)
	export VALCON_GRAPHICS
fi
rm -f "$XDG_RUNTIME_DIR/valcon-bars.env"
if [ "$VALCON_GRAPHICS" = software ]; then
	# The energy service also stops asking the screen for its brightness, ten times a second.
	export KWIN_COMPOSE=Q QT_QUICK_BACKEND=software POWERDEVIL_NO_DDCUTIL=1
	# KWin's magnifier can't draw this way: the picture would stand still until it is turned off.
	export XDG_CONFIG_DIRS="/usr/share/valcon/without-3d:${XDG_CONFIG_DIRS:-/etc/xdg}"
	# Only for the bars: other programs may draw in 3D. plasma-plasmashell.service reads it.
	echo QT_WAYLAND_CLIENT_BUFFER_INTEGRATION=none >"$XDG_RUNTIME_DIR/valcon-bars.env"
fi
