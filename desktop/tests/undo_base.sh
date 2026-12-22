#!/bin/sh
# Unpack the small Debian system that undo_test.py installs. Needs root, for the chroot.
#   sudo ./undo_base.sh DIR        APT_PROXY as for build.sh
set -eu
dir=$1
mirror=${MIRROR:-http://deb.debian.org/debian}
http_proxy=${APT_PROXY:-} debootstrap --variant=minbase --keyring=/usr/share/keyrings/debian-archive-keyring.gpg \
	--include=systemd-sysv,udev,dbus,python3,initramfs-tools,cryptsetup-initramfs,btrfs-progs,busybox,libeatmydata1,e2fsprogs,dosfstools,fdisk,qemu-guest-agent,procps,kmod,apt-utils,libpam-systemd \
	trixie "$dir" "$mirror" "$(ls /usr/share/debootstrap/scripts/trixie 2>/dev/null || echo /usr/share/debootstrap/scripts/sid)"
trap 'umount "$dir/dev" "$dir/sys" "$dir/proc"' EXIT
for d in proc sys dev; do mount --bind /$d "$dir/$d"; done
[ -z "${APT_PROXY:-}" ] || echo "Acquire::http::Proxy \"$APT_PROXY\";" > "$dir/etc/apt/apt.conf.d/99proxy"
chroot "$dir" env -i PATH=/usr/sbin:/usr/bin DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 apt-get install -y --no-install-recommends \
	linux-image-amd64 grub-pc grub-efi-amd64-bin unattended-upgrades packagekit-tools
rm -f "$dir/etc/apt/apt.conf.d/99proxy"
