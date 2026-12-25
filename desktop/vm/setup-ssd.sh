# The part of setup-disk.sh that is only for an external SSD. It has to start on any computer with
# UEFI, and to leave that computer as it was.

# Windows keeps the computer's clock in local time. The setup asks for the time zone.
printf '0.0 0 0.0\n0\nLOCAL\n' > /etc/adjtime

# The computer has a menu of its own for the systems on its disks. The start menu shows itself every
# time, because this can be a graphics card that Valcon was never tried on, and the way around it is
# in the menu. The size is the screen's, even if a virtual machine builds this.
# gpt: the setup makes the partition larger. After a power cut in that moment, only the partition table at the
# end of the SSD may be whole, and Linux looks there only if it is told to.
cat > /etc/default/grub.d/zz-ssd.cfg <<-EOF
	GRUB_DISABLE_OS_PROBER=true
	GRUB_TIMEOUT=5
	GRUB_TIMEOUT_STYLE=menu
	GRUB_GFXMODE=auto
	GRUB_CMDLINE_LINUX="\$GRUB_CMDLINE_LINUX gpt"
EOF

# The computer keeps a list of the systems that it can start. Stay out of it, now and in updates.
echo "grub-efi-amd64 grub2/update_nvram boolean false" | debconf-set-selections
/usr/share/valcon/finish-install efi valcon-setup
# This helper of the boot loader would add Valcon to that list at every start.
rm -f /boot/efi/EFI/BOOT/fbx64.efi
