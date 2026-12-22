#!/bin/sh
# List the attack surface tools in this system: stage, command and purpose.
awk -F'|' '!/^#/ && NF && $1 != "Data" {
	if ($1 != stage) { stage = $1; print (n++ ? "\n" : "") stage }
	printf "  %-14s %s\n", $2, $8
}' /usr/share/valcon-tools/tools.list
echo
echo "Test only systems that you have written permission to test."
