#!/bin/sh
# Build KDE's KSvg library as a Debian 13 package with two fixes, inside a Debian 13 root.
#
#   build.sh OUTPUT_DIR
#
# KSvg draws the parts of the bars, menus and pop-ups from SVG files. It stores the
# pictures, but never used them again at the next start. stored-pictures.patch says why.
# With the fix, the bars need about a third less work to start. frame-colors.patch comes
# from a newer KSvg: without it, bars can keep the colors of the previous theme.
#
# The version is higher than Debian's 6.13.0-1 and lower than any version that Debian can
# give to an update, so an update from Debian replaces this package. The desktop then works
# as before, and only starts more slowly.
#
# desktop/build.sh runs this in its build chroot. It changes the system it runs in, so do
# not run it on your own machine. The source comes from a dated Debian snapshot, and apt
# checks its signature.
set -eu

snapshot=20261220T000000Z
source=6.13.0-1
version=6.13.0-1+~valcon1

here=$(realpath "$(dirname "$0")")
out=$1
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8
[ "$(. /etc/os-release && echo "${VERSION_CODENAME:-}")" = trixie ] || { echo "Needs Debian 13" >&2; exit 1; }

list=/etc/apt/sources.list.d/valcon-ksvg.list
echo "deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian/$snapshot trixie main" > "$list"
src=/tmp/valcon-build	# always the same, because its name ends up in compiled programs
rm -rf "$src"
mkdir "$src"
trap 'rm -rf "$list" "$src"' EXIT
chmod 755 "$src"
cd "$src"
apt-get update
apt-get install -y --no-install-recommends build-essential fakeroot
apt-get source "kf6-ksvg=$source"
cd kf6-ksvg-*/
apt-get build-dep -y --no-install-recommends ./

mkdir -p debian/patches
for fix in stored-pictures.patch frame-colors.patch; do
	cp "$here/$fix" debian/patches/
	echo "$fix" >> debian/patches/series
	patch -p1 < "debian/patches/$fix"
done
{
	printf 'kf6-ksvg (%s) trixie; urgency=medium\n\n' "$version"
	printf '  * Use the stored pictures at the next start.\n'
	printf '  * Keep the pictures of frames apart by their colors.\n\n'
	printf ' -- CAZO NET <noreply@github.com>  Tue, 22 Dec 2026 12:00:00 +0000\n\n'
	cat debian/changelog
} > changelog.new
mv changelog.new debian/changelog

# This runs KSvg's own tests too.
dpkg-buildpackage -B -us -uc
mkdir -p "$out"
cp ../libkf6svg6_*.deb "$out/"
ls -l "$out"
