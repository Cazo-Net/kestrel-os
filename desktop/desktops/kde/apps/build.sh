#!/bin/sh
# Build one of KDE's programs as a Debian 13 package with a window in Valcon's look, inside a Debian 13 root.
#
#   build.sh PROGRAM OUTPUT_DIR        PROGRAM is one of the folders beside this file
#
# See README.md. look.h, look.cpp and shape.h, the shapes that all of Valcon's own apps share, have to lie
# beside this file. desktop/build.sh puts them there and runs this in its build chroot. It changes the system
# it runs in, so do not run it on your own machine. The source comes from a dated Debian snapshot, and apt
# checks its signature.
set -eu

snapshot=20261220T000000Z
program=$1
out=$2
case $program in
	ark) source=4:25.04.3-1+deb13u1 ;;
	gwenview) source=4:25.04.3-1 ;;
	kcalc) source=4:25.04.0-1 ;;
	kde-spectacle) source=4:6.3.5-2 ;;
	*) echo "No such program: $program" >&2; exit 1 ;;
esac
# Higher than Debian's version, and lower than any that Debian can give to an update.
version=$source+~valcon4

here=$(realpath "$(dirname "$0")")
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 DEB_BUILD_OPTIONS=noautodbgsym
[ "$(. /etc/os-release && echo "${VERSION_CODENAME:-}")" = trixie ] || { echo "Needs Debian 13" >&2; exit 1; }

list=/etc/apt/sources.list.d/valcon-kde-apps.list
{
	echo "deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian/$snapshot trixie main"
	echo "deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian-security/$snapshot trixie-security main"
} > "$list"
src=/tmp/valcon-build	# always the same, because its name ends up in compiled programs
rm -rf "$src"
mkdir "$src"
trap 'rm -rf "$list" "$src"' EXIT
chmod 755 "$src"
cd "$src"
apt-get update
apt-get install -y --no-install-recommends build-essential fakeroot
apt-get source "$program=$source"
cd "$program"-*/
apt-get build-dep -y --no-install-recommends ./

cp -r "$here/$program/new/." ./
mkdir -p valcon
cp "$here/look.h" "$here/look.cpp" "$here/shape.h" valcon/
patch -p1 --no-backup-if-mismatch < "$here/$program/window.patch"
{
	printf '%s (%s) trixie; urgency=medium\n\n' "$program" "$version"
	printf "  * A window in Valcon's look.\n\n"
	printf ' -- CAZO NET <noreply@github.com>  Wed, 23 Dec 2026 12:00:00 +0000\n\n'
	cat debian/changelog
} > changelog.new
mv changelog.new debian/changelog

# This runs the program's own tests and Valcon's.
dpkg-buildpackage -B -us -uc
mkdir -p "$out"
cp "../${program}_"*.deb "$out/"
ls -l "$out"
