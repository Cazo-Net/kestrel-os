#!/bin/sh
# Boot the desktop ISO in an isolated QEMU virtual machine. No host disk is attached.
set -eu
top=$(cd "$(dirname "$0")/.." && pwd)
iso=${1:-$top/output-desktop/kestrel-desktop-$(cat "$top/VERSION")-amd64.iso}
accel="-accel tcg,thread=multi -cpu Nehalem"
[ ! -w /dev/kvm ] || accel="-accel kvm -cpu host"
exec qemu-system-x86_64 $accel -m "${MEM:-4G}" -smp "${CPUS:-4}" \
	-cdrom "$iso" -boot d \
	-device virtio-vga,xres=1920,yres=1080 -device virtio-tablet-pci \
	-nic user,model=virtio-net-pci
