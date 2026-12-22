#!/bin/sh
# Build the Kestrel OS desktop preview ISO with Debian's live-build.
#
# live-build runs in a Debian 13 chroot under output-desktop/, so the result does not
# depend on the host's distribution. Nothing outside output-desktop/ is written.
#
#   sudo ./build.sh              build with KDE Plasma
#   sudo DESKTOP=name ./build.sh build with desktops/name/ instead
#
# TOOLS=1    add the attack surface tools in tools/ (about 1 GB more to download and store)
# MIRROR     Debian mirror (default http://deb.debian.org/debian)
# SECURITY   Debian security mirror (default http://deb.debian.org/debian-security)
# APT_PROXY  optional HTTP proxy for package downloads, used only during the build
set -eu

here=$(cd "$(dirname "$0")" && pwd)
top=$(dirname "$here")
out=$top/output-desktop
builder=$out/builder
work=$builder/work
version=$(cat "$top/VERSION")
desktop=${DESKTOP:-kde}
mirror=${MIRROR:-http://deb.debian.org/debian}
security=${SECURITY:-http://deb.debian.org/debian-security}
proxy=${APT_PROXY:-}
suite=trixie

[ "$(id -u)" = 0 ] || { echo "build.sh needs root, to create the build chroot" >&2; exit 1; }
[ -d "$here/desktops/$desktop" ] || { echo "No such desktop: $desktop" >&2; exit 1; }
command -v debootstrap >/dev/null || { echo "Install debootstrap first" >&2; exit 1; }
keyring=/usr/share/keyrings/debian-archive-keyring.gpg
[ -f "$keyring" ] || { echo "Install debian-archive-keyring first" >&2; exit 1; }

cleanup() {
	# live-build unmounts its own chroot, except when it is interrupted.
	for m in $(awk -v b="$builder/" 'index($2, b) == 1 {print $2}' /proc/mounts | sort -r); do
		umount "$m" || umount -l "$m"
	done
}
trap cleanup EXIT
trap 'exit 1' INT TERM

cleanup
mkdir -p "$out"
if [ ! -f "$builder/.ready" ]; then
	cleanup
	rm -rf --one-file-system "$builder"
	http_proxy=$proxy debootstrap --variant=minbase --keyring="$keyring" \
		"$suite" "$builder" "$mirror" "$(ls /usr/share/debootstrap/scripts/$suite 2>/dev/null || echo /usr/share/debootstrap/scripts/sid)"
	[ -z "$proxy" ] || echo "Acquire::http::Proxy \"$proxy\";" > "$builder/etc/apt/apt.conf.d/99proxy"
	chroot "$builder" apt-get update
	DEBIAN_FRONTEND=noninteractive chroot "$builder" apt-get install -y --no-install-recommends \
		live-build librsvg2-bin
	touch "$builder/.ready"
fi

mount -t proc proc "$builder/proc"
mount -t sysfs sysfs "$builder/sys"
mount --bind /dev "$builder/dev"
mount -t devpts devpts "$builder/dev/pts"

in_builder() { chroot "$builder" env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LC_ALL=C sh -c "cd /work && $1"; }

mkdir -p "$work"
[ ! -f "$work/config/common" ] || in_builder "lb clean"
rm -rf "$work/config" "$work/art"
cp -r "$here/art" "$work/art"

in_builder "lb config \
	--distribution $suite \
	--architectures amd64 \
	--archive-areas 'main non-free-firmware' \
	--mirror-bootstrap '$mirror' --mirror-chroot '$mirror' \
	--mirror-chroot-security '$security' \
	--mirror-binary http://deb.debian.org/debian \
	--mirror-binary-security http://deb.debian.org/debian-security \
	${proxy:+--apt-http-proxy '$proxy'} \
	--apt-recommends false \
	--firmware-chroot false --firmware-binary false \
	--binary-images iso-hybrid \
	--bootloaders 'grub-pc grub-efi' \
	--debian-installer none \
	--memtest none \
	--image-name kestrel-desktop \
	--iso-application 'Kestrel OS' --iso-publisher 'CAZO NET' --iso-volume KESTREL_OS \
	--bootappend-live 'boot=live components quiet splash username=kestrel user-fullname=Kestrel hostname=kestrel'"

# Assemble the configuration: shared parts, then the chosen desktop.
c=$work/config
for part in "$here/common" "$here/desktops/$desktop"; do
	cp "$part/packages.list" "$c/package-lists/$(basename "$part").list.chroot"
	mkdir -p "$c/includes.chroot"
	[ ! -d "$part/includes" ] || cp -r "$part/includes/." "$c/includes.chroot/"
	for h in "$part"/hooks/*.hook.chroot; do
		[ -f "$h" ] || continue
		sed "s/@VERSION@/$version/g" "$h" > "$c/hooks/normal/$(basename "$h")"
		chmod +x "$c/hooks/normal/$(basename "$h")"
	done
done

# The attack surface tools: our own packages, built in a chroot of their own because
# they need compilers, and a hook.
if [ "${TOOLS:-0}" = 1 ]; then
	[ -d "$out/tools" ] || { echo "Build the tools first, see tools/README.md" >&2; exit 1; }
	mkdir -p "$c/packages.chroot"
	cp "$out"/tools/*.deb "$c/packages.chroot/"
	cp "$here/tools/packages.list" "$c/package-lists/tools.list.chroot"
	cp "$here/tools/0600-tools.hook.chroot" "$c/hooks/normal/"
	chmod +x "$c/hooks/normal/0600-tools.hook.chroot"
fi

# Render the artwork.
i=$c/includes.chroot/usr/share
mkdir -p "$i/icons/hicolor/scalable/apps"
cp "$here/art/logo.svg" "$i/icons/hicolor/scalable/apps/kestrel.svg"
in_builder "rsvg-convert -w 256 art/logo.svg -o config/includes.chroot/usr/share/plymouth/themes/kestrel/logo.png"
for v in dark:Dark light:Light; do
	d=wallpapers/Kestrel${v#*:}
	mkdir -p "$i/$d/contents/images"
	in_builder "rsvg-convert art/wallpaper-${v%:*}.svg -o config/includes.chroot/usr/share/$d/contents/images/3840x2160.png"
	cat > "$i/$d/metadata.json" <<EOF
{ "KPlugin": { "Authors": [{ "Name": "CAZO NET" }], "Id": "Kestrel${v#*:}", "Name": "Kestrel ${v#*:}" } }
EOF
done

# Boot menu: live-build's own GRUB files with our theme and menu on top.
mkdir -p "$c/bootloaders"
cp -r "$builder/usr/share/live/build/bootloaders/grub-pc" "$c/bootloaders/"
cp -r "$here/bootloader/." "$c/bootloaders/grub-pc/"
sed -i "s/@VERSION@/$version/g" "$c/bootloaders/grub-pc/grub.cfg"
in_builder "rsvg-convert -w 1920 art/wallpaper-dark.svg -o config/bootloaders/grub-pc/splash.png"
rm -f "$c/bootloaders/grub-pc/splash.svg"

in_builder "lb build" 2>&1 | tee "$out/build.log"

iso=$out/kestrel-desktop-$version-amd64.iso
[ -f "$work/kestrel-desktop-amd64.hybrid.iso" ] || { echo "Build failed, see $out/build.log" >&2; exit 1; }
mv "$work/kestrel-desktop-amd64.hybrid.iso" "$iso"
cp "$work"/chroot.packages.live "$out/packages.txt" 2>/dev/null || true
(cd "$out" && sha256sum "$(basename "$iso")" > "$(basename "$iso").sha256")
ls -lh "$iso"
