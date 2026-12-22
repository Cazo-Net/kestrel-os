#!/bin/sh
# Make a Valcon that runs from an external SSD, on a computer that keeps its own system.
#
#   sudo ./build-ssd.sh [ISO]     default: the image that ../build.sh made
#
# Writes valcon-VERSION-ssd.img.xz to output-desktop/. balenaEtcher or Rufus writes that file to
# the SSD. The first start makes the owner's account, encrypts the disk and uses all of it, as in
# the ready-made virtual machines, see ../setup/README.md.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
top=$(dirname "$(dirname "$here")")
out=$top/output-desktop
version=$(cat "$top/VERSION")
iso=$(realpath "${1:-$out/valcon-desktop-$version-amd64.iso}")
work=$out/ssd
root=$work/root
image=valcon-$version-ssd.img

[ "$(id -u)" = 0 ] || { echo "build-ssd.sh needs root, to mount the new disk" >&2; exit 1; }
for t in xorriso unsquashfs sfdisk mkfs.ext4 mkfs.btrfs mkfs.vfat mcopy xz; do
	command -v $t >/dev/null || { echo "Install $t first" >&2; exit 1; }
done

efi='' boot='' system=''
cleanup() {
	for m in $(awk -v r="$root" '$2 == r || index($2, r "/") == 1 {print $2}' /proc/mounts | sort -r); do
		umount "$m" || umount -l "$m"
	done
	rm -f /dev/valcon-root /dev/valcon-boot
	for device in $efi $boot $system; do losetup -d "$device"; done
	efi='' boot='' system=''
}
trap cleanup EXIT
trap 'exit 1' INT TERM

cleanup
rm -rf --one-file-system "$work"
mkdir -p "$root"

xorriso -osirrox on -indev "$iso" -extract /live/filesystem.squashfs "$work/filesystem.squashfs" 2>/dev/null
files=$(unsquashfs -lln "$work/filesystem.squashfs" | awk '/^-/ {n += $3} END {print int(n / 1048576)}')
# The installer's own list of Btrfs subvolumes, as "FOLDER NAME", so that undo works here too.
layout=$(unsquashfs -cat "$work/filesystem.squashfs" etc/calamares/modules/mount.conf |
	sed -n 's|.*mountPoint: \([^,]*\), subvolume: /\(@[a-z]*\) .*|\1 \2|p')
[ -n "$layout" ] || { echo "This image's installer has no Btrfs layout: $iso" >&2; exit 1; }
# In MiB: the boot loader, the start files, then the system, which grows on the SSD. The empty
# space in front of its file system is for the header of the encryption.
efi_size=512 boot_size=2048 header=16
root_size=$((files * 112 / 100 + 2048))
boot_start=$((1 + efi_size))
root_start=$((boot_start + boot_size))
truncate -s $((root_start + header + root_size + 1))M "$work/$image"
sfdisk -q --label gpt "$work/$image" <<-EOF
	start=1MiB, size=${efi_size}MiB, type=uefi, name=valcon-efi
	start=${boot_start}MiB, size=${boot_size}MiB, type=linux, name=valcon-boot
	start=${root_start}MiB, size=$((header + root_size))MiB, type=linux, name=valcon, uuid=$(cat "$here/includes-ssd/etc/valcon-disk/partition")
