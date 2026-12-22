#!/bin/sh
# Report every missing host tool, then fail if there was any.
missing=
for t in gcc g++ make patch perl python3 rsync bc cpio unzip file wget git \
	tar gzip bzip2 xz sed awk diff find qemu-system-x86_64; do
	command -v "$t" >/dev/null || missing="$missing $t"
done
[ -z "$missing" ] && { echo "All host dependencies found."; exit 0; }
echo "Missing host tools:$missing" >&2
echo "On Debian or Ubuntu:" >&2
echo "  sudo apt-get install build-essential rsync bc cpio unzip file wget git xz-utils python3 qemu-system-x86" >&2
exit 1
