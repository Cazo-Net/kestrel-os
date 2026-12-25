#!/bin/sh
# Run @COMMAND@ with this computer's own DNS servers, not with public ones.
@OWN_DNS@
# The options that need a browser use Valcon's Chromium. Without this, the program downloads one.
browser=
for option; do
	case "@COMMAND@ $option" in
		"httpx -ss"|"httpx --ss"|"httpx -screenshot"|"httpx --screenshot"|\
		"katana -hl"|"katana --hl"|"katana -headless"|"katana --headless"|\
		"katana -hh"|"katana --hh"|"katana -hybrid"|"katana --hybrid") browser=-system-chrome ;;
	esac
done
exec /usr/lib/valcon/@COMMAND@ ${dns:+-r "$dns"} $browser "$@"
