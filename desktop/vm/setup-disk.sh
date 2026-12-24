#!/bin/sh
# Turn the files of the live image into an installed system. build-vm.sh and build-ssd.sh run
# this inside the new disk, where the installer's last step does most of the work.
# usage: setup-disk.sh DISK    for a virtual machine
#        setup-disk.sh ssd     for an external SSD
set -eu
disk=$1
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 PATH=/usr/sbin:/usr/bin:/sbin:/bin

echo valcon > /etc/hostname
printf '127.0.0.1\tlocalhost\n127.0.1.1\tvalcon\n::1\tlocalhost ip6-localhost ip6-loopback\n' > /etc/hosts
sed -i 's/^# *\(en_US.UTF-8 UTF-8\)/\1/' /etc/locale.gen
locale-gen
update-locale LANG=en_US.UTF-8

# No account yet: the setup makes the owner's. It runs as a user of its own, which has no
# password, may join Wi-Fi networks, and is deleted afterwards.
useradd --system --create-home --home-dir /var/lib/valcon-setup --shell /bin/sh --groups video,netdev valcon-setup
/usr/lib/valcon-setup/enable valcon-setup
chmod 600 /etc/valcon-disk/key
# This is the live system's.
rm -f /usr/lib/live/config/9994-valcon-setup

if [ "$disk" = ssd ]; then
	. /tmp/setup-ssd.sh
else
	# Firmware for hardware that a virtual machine never has. It would make the download and every
	# start slower. The firmware for USB Wi-Fi adapters stays.
	apt-get purge -y $(dpkg-query -W -f '${Package}\n' firmware-amd-graphics firmware-nvidia-graphics \
		firmware-intel-graphics firmware-intel-misc firmware-intel-sound firmware-sof-signed firmware-cirrus \
		firmware-iwlwifi intel-microcode amd64-microcode 2>/dev/null)

	# The disk holds no other system, and GRUB must not list those of the computer that builds it.
	cat > /etc/default/grub.d/virtual-machine.cfg <<-EOF
		GRUB_TIMEOUT=2
		GRUB_DISABLE_OS_PROBER=true
	EOF
	# Linux 7.3 checks its clocks against each other, and on a very slow machine that check can stand
	# still in the first second of a start. In a virtual machine the host looks after the clock.
	# A real computer keeps the check, because it finds bad clocks.
	cat > /etc/default/grub.d/virtual-machine-clock.cfg <<-'EOF'
		GRUB_CMDLINE_LINUX="$GRUB_CMDLINE_LINUX tsc=nowatchdog"
	EOF
	/usr/share/valcon/finish-install bios valcon-setup "$disk"
	# While building, the partition is a device of its own, so GRUB can't tell that it needs
	# to read a partition table. In the virtual machine the disk is /dev/sda.
	grub-install --target=i386-pc --modules=part_msdos "$disk"
	echo "grub-pc grub-pc/install_devices multiselect /dev/sda" | debconf-set-selections
fi

# Every copy makes its own.
: > /etc/machine-id
rm -f /var/lib/dbus/machine-id /var/lib/systemd/random-seed /var/lib/systemd/credential.secret
apt-get clean
rm -rf /var/log/apt /var/log/dpkg.log /var/cache/debconf/*-old
