#!/bin/sh
# Make ready-made virtual machines for VMware and VirtualBox from a Valcon image.
#
#   sudo ./build-vm.sh [ISO]     default: the image that ../build.sh made
#
# Both machines get the same disk: the system of the image, installed, without a password.
# Writes valcon-VERSION-vmware.zip and valcon-VERSION-virtualbox.ova to output-desktop/.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
top=$(dirname "$(dirname "$here")")
out=$top/output-desktop
version=$(cat "$top/VERSION")
iso=$(realpath "${1:-$out/valcon-desktop-$version-amd64.iso}")
work=$out/vm
root=$work/root
size=64G

[ "$(id -u)" = 0 ] || { echo "build-vm.sh needs root, to mount the new disk" >&2; exit 1; }
for t in xorriso unsquashfs sfdisk mkfs.ext4 qemu-img zip; do
	command -v $t >/dev/null || { echo "Install $t first" >&2; exit 1; }
done

disk='' part=''
cleanup() {
	for m in $(awk -v r="$root" '$2 == r || index($2, r "/") == 1 {print $2}' /proc/mounts | sort -r); do
		umount "$m" || umount -l "$m"
	done
	rm -f /dev/valcon-root
	[ -z "$part" ] || losetup -d "$part"
	[ -z "$disk" ] || losetup -d "$disk"
	disk='' part=''
}
trap cleanup EXIT
trap 'exit 1' INT TERM

cleanup
rm -rf --one-file-system "$work"
mkdir -p "$root" "$work/Valcon"
xorriso -osirrox on -indev "$iso" -extract /live/filesystem.squashfs "$work/filesystem.squashfs" 2>/dev/null

# One partition, starting at 1 MiB. It gets a loop device of its own, because loop devices
# don't show partitions everywhere.
truncate -s $size "$work/disk.raw"
echo 'start=2048, type=83, bootable' | sfdisk -q --label dos "$work/disk.raw"
disk=$(losetup --find --show "$work/disk.raw")
part=$(losetup --find --show --offset 1048576 "$work/disk.raw")
# Write the empty tables now. Linux would do it in the machine, which makes its disk file grow.
mkfs.ext4 -q -L valcon -E lazy_itable_init=0,lazy_journal_init=0 "$part"
# GRUB leaves Linux out of its menu when the system is on something named /dev/loop*.
mknod /dev/valcon-root b $(stat -c '0x%t 0x%T' "$part")
mount /dev/valcon-root "$root"
unsquashfs -quiet -no-progress -force -dest "$root" "$work/filesystem.squashfs"
rm "$work/filesystem.squashfs"
[ -x "$root/usr/share/valcon/finish-install" ] || { echo "This image has no installer: $iso" >&2; exit 1; }
cp -r "$here/includes/." "$root/"
cp "$here/setup-disk.sh" "$root/tmp/"

mount -t proc proc "$root/proc"
mount -t sysfs sysfs "$root/sys"
mount --bind /dev "$root/dev"
mount -t devpts devpts "$root/dev/pts"
mount -t tmpfs tmpfs "$root/run"
# GRUB names the disk by its UUID only if this link exists. udev makes it, where there is one.
uuid=$(blkid -s UUID -o value "$part")
[ -e "/dev/disk/by-uuid/$uuid" ] || { mkdir -p /dev/disk/by-uuid; ln -s "$part" "/dev/disk/by-uuid/$uuid"; }
chroot "$root" env -i /tmp/setup-disk.sh "$disk" "$uuid" > "$out/build-vm.log" 2>&1 &&
	grep -q "root=UUID=$uuid" "$root/boot/grub/grub.cfg" ||
	{ tail -n 20 "$out/build-vm.log" >&2; echo "Setting up the disk failed, see $out/build-vm.log" >&2; exit 1; }
rm -f "/dev/disk/by-uuid/$uuid" "$root/tmp/setup-disk.sh"
fstrim "$root"
cleanup

# VMware opens a folder with a settings file and a disk.
vmware() {
	qemu-img convert -O vmdk -o subformat=monolithicSparse,adapter_type=lsilogic "$work/disk.raw" "$work/Valcon/Valcon.vmdk"
	sed "s/@VERSION@/$version/g" "$here/Valcon.vmx" > "$work/Valcon/Valcon.vmx"
	cd "$work"
	rm -f "$out/valcon-$version-vmware.zip"
	zip -qr "$out/valcon-$version-vmware.zip" Valcon
}

# VirtualBox imports one file: a tar archive with the settings first, then the packed disk.
virtualbox() {
	qemu-img convert -O vmdk -o subformat=streamOptimized "$work/disk.raw" "$work/valcon-disk.vmdk"
	sed -e "s/@VERSION@/$version/g" -e "s/@DISK_UUID@/$(cat /proc/sys/kernel/random/uuid)/g" \
		-e "s/@MACHINE_UUID@/$(cat /proc/sys/kernel/random/uuid)/g" "$here/Valcon.ovf" > "$work/valcon.ovf"
	cd "$work"
	sha256sum --tag valcon.ovf valcon-disk.vmdk > valcon.mf
	tar --format=ustar --owner=0 --group=0 -cf "$out/valcon-$version-virtualbox.ova" valcon.ovf valcon-disk.vmdk valcon.mf
}

vmware & first=$!
virtualbox & second=$!
wait $first
wait $second

rm -rf "$work"
cd "$out"
for f in "valcon-$version-vmware.zip" "valcon-$version-virtualbox.ova"; do
	sha256sum "$f" > "$f.sha256"
	ls -lh "$f"
done
