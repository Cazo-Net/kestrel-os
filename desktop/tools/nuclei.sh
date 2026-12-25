#!/bin/sh
# Run nuclei with the templates that Valcon OS packages. To use newer ones, download them
# to a folder of your own and name it:
#   export NUCLEI_TEMPLATES_DIR=$HOME/nuclei-templates; nuclei -update-templates
if [ -z "$NUCLEI_TEMPLATES_DIR" ]; then
	export NUCLEI_TEMPLATES_DIR=/usr/share/nuclei-templates
	set -- -disable-update-check "$@"
fi
# To find hidden callbacks, nuclei uses public servers (oast.*), which then see the client's
# host names. Only do that when asked: NUCLEI_CALLBACKS=1, or -iserver with your own server.
case " $* " in
	*" -iserver"*|*" -interactsh-server"*) ;;
	*) [ -n "$NUCLEI_CALLBACKS" ] || set -- -no-interactsh "$@" ;;
esac
# Browser checks use Valcon's Chromium. Without this, nuclei downloads one.
case " $* " in *" -headless "*|*" --headless "*) set -- -system-chrome "$@" ;; esac
@OWN_DNS@
[ -n "$dns" ] || exec /usr/lib/valcon/nuclei "$@"
# Nuclei wants a file. This one is only open for it, so nothing is left behind.
exec /usr/lib/valcon/nuclei -r /dev/fd/9 "$@" 9<<-END
	$(echo "$dns" | tr , '\n')
END
