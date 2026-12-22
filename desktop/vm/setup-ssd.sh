# The part of setup-disk.sh that is only for an external SSD. It has to start on any computer with
# UEFI, and to leave that computer as it was.

echo "UUID=$efi_uuid /boot/efi vfat umask=0077 0 1" >> /etc/fstab

# Windows keeps the computer's clock in local time. The setup asks for the time zone.
printf '0.0 0 0.0\n0\nLOCAL\n' > /etc/adjtime

# The computer has a menu of its own for the systems on its disks.
echo GRUB_DISABLE_OS_PROBER=true > /etc/default/grub.d/zz-ssd.cfg

# The computer keeps a list of the systems that it can start. Stay out of it, now and in updates.
echo "grub-efi-amd64 grub2/update_nvram boolean false" | debconf-set-selections
/usr/share/valcon/finish-install efi valcon-setup
# This helper of the boot loader would add Valcon to that list at every start.
rm -f /boot/efi/EFI/BOOT/fbx64.efi
