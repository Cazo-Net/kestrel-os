#!/bin/sh
# Build Valcon Lab: a small system that runs Windows and Linux apps side by side.
# usage: sudo ./build.sh OUTPUT_DIR
# Needs mmdebstrap, squashfs-tools, xorriso, mtools, grub-pc-bin, grub-efi-amd64-bin, icoutils,
# binutils-mingw-w64, qemu-utils, zip and Debian 13's archive keys (KEYRING=file).
# It writes only below OUTPUT_DIR. The virtual disk of the VMware machine is a file there.
# KEEP_BASE=1 uses the Debian packages of the last build, COMP=xz makes it a tenth smaller but slower to start.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1/work" "$1/dl"
out=$(cd "$1" && pwd)
work=$out/work
root=$work/root
dl=$out/dl
keyring=${KEYRING:-/usr/share/keyrings/debian-archive-keyring.gpg}

get() {
	[ -f "$dl/$1" ] || { curl -fsSL -o "$dl/$1.part" "$2"; mv "$dl/$1.part" "$dl/$1"; }
	echo "$3  $dl/$1" | sha256sum -c --quiet
}
step() { echo "== $(date +%T) $*"; }

# Wine 11.0, built from winehq.org's source by Kron4ek. It runs 32-bit Windows apps without 32-bit Linux parts.
get wine.tar.xz https://github.com/Kron4ek/Wine-Builds/releases/download/11.0/wine-11.0-amd64-wow64.tar.xz \
	39574efa1132c3ca0d5c77dd2eddbe4a49cca0d6cc2c290ff4924493a1c40314
get npp.zip https://github.com/notepad-plus-plus/notepad-plus-plus/releases/download/v8.8.1/npp.8.8.1.portable.x64.zip \
	a123ba8c547f62dcb48617acf8fff928117e7e8bc13b5fa5fd160d7bc9807817

if [ -z "${KEEP_BASE:-}" ] || [ ! -d "$work/base" ]; then
	step "Debian packages"
	rm -rf "${work:?}/base"
	packages=$(sed 's/#.*//' "$here/packages.list" | tr -s ' \n' ',' | sed 's/^,//;s/,$//')
	mmdebstrap --quiet --variant=apt --include="$packages" --keyring="$keyring" \
		--aptopt='Apt::Install-Recommends "false"' \
		--dpkgopt='path-exclude=/usr/share/man/*' --dpkgopt='path-exclude=/usr/share/info/*' \
		--dpkgopt='path-exclude=/usr/share/doc/*' --dpkgopt='path-include=/usr/share/doc/*/copyright' \
		--dpkgopt='path-exclude=/usr/share/locale/*' --dpkgopt='path-exclude=/usr/libexec/gcc/*' \
		--dpkgopt='path-exclude=/usr/share/poppler/*' --dpkgopt='path-exclude=/usr/share/fonts/X11/*dpi/*' \
		trixie "$work/base" \
		'deb https://deb.debian.org/debian trixie main' \
		'deb https://deb.debian.org/debian trixie-updates main' \
		'deb https://deb.debian.org/debian trixie-backports main' \
		'deb https://deb.debian.org/debian-security trixie-security main'
fi
rm -rf "${work:?}/root"
cp -a "$work/base" "$root"

step "Wine"
mkdir -p "$root/opt/wine" "$root/opt/windows/notepad++"
tar -xJf "$dl/wine.tar.xz" -C "$root/opt/wine" --strip-components=1
cd "$root/opt/wine"
# Only what runs programs, not what builds them.
rm -r include share/man
find lib/wine -name '*.a' -delete
for tool in function_grep.pl widl winebuild winecpp winedump wineg++ winegcc winemaker wmc wrc; do rm -f "bin/$tool"; done
# These two need libraries of older systems: videos inside Windows apps stay without a picture.
rm -f lib/wine/x86_64-unix/winegstreamer.so lib/wine/x86_64-unix/winedmo.so
slim() { # folder tool
	find "lib/wine/$1" -type f \( -name '*.dll' -o -name '*.exe' -o -name '*.drv' \) -print0 |
		xargs -0 -P "$(nproc)" -n 40 "$2" --strip-unneeded 2>/dev/null || true
}
slim x86_64-windows x86_64-w64-mingw32-strip
slim i386-windows i686-w64-mingw32-strip
find lib/wine/x86_64-unix bin -type f -exec strip --strip-unneeded {} + 2>/dev/null || true
python3 -I -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$dl/npp.zip" "$root/opt/windows/notepad++"

