#!/bin/sh
# Turn the files of the live image into an installed system. build-vm.sh runs this inside
# the new disk, where the installer's last step does most of the work.
# usage: setup-disk.sh DISK ROOT_UUID
set -eu
disk=$1 uuid=$2
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 PATH=/usr/sbin:/usr/bin:/sbin:/bin

echo valcon > /etc/hostname
printf '127.0.0.1\tlocalhost\n127.0.1.1\tvalcon\n::1\tlocalhost ip6-localhost ip6-loopback\n' > /etc/hosts
echo "UUID=$uuid / ext4 errors=remount-ro 0 1" > /etc/fstab
sed -i 's/^# *\(en_US.UTF-8 UTF-8\)/\1/' /etc/locale.gen
locale-gen
update-locale LANG=en_US.UTF-8

# No password yet: nobody can log in with one until the owner chooses it at the first start.
groups=$(for g in sudo users audio video cdrom dip plugdev netdev bluetooth; do
	! getent group $g >/dev/null || printf '%s,' $g
done)
useradd --create-home --shell /bin/bash --comment Valcon --groups "${groups%,}" valcon
chmod 700 /home/valcon
chmod 440 /etc/sudoers.d/valcon-first-start

# The disk holds no other system, and GRUB must not list those of the computer that builds it.
echo 'GRUB_DISABLE_OS_PROBER=true' > /etc/default/grub.d/virtual-machine.cfg
/usr/share/valcon/finish-install bios valcon "$disk"
# While building, the partition is a device of its own, so GRUB can't tell that it needs
# to read a partition table. In the virtual machine the disk is /dev/sda.
grub-install --target=i386-pc --modules=part_msdos "$disk"
echo "grub-pc grub-pc/install_devices multiselect /dev/sda" | debconf-set-selections

# Every copy makes its own.
: > /etc/machine-id
rm -f /var/lib/dbus/machine-id /var/lib/systemd/random-seed /var/lib/systemd/credential.secret
apt-get clean
rm -rf /var/log/apt /var/log/dpkg.log /var/cache/debconf/*-old
