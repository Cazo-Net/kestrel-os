#!/bin/sh
# Build ClamAV 1.4.7 as Debian 13 packages, inside a Debian 13 root.
#
#   build.sh OUTPUT_DIR
#
# ClamAV 1.4.7 fixes flaws that a crafted file can use against the scanner, and Debian 13
# still has 1.4.6. This puts Debian's own 1.4.7 source into Debian 13's packaging. The
# version is lower than any that Debian will give to 1.4.7 for Debian 13, so Debian's
# package replaces this one when it comes. Then remove this folder and its part of
# desktop/build.sh.
#
# desktop/build.sh runs this in its build chroot. It changes the system it runs in, so do
# not run it on your own machine. Sources come from a dated Debian snapshot, and apt
# checks their signatures.
set -eu

snapshot=20261220T000000Z
source=1.4.7+dfsg-3                 # forky
packaging=1.4.6+dfsg-1~deb13u1      # trixie
version=1.4.7+dfsg-0~valcon1

out=$1
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
[ "$(. /etc/os-release && echo "${VERSION_CODENAME:-}")" = trixie ] || { echo "Needs Debian 13" >&2; exit 1; }

list=/etc/apt/sources.list.d/valcon-clamav.list
for suite in trixie forky; do
	echo "deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian/$snapshot $suite main"
done > "$list"
src=/tmp/valcon-build	# always the same, because its name ends up in compiled programs
rm -rf "$src"
mkdir "$src"
trap 'rm -rf "$list" "$src"' EXIT
chmod 755 "$src"
cd "$src"
apt-get update
apt-get install -y --no-install-recommends build-essential fakeroot
mkdir new old
(cd new && apt-get source "clamav=$source")
(cd old && apt-get source "clamav=$packaging" && cd clamav-*/ && apt-get build-dep -y --no-install-recommends ./)

# Debian's rules stop the build when these two are not raised with the version.
mv new/clamav-*/ build
rm -rf build/debian
cp -r old/clamav-*/debian build/
cd build
sed -i 's/CL_FLEVEL 216/CL_FLEVEL 217/' debian/rules
sed -i 's/ 1\.4\.6$/ 1.4.7/' debian/libclamav12.symbols
{
	printf 'clamav (%s) trixie; urgency=high\n\n' "$version"
	printf '  * Debian source %s with the packaging of %s.\n\n' "$source" "$packaging"
	printf ' -- CAZO NET <noreply@github.com>  Tue, 22 Dec 2026 12:00:00 +0000\n\n'
	cat debian/changelog
} > changelog.new
mv changelog.new debian/changelog

# This runs ClamAV's own tests too.
dpkg-buildpackage -b -us -uc
mkdir -p "$out"
for p in clamav clamav-base clamav-freshclam libclamav12; do
	cp ../"$p"_*.deb "$out/"
done
ls -l "$out"