step "Icons of the Windows programs"
icons=$root/usr/share/icons/hicolor/256x256/apps
mkdir -p "$icons"
icon() { # name file
	rm -rf "${work:?}/icon"
	mkdir "$work/icon"
	wrestool -x -t 14 -o "$work/icon" "$2" 2>/dev/null || true
	for ico in "$work"/icon/*.ico; do
		icotool -x -o "$work/icon" "$ico" 2>/dev/null && break
	done
	largest=$(ls -S "$work"/icon/*.png 2>/dev/null | head -1)
	[ -n "$largest" ] && cp "$largest" "$icons/valcon-win-$1.png"
}
icon notepadpp "$root/opt/windows/notepad++/notepad++.exe"
for name in winemine explorer winecfg cmd; do
	icon $name "$root/opt/wine/lib/wine/x86_64-windows/$name.exe" ||
		icon $name "$root/opt/wine/lib/wine/x86_64-windows/winefile.exe" || echo "no icon for $name"
done

step "Settings"
chroot "$root" useradd -m -u 1000 -s /bin/bash -G audio,video,input,render,cdrom valcon
cp -r "$here/files/." "$root/"
chmod 755 "$root/usr/lib/valcon-lab/switch.py" "$root/usr/lib/valcon-lab/home.py" "$root/usr/lib/valcon-lab/in-terminal" "$root/home/valcon/.xinitrc"
chown -R root:root "$root/etc/sudoers.d" "$root/etc/systemd" "$root/etc/xdg" "$root/etc/binfmt.d" "$root/usr/local" "$root/usr/lib/valcon-lab" "$root/usr/share/applications" "$root/opt"
chmod 440 "$root/etc/sudoers.d/valcon-lab"
chown -R 1000:1000 "$root/home/valcon" "$root/opt/windows"
for tool in "$root"/opt/wine/bin/*; do ln -s "/opt/wine/bin/${tool##*/}" "$root/usr/local/bin/${tool##*/}"; done
python3 - "$root/etc/xdg/openbox/rc.xml" > "$root/home/valcon/.config/openbox/rc.xml" <<'END'
import re, sys
text = open(sys.argv[1]).read()
text = re.sub(r"(<theme>\s*<name>)[^<]*", r"\1ValconLab", text)
text = re.sub(r"<titleLayout>[^<]*", "<titleLayout>NLIMC", text)
text = re.sub(r"(<font place=\"(?:Active|Inactive)Window\">\s*<name>)[^<]*", r"\1Inter", text)
text = re.sub(r"<number>4</number>", "<number>1</number>", text)
print(text)
END
cat > "$root/etc/os-release" <<'END'
NAME="Valcon Lab"
PRETTY_NAME="Valcon Lab (test)"
ID=valcon
ID_LIKE=debian
VERSION_CODENAME=trixie
VERSION_ID="13"
END
ln -sf /run/systemd/resolve/stub-resolv.conf "$root/etc/resolv.conf"
ln -sf /usr/share/zoneinfo/Asia/Singapore "$root/etc/localtime"
chroot "$root" systemctl enable -q systemd-networkd systemd-resolved
chroot "$root" systemctl disable -q systemd-networkd-wait-online.service apt-daily.timer apt-daily-upgrade.timer 2>/dev/null || true
find "$root/usr/share/icons" -name icon-theme.cache -delete   # made before the icons above
if [ -x "$root/usr/bin/update-desktop-database" ]; then chroot "$root" update-desktop-database -q; fi

step "The Windows folder (C:)"
# Made once here, so that the first Windows app doesn't have to wait for it.
mount -t proc proc "$root/proc"
trap 'umount "$root/proc" 2>/dev/null || true' EXIT
chroot "$root" su valcon -c 'cd; export PATH=/opt/wine/bin:$PATH WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml="
	wineboot -i
	wine reg add "HKCU\Software\Wine\WineDbg" /v ShowCrashDialog /t REG_DWORD /d 0 /f
	wine reg add "HKCU\Control Panel\Desktop" /v FontSmoothing /d 2 /f
	wine reg add "HKCU\Control Panel\Desktop" /v FontSmoothingType /t REG_DWORD /d 2 /f
	wine reg add "HKCU\Control Panel\Desktop" /v FontSmoothingOrientation /t REG_DWORD /d 1 /f
	for font in "MS Shell Dlg" "MS Shell Dlg 2"; do
		wine reg add "HKLM\Software\Microsoft\Windows NT\CurrentVersion\FontSubstitutes" /v "$font" /d "Roboto" /f
	done
	wine reg add "HKCU\Software\Wine\Fonts\Replacements" /v "Segoe UI" /d "Roboto" /f
	wineserver -w' > "$work/wineboot.log" 2>&1
umount "$root/proc"
trap - EXIT
test -f "$root/home/valcon/.wine/system.reg"

step "Kernel parts that a virtual machine doesn't have"
version=$(ls "$root/usr/lib/modules")
kernel=$root/usr/lib/modules/$version/kernel
for part in net/wireless media infiniband iio staging isdn comedi mtd gpu/drm/amd gpu/drm/nouveau gpu/drm/radeon \
	gpu/drm/i915 gpu/drm/xe accel net/ethernet/mellanox net/can hwmon bluetooth nfc target; do
	rm -rf "${kernel:?}/drivers/$part"
done
for part in sound/soc net/bluetooth net/wireless net/mac80211 fs/ocfs2 fs/ceph fs/xfs fs/gfs2 fs/bcachefs; do
	rm -rf "${kernel:?}/$part"
done
chroot "$root" depmod "$version"
chroot "$root" update-initramfs -u -k "$version" > "$work/initramfs.log" 2>&1

step "Cleaning"
find "$root/var/lib/apt/lists" "$root/var/cache/apt" "$root/var/log" "$root/tmp" -mindepth 1 -delete
find "$root/usr" -name __pycache__ -type d -prune -exec rm -r {} +
rm -rf "$root/home/valcon/.cache"
: > "$root/etc/machine-id"

step "The image"
iso=$work/iso
rm -rf "${work:?}/iso"
mkdir -p "$iso/live" "$iso/boot/grub"
cp "$root/boot/vmlinuz-$version" "$iso/live/vmlinuz"
cp "$root/boot/initrd.img-$version" "$iso/live/initrd"
sed "s/@EXTRA@/${KERNEL_EXTRA:-}/" "$here/boot/grub.cfg" > "$iso/boot/grub/grub.cfg"
mksquashfs "$root" "$iso/live/filesystem.squashfs" -quiet -no-progress -comp "${COMP:-zstd}" -b 1M -wildcards \
	-e 'boot/*' 'proc/*' 'sys/*' 'dev/*' 'run/*'
grub-mkrescue -o "$out/Valcon-Lab.iso" "$iso" -volid VALCON_LAB > "$work/iso.log" 2>&1
ls -lh "$out/Valcon-Lab.iso"

step "The VMware machine"
# An empty virtual disk with the name the system looks for. It keeps apps and files between starts.
machine=$work/vmware/Valcon-Lab
rm -rf "${work:?}/vmware"
mkdir -p "$machine" "$work/keep"
echo "/ union" > "$work/keep/persistence.conf"
rm -f "$work/disk.raw"
truncate -s 20G "$work/disk.raw"
mkfs.ext4 -q -L valcon-lab -d "$work/keep" "$work/disk.raw"
qemu-img convert -O vmdk -o adapter_type=lsilogic,subformat=monolithicSparse "$work/disk.raw" "$machine/Valcon-Lab.vmdk"
rm "$work/disk.raw"
cp "$out/Valcon-Lab.iso" "$machine/"
cp "$here/vmware/Valcon-Lab.vmx" "$machine/"
rm -f "$out/Valcon-Lab-VMware.zip"
(cd "$work/vmware" && zip -qr "$out/Valcon-Lab-VMware.zip" Valcon-Lab)
cd "$out"
sha256sum Valcon-Lab.iso Valcon-Lab-VMware.zip > SHA256SUMS
ls -lh Valcon-Lab-VMware.zip
step "Done"
