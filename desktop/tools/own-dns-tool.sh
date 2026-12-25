#!/bin/sh
# Run @COMMAND@ with this computer's own DNS servers, not with public ones.
@OWN_DNS@
exec /usr/lib/valcon/@COMMAND@ ${dns:+-r "$dns"} "$@"
