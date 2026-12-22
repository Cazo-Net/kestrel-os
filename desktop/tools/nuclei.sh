#!/bin/sh
# Run nuclei with the templates that Valcon OS packages. To use newer ones, download them
# to a folder of your own and name it:
#   export NUCLEI_TEMPLATES_DIR=$HOME/nuclei-templates; nuclei -update-templates
if [ -z "$NUCLEI_TEMPLATES_DIR" ]; then
	export NUCLEI_TEMPLATES_DIR=/usr/share/nuclei-templates
	set -- -disable-update-check "$@"
fi
exec /usr/lib/valcon/nuclei "$@"
