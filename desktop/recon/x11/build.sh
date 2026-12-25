#!/bin/sh
# Build xwayland-satellite as a Debian package, inside a Debian 13 root. Client mode uses it to show older
# programs, such as Burp Suite and ZAP, in a client's workspace.
#
#   fetch.py DIR; build.sh DIR OUTPUT_DIR
#
# Newer versions need a newer Rust than Debian 13 has. desktop/build.sh runs this in its build chroot. It
# changes the system it runs in, so do not run it on your own machine.
set -eu

here=$(realpath "$(dirname "$0")")
dir=$(realpath "$1")
out=$2
version=0.8.3-1~valcon1
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8
export SOURCE_DATE_EPOCH=1798000000	# fixed file times, so that every build gives the same package
[ "$(. /etc/os-release && echo "${VERSION_CODENAME:-}")" = trixie ] || { echo "Needs Debian 13" >&2; exit 1; }

apt-get update
apt-get install -y --no-install-recommends cargo clang libxcb1-dev libxcb-cursor-dev patch pkg-config
cd "$dir/source"
patch -p1 < "$here/java-focus-and-text.patch"
export RUSTFLAGS="--remap-path-prefix=$dir=/build"
cargo test --release --offline --locked --lib
cargo build --release --offline --locked

root=$dir/root
doc=$root/usr/share/doc/valcon-xwayland-satellite
mkdir -p "$root/DEBIAN" "$root/usr/lib/valcon-recon" "$doc" "$out"
install -s -m 755 target/release/xwayland-satellite "$root/usr/lib/valcon-recon/"
cp LICENSE "$doc/copyright"
cp "$here/java-focus-and-text.patch" "$doc/"
cat > "$root/DEBIAN/control" <<END
Package: valcon-xwayland-satellite
Version: $version
Architecture: amd64
Maintainer: CAZO NET <noreply@github.com>
Depends: libc6, libgcc-s1, libxcb1, libxcb-cursor0, xwayland (>= 2:23.1)
Section: x11
Priority: optional
Homepage: https://github.com/Supreeeme/xwayland-satellite
Description: X server windows in a client's sealed workspace
 xwayland-satellite with two fixes, for Client mode in Valcon Recon.
END
dpkg-deb --root-owner-group -b "$root" "$out/"
ls -l "$out"
