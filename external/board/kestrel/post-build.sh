#!/bin/sh
# Runs after the overlay is copied. Everything here must be deterministic.
set -eu

TARGET=$1
BOARD_DIR=$(cd "$(dirname "$0")" && pwd)
VERSION=$(cat "$BOARD_DIR/../../../VERSION")

cat > "$TARGET/usr/lib/os-release" <<EOF
NAME="Kestrel OS"
ID=kestrel
ID_LIKE=buildroot
VERSION="$VERSION"
VERSION_ID=$VERSION
PRETTY_NAME="Kestrel OS $VERSION"
VENDOR_NAME="CAZO NET"
HOME_URL="https://github.com/Cazo-Net/Kestrel-OS"
EOF

# getty expands \m (machine), \r (kernel release) and \l (tty) at run time.
cat > "$TARGET/etc/issue" <<EOF

Kestrel OS $VERSION
Developed by CAZO NET
Architecture: \\m
Kernel \\r on \\l

EOF

# Login on the QEMU graphical window as well as the serial console.
grep -q '^tty1::' "$TARGET/etc/inittab" ||
	sed -i '/GENERIC_SERIAL/a tty1::respawn:/sbin/getty -L tty1 0 vt100' "$TARGET/etc/inittab"

chmod 0440 "$TARGET/etc/sudoers.d/wheel"