EOF
# 4 KiB clusters, because mkfs.vfat goes by the size of the whole file, and FAT32 needs at least 65525 of them.
mkfs.vfat -F 32 -s 8 -n VALCON --offset 2048 "$work/$image" $((efi_size * 1024)) >/dev/null
# Loop devices of their own, because loop devices don't show partitions everywhere.
loop() { losetup --find --show --offset $(($1 * 1048576)) --sizelimit $(($2 * 1048576)) "$work/$image"; }
efi=$(loop 1 $efi_size)
boot=$(loop $boot_start $boot_size)
system=$(loop $((root_start + header)) $root_size)
mkfs.ext4 -q -L valcon-boot -E lazy_itable_init=0,lazy_journal_init=0 "$boot"
mkfs.btrfs -q -L valcon "$system"
# GRUB leaves Linux out of its menu when the system is on something named /dev/loop*.
mknod /dev/valcon-root b $(stat -c '0x%t 0x%T' "$system")
mknod /dev/valcon-boot b $(stat -c '0x%t 0x%T' "$boot")
mount /dev/valcon-root "$root"
echo "$layout" | while read -r _folder name; do btrfs -q subvolume create "$root/$name"; done
umount "$root"
# Not compressed here, because xz then packs the download much smaller. What the SSD writes later is.
echo "$layout" | while read -r folder name; do
	mkdir -p "$root$folder"
	mount -o "noatime,subvol=/$name" /dev/valcon-root "$root$folder"
done
mkdir "$root/boot"
mount /dev/valcon-boot "$root/boot"
unsquashfs -quiet -no-progress -force -dest "$root" "$work/filesystem.squashfs"
rm "$work/filesystem.squashfs"
[ -x "$root/usr/share/valcon/finish-install" ] || { echo "This image has no installer: $iso" >&2; exit 1; }
[ -x "$root/usr/lib/valcon-setup/enable" ] || { echo "This image has no setup: $iso" >&2; exit 1; }
cp -r "$here/includes/." "$here/includes-ssd/." "$root/"
cp "$here/setup-disk.sh" "$here/setup-ssd.sh" "$root/tmp/"
# The kernel that builds this may not know FAT, so the boot loader's files are first put in memory. GRUB
# only accepts a place that is on a FAT partition, and goes by the name of the device that is mounted there.
mkdir -p "$root/boot/efi"
mount -t tmpfs "$efi" "$root/boot/efi"

mount -t proc proc "$root/proc"
mount -t sysfs sysfs "$root/sys"
# Hide the firmware of the computer that builds this, so that nothing can change its list of systems.
mount -t tmpfs tmpfs "$root/sys/firmware"
mount --bind /dev "$root/dev"
mount -t devpts devpts "$root/dev/pts"
mount -t tmpfs tmpfs "$root/run"
# GRUB names a disk by its UUID only if this link exists. udev makes it, where there is one.
uuid() { blkid -s UUID -o value "$1"; }
links=''
mkdir -p /dev/disk/by-uuid
for device in $boot $system; do
	link=/dev/disk/by-uuid/$(uuid "$device")
	[ -e "$link" ] || { ln -s "$device" "$link"; links="$links $link"; }
done
{
	echo "$layout" | sed "s|\(.*\) \(.*\)|UUID=$(uuid "$system") \1 btrfs defaults,noatime,compress=zstd:1,subvol=/\2 0 0|"
	echo "UUID=$(uuid "$boot") /boot ext4 defaults,noatime 0 2"
	echo "UUID=$(uuid "$efi") /boot/efi vfat umask=0077 0 1"
} > "$root/etc/fstab"
chroot "$root" env -i /tmp/setup-disk.sh ssd > "$out/build-ssd.log" 2>&1 &&
	grep -q "root=UUID=$(uuid "$system")" "$root/boot/grub/grub.cfg" && [ -e "$root/boot/efi/EFI/BOOT/BOOTX64.EFI" ] ||
	{ tail -n 20 "$out/build-ssd.log" >&2; echo "Setting up the disk failed, see $out/build-ssd.log" >&2; exit 1; }
rm -f $links "$root/tmp/setup-disk.sh" "$root/tmp/setup-ssd.sh"
mcopy -s -i "$work/$image@@1M" "$root/boot/efi/EFI" ::
fstrim "$root"
fstrim "$root/boot"
cleanup

xz -T0 -f "$work/$image"
mv "$work/$image.xz" "$out/"
rm -rf "$work"
cd "$out"
sha256sum "$image.xz" > "$image.xz.sha256"
ls -lh "$image.xz"
