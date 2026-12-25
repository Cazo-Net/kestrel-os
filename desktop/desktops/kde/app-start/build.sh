#!/bin/sh
# Build three parts of KDE that every Qt program loads, with patches that make programs open
# sooner and need less memory, and the file dialog of Firefox with a fix, as Debian 13 packages
# inside a Debian 13 root. See README.md.
#
#   build.sh OUTPUT_DIR
#
# The versions are higher than Debian's own and lower than any version that Debian can give to
# an update, so an update from Debian replaces a package. Programs then work as before, and only
# start more slowly.
#
# desktop/build.sh runs this in its build chroot. It changes the system it runs in, so do not run
# it on your own machine. The source comes from a dated Debian snapshot, and apt checks its
# signature.
set -eu

snapshot=20261220T000000Z
# The time of the files in the packages. That of the changelog below came later than the first builds.
export SOURCE_DATE_EPOCH=1798000000

here=$(realpath "$(dirname "$0")")
out=$1
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 DEB_BUILD_OPTIONS=noautodbgsym
[ "$(. /etc/os-release && echo "${VERSION_CODENAME:-}")" = trixie ] || { echo "Needs Debian 13" >&2; exit 1; }

list=/etc/apt/sources.list.d/valcon-app-start.list
echo "deb-src [check-valid-until=no] http://snapshot.debian.org/archive/debian/$snapshot trixie main" > "$list"
src=/tmp/valcon-build	# always the same, because its name ends up in compiled programs
rm -rf "$src"
mkdir "$src"
trap 'rm -rf "$list" "$src"' EXIT
chmod 755 "$src"
apt-get update
apt-get install -y --no-install-recommends build-essential fakeroot
mkdir -p "$out"

# build SOURCE VERSION CHANGE PACKAGE...
build() {
	source=$1 version=$2 change=$3
	shift 3
	mkdir "$src/$source"
	cd "$src/$source"
	apt-get source "$source=$version"
	cd "$source"-*/
	apt-get build-dep -y --no-install-recommends ./
	mkdir -p debian/patches
	cp "$here/$source.patch" debian/patches/valcon.patch
	echo valcon.patch >> debian/patches/series
	patch -p1 < debian/patches/valcon.patch
	{
		printf '%s (%s+~valcon1) trixie; urgency=medium\n\n' "$source" "$version"
		printf '  * %s\n\n' "$change"
		printf ' -- CAZO NET <noreply@github.com>  Fri, 25 Dec 2026 12:00:00 +0000\n\n'
		cat debian/changelog
	} > changelog.new
	mv changelog.new debian/changelog
	[ "$source" != plasma-integration ] ||
		echo 'usr/lib/*/qt6/plugins/plasma-integration/*.so' >> debian/plasma-integration.install
	# The packages with only data, such as the wallpapers, stay Debian's own.
	sed -i "s/^\(.*\(cursor-theme\|wallpaper\|-data\)\) (= [^)]*)/\1 (>= $version)/" debian/control
	# Packages for compiling KDE programs need these in exactly Debian's version.
	sed -i "s/^Package: \(libkf6icon\(themes\|widgets\)6\)$/&\nProvides: \1 (= $version)/" debian/control
	dpkg-buildpackage -B -us -uc
	for package; do
		cp ../"$package"_*.deb "$out/"
	done
}

# Only the packages that Valcon has installed.
build breeze 4:6.3.5-1 "Do not load Qt Quick into every program." breeze kde-style-breeze kwin-style-breeze
build plasma-integration 6.3.6-1 "Load the parts for files and for Qt Quick only where they are needed." \
	plasma-integration
build kf6-kiconthemes 6.13.0-2 "Load one picture plugin for an SVG icon, not all of them." \
	libkf6iconthemes6 libkf6iconwidgets6
build xdg-desktop-portal-kde 6.3.5-1 "Offer the documents to save in when a program names no folder." \
	xdg-desktop-portal-kde
ls -l "$out"
