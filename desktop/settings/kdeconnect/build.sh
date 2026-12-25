#!/bin/sh
# Build KDE Connect, which the phone link uses, as Debian 13 packages with fixes, inside a Debian 13 root.
#
#   build.sh OUTPUT_DIR
#
# pairing.patch says what they are for. The version is higher than Debian's 25.04.2-1+deb13u1 and
# lower than any version that Debian can give to an update, so an update from Debian replaces these
# packages. Pairing can then hang again, until Debian has the fix too.
#
# desktop/build.sh runs this in its build chroot. It changes the system it runs in, so do
# not run it on your own machine. The source comes from a dated Debian snapshot, and apt
# checks its signature.
set -eu

snapshot=20261220T000000Z
source=25.04.2-1+deb13u1
version=25.04.2-1+deb13u1+valcon1

here=$(realpath "$(dirname "$0")")
out=$1
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8
[ "$(. /etc/os-release && echo "${VERSION_CODENAME:-}")" = trixie ] || { echo "Needs Debian 13" >&2; exit 1; }

list=/etc/apt/sources.list.d/valcon-kdeconnect.list
echo "deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian/$snapshot trixie main" > "$list"
src=/tmp/valcon-build	# always the same, because its name ends up in compiled programs
rm -rf "$src"
mkdir "$src"
trap 'rm -rf "$list" "$src"' EXIT
chmod 755 "$src"
cd "$src"
apt-get update
apt-get install -y --no-install-recommends build-essential fakeroot
apt-get source "kdeconnect=$source"
cd kdeconnect-*/
apt-get build-dep -y --no-install-recommends ./

cp "$here/pairing.patch" debian/patches/
echo pairing.patch >> debian/patches/series
patch -p1 < debian/patches/pairing.patch
{
	printf 'kdeconnect (%s) trixie; urgency=medium\n\n' "$version"
	printf '  * Pair at the first try.\n'
	printf '  * Build without Bluetooth.\n'
	printf '  * Do not pass on changes of state that are none (CVE-2026-111426).\n\n'
	printf ' -- CAZO NET <noreply@github.com>  Wed, 23 Dec 2026 12:00:00 +0000\n\n'
	cat debian/changelog
} > changelog.new
mv changelog.new debian/changelog

dpkg-buildpackage -B -us -uc
mkdir -p "$out"
cp ../kdeconnect_*.deb ../kdeconnect-libs_*.deb ../qml6-module-org-kde-kdeconnect_*.deb "$out/"
ls -l "$out"
