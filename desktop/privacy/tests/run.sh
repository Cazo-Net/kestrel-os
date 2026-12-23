#!/bin/sh
# Test the privacy switch in throwaway virtual machines. Needs root, to make their disk, and
# debootstrap, debian-archive-keyring and qemu-system-x86. The tests see no real network.
#
#   sudo tests/run.sh [leak|signin|names|tor|restart]...
#
# MIRROR     Debian mirror (default http://deb.debian.org/debian)
# APT_PROXY  optional HTTP proxy for package downloads
# WORK       where the disk is kept (default output-desktop/privacy-test)
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
work=${WORK:-$here/../../output-desktop/privacy-test}
mkdir -p "$work"
work=$(cd "$work" && pwd)
root=$work/root

if [ ! -f "$work/disk.img" ]; then
	rm -rf --one-file-system "$root"
	packages=$(grep -v '^#' "$here/packages.list" | tr '\n' ',')
	http_proxy=${APT_PROXY:-} debootstrap --variant=minbase --keyring=/usr/share/keyrings/debian-archive-keyring.gpg \
		--include="${packages}systemd-sysv,dbus,dbus-user-session,libpam-systemd,network-manager,polkitd,sudo,iproute2,iputils-ping,procps,curl,openssl,tcpdump,dnsmasq-base,bind9-dnsutils,nmap,firefox-esr,linux-image-amd64,initramfs-tools" \
		trixie "$root" "${MIRROR:-http://deb.debian.org/debian}" \
		"$(ls /usr/share/debootstrap/scripts/trixie 2>/dev/null || echo /usr/share/debootstrap/scripts/sid)"
	chroot "$root" useradd -m -s /bin/bash -G sudo valcon
	chroot "$root" useradd -m -s /bin/bash gaming
	echo valcon > "$root/etc/hostname"
	echo '127.0.0.1 localhost valcon' > "$root/etc/hosts"
	echo '/dev/vda / ext4 rw 0 1' > "$root/etc/fstab"
	cat > "$root/etc/systemd/system/valcon-test.service" <<-'END'
		[Unit]
		After=multi-user.target
		[Service]
		StandardOutput=tty
		TTYPath=/dev/ttyS0
		ExecStart=/bin/sh /usr/local/sbin/valcon-test
		[Install]
		WantedBy=multi-user.target
	END
	cat > "$root/usr/local/sbin/valcon-test" <<-'END'
		mkdir -p /host
		modprobe 9pnet_virtio
		mount -t 9p -o trans=virtio,version=9p2000.L,ro host /host
		test=$(sed -n 's/.*valcon.test=\([a-z]*\).*/\1/p' /proc/cmdline)
		if [ "$test" = restart ]; then sh /host/restart_probe.sh; else python3 -B "/host/${test}_test.py"; fi
		echo "@@end$?"
		systemctl poweroff
	END
	# For the restart test: programs that try to reach the network from the first moment on.
	cat > "$root/etc/systemd/system/valcon-probe.service" <<-'END'
		[Unit]
		DefaultDependencies=no
		ConditionKernelCommandLine=valcon.test=restart
		[Service]
		ExecStart=/bin/sh -c 'while :; do echo try >> /run/tries; python3 -B /usr/local/sbin/raw.py packet; python3 -B /usr/local/sbin/raw.py ip; ping -c1 -W1 10.0.2.2; curl -sm1 http://10.0.2.2:9; getent hosts early.test; sleep 0.3; done'
		[Install]
		WantedBy=sysinit.target
	END
	cat > "$root/etc/systemd/system/valcon-wants-block.service" <<-'END'
		[Unit]
		DefaultDependencies=no
		After=local-fs.target
		Before=valcon-privacy-block.service
		ConditionKernelCommandLine=valcon.block
		[Service]
		Type=oneshot
		ExecStart=/usr/bin/install -D -m 644 /usr/local/share/block.json /etc/valcon-privacy/block.json
		[Install]
		WantedBy=sysinit.target
	END
	mkdir -p "$root/usr/local/share"
	echo '{"uuid": "none", "endpoints": [["198.51.100.10", 51820, "udp"]]}' > "$root/usr/local/share/block.json"
	chroot "$root" systemctl enable valcon-test.service valcon-probe.service valcon-wants-block.service
	chroot "$root" systemctl disable systemd-networkd.service apt-daily.timer apt-daily-upgrade.timer
	cp "$root"/boot/vmlinuz-* "$work/vmlinuz"
	cp "$root"/boot/initrd.img-* "$work/initrd"
	touch "$work/disk.img"
fi
# The files under test are copied in on every run, and the hook runs as it does in the image.
cp "$here/tests/raw.py" "$root/usr/local/sbin/"
cp -r "$here/includes/." "$root/"
ln -sf /dev/null "$root/etc/systemd/system/serial-getty@ttyS0.service" # it would cut off the test's output
for h in "$here"/hooks/*.hook.chroot; do
	cp "$h" "$root/tmp/hook" && chroot "$root" sh /tmp/hook && rm "$root/tmp/hook"
done
rm -f "$work/disk.img"
truncate -s 5G "$work/disk.img"
mkfs.ext4 -q -F -d "$root" "$work/disk.img"

machine() {  # name, kernel parameter, network options
	accel="-accel tcg,thread=multi -cpu Nehalem"
	[ ! -w /dev/kvm ] || accel="-accel kvm -cpu host"
	name=$1 test=$2
	shift 2
	rm -f "$work/$name.qcow2"
	qemu-img create -q -f qcow2 -b disk.img -F raw "$work/$name.qcow2"
	timeout 1500 qemu-system-x86_64 $accel -m 3G -smp 2 -display none -no-reboot \
		-kernel "$work/vmlinuz" -initrd "$work/initrd" -append "root=/dev/vda rw console=ttyS0 net.ifnames=0 quiet valcon.test=$test" \
		-drive "file=$work/$name.qcow2,if=virtio" -serial "file:$work/$name.log" \
		-virtfs "local,path=$here/tests,mount_tag=host,security_model=none,readonly=on" "$@"
}
cable="-netdev hubport,hubid=1,id=a -device virtio-net-pci,netdev=a,mac=52:54:00:00:00:01 -netdev hubport,hubid=1,id=b -device virtio-net-pci,netdev=b,mac=52:54:00:00:00:02"

restart() {
	# Restart with the block on and the VPN off, and record the network card from outside.
	for block in off on; do
		param=restart
		[ $block = off ] || param="restart valcon.block"
		machine "restart-$block" "$param" -netdev user,id=n -device virtio-net-pci,netdev=n \
			-object "filter-dump,id=f,netdev=n,file=$work/restart-$block.pcap"
	done
	python3 -B "$here/tests/restart_check.py" "$work"
}

failed=0
pids=
for t in ${*:-leak signin names tor restart}; do
	if [ "$t" = restart ]; then restart > "$work/restart.log" & else machine "$t" "$t" $cable & fi
	pids="$pids $!"
done
for p in $pids; do wait "$p" || failed=1; done
for t in ${*:-leak signin names tor restart}; do
	echo "== $t"
	grep -aE '^(PASS|FAIL|     |[0-9]+ of )' "$work/$t.log" | tr -d '\r' || true
	[ "$t" = restart ] || grep -aq '@@end0' "$work/$t.log" || failed=1
done
exit $failed
