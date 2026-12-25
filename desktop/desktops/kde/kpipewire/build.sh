#!/bin/sh
# Build KDE's KPipeWire library as a Debian 13 package with one fix, inside a Debian 13 root.
#
#   build.sh OUTPUT_DIR
#
# Screenshot records the screen with it. Ending a recording could hang, and the recording was
# lost. recording-end.patch says why. KDE's newest version had the same fault in December 2026.
#
# The version is higher than Debian's 6.3.6-1 and lower than any version that Debian can give
# to an update, so an update from Debian replaces this package.
#
# desktop/build.sh runs this in its build chroot. It changes the system it runs in, so do
# not run it on your own machine. The source comes from a dated Debian snapshot, and apt
# checks its signature.
set -eu

snapshot=20261220T000000Z
source=6.3.6-1
version=6.3.6-1+~valcon1

here=$(realpath "$(dirname "$0")")
out=$1
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 DEB_BUILD_OPTIONS=noautodbgsym
[ "$(. /etc/os-release && echo "${VERSION_CODENAME:-}")" = trixie ] || { echo "Needs Debian 13" >&2; exit 1; }

list=/etc/apt/sources.list.d/valcon-kpipewire.list
echo "deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian/$snapshot trixie main" > "$list"
src=/tmp/valcon-build	# always the same, because its name ends up in compiled programs
rm -rf "$src"
mkdir "$src"
trap 'rm -rf "$list" "$src"' EXIT
chmod 755 "$src"
cd "$src"
apt-get update
apt-get install -y --no-install-recommends build-essential fakeroot
apt-get source "kpipewire=$source"
cd kpipewire-*/
apt-get build-dep -y --no-install-recommends ./

cp "$here/recording-end.patch" debian/patches/
echo recording-end.patch >> debian/patches/series
patch -p1 < debian/patches/recording-end.patch
{
	printf 'kpipewire (%s) trixie; urgency=medium\n\n' "$version"
	printf '  * Do not hang when a recording ends.\n\n'
	printf ' -- CAZO NET <noreply@github.com>  Thu, 24 Dec 2026 12:00:00 +0000\n\n'
	cat debian/changelog
} > changelog.new
mv changelog.new debian/changelog

# With -b, because the libraries need libkpipewire-data in exactly their own version.
dpkg-buildpackage -b -us -uc
rm ../libkpipewire-dev_*.deb	# only for compiling
mkdir -p "$out"
cp ../*.deb "$out/"
ls -l "$out"
