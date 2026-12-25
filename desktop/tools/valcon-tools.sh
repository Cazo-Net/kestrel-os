#!/bin/sh
# valcon-tools            list the attack surface tools in this system
# valcon-tools NAME       what a tool is for, with a few commands to start from
# valcon-tools test       check that they work, against targets on this machine only
share=/usr/share/valcon-tools
[ "$1" != test ] || { shift; exec python3 $share/test.py "$@"; }
if [ -n "$1" ]; then
	awk -v name="$1" '
		/^#/ || !NF { next }
		FILENAME ~ /tools.list$/ {
			split($0, part, "|")
			if (part[2] == name && part[1] != "Data") { found = 1; print name ": " part[8] "\n" }
			next
		}
		{
			split($0, part, "|")
			if (part[1] != name) next
			if (!shown++) print "To start, with your own target in place of the example:\n"
			# The command is the rest of the line, because it can contain a pipe.
			print "  " substr($0, length(part[1] part[2]) + 3) "\n      " part[2]
		}
		END {
			if (!found) { print "There is no tool " name " here. \"valcon-tools\" lists them all." > "/dev/stderr"; exit 1 }
			# BloodHound has no options; it would start.
			if (name != "bloodhound") print "\nAll options: " name " --help"
			else print ""
		}' $share/tools.list $share/examples.list || exit
else
	awk -F'|' '!/^#/ && NF && $1 != "Data" {
		if ($1 != stage) { stage = $1; print (n++ ? "\n" : "") stage }
		printf "  %-14s %s\n", $2, $8
	}' $share/tools.list
	echo
	echo "\"valcon-tools NAME\" shows how to start with one of them."
fi
echo "Test only systems that you have written permission to test."
