#!/bin/sh
# Leave the finished system's package lists so that every build of the same commit has the same ones.
# build.sh runs this in its build chroot, after the system is complete and before it is packed.
#
#   finish-apt.sh ROOT [SNAPSHOT]
#
# With SNAPSHOT, the system was built from Debian's archive of the past. Its lists stay as they were then,
# but under the name of Debian's normal server, which the system uses from now on.
set -eu
root=$1 snapshot=${2:-}
cd "$root"
if [ -n "$snapshot" ]; then
	old=snapshot.debian.org/archive
	sed -i "s,http://$old/\(debian\|debian-security\)/$snapshot/\?\( \|$\),http://deb.debian.org/\1\2," etc/apt/sources.list
	for list in var/lib/apt/lists/snapshot.debian.org_archive_*; do
		new=$(basename "$list" | sed "s,^snapshot.debian.org_archive_\(debian\|debian-security\)_${snapshot}_,deb.debian.org_\1_,")
		mv "$list" "var/lib/apt/lists/$new"
	done
	rm etc/apt/apt.conf.d/snapshot.conf
	left=$(grep -rl "$old" etc/apt || true)$(find var/lib/apt/lists -name 'snapshot*')
	[ -z "$left" ] || { echo "finish-apt.sh: these still name the snapshot: $left" >&2; exit 1; }
fi
# See build.sh. The installed system may turn Valcon's update source on.
rm var/lib/valcon/updates-auto-enabled
rmdir --ignore-fail-on-non-empty var/lib/valcon
# apt keeps the time of this file in its cache.
touch -d "@$SOURCE_DATE_EPOCH" var/lib/dpkg/status
rm -f var/cache/apt/*.bin
chroot . apt-cache gencaches
