#!/bin/sh
# Boot the built image in QEMU with a serial console. Extra arguments go to QEMU.
# Disk changes are discarded on exit. Set KESTREL_PERSIST=1 to keep them.
set -eu
images=${KESTREL_IMAGES:-$(cd "$(dirname "$0")/.." && pwd)/output/images}
snapshot=on
[ "${KESTREL_PERSIST:-0}" = 1 ] && snapshot=off
accel=tcg
[ -w /dev/kvm ] && accel=kvm

exec qemu-system-x86_64 -M pc -accel "$accel" -m "${KESTREL_MEM:-512}" -smp 2 \
	-kernel "$images/bzImage" \
	-append "root=/dev/vda rootwait console=tty1 console=ttyS0" \
	-drive "file=$images/rootfs.ext2,if=virtio,format=raw,snapshot=$snapshot" \
	-nic user,model=virtio-net-pci \
	-device virtio-rng-pci \
	-nographic "$@"
