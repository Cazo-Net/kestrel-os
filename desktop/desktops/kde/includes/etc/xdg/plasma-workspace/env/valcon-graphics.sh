# Plasma reads this before it starts the desktop. Without 3D acceleration, as in most virtual
# machines, OpenGL runs on the processor and takes most of it. KWin and Qt Quick each have a
# way to draw that is made for this case, and it is many times lighter.
# To choose yourself, set VALCON_GRAPHICS to "gpu" or "software" in /etc/environment.
if [ -z "$VALCON_GRAPHICS" ]; then
	# No answer means that OpenGL does not work at all.
	case $(timeout 10 eglinfo -B -p surfaceless 2>/dev/null | grep -i 'renderer') in
	'' | *llvmpipe* | *softpipe* | *swrast*) VALCON_GRAPHICS=software ;;
	*) VALCON_GRAPHICS=gpu ;;
	esac
	export VALCON_GRAPHICS
fi
if [ "$VALCON_GRAPHICS" = software ]; then
	export KWIN_COMPOSE=Q QT_QUICK_BACKEND=software
fi
