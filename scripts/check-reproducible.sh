#!/bin/sh
# Build twice from clean, at the same path, and compare the images.
# The existing output/ is replaced. The first build is kept in output-first/.
set -eu
cd "$(dirname "$0")/.."
sums() { (cd output/images && sha256sum bzImage rootfs.ext2); }

rm -rf output output-first
make build
first=$(sums)
mv output output-first
make build
second=$(sums)

printf 'First build:\n%s\nSecond build:\n%s\n' "$first" "$second"
[ "$first" = "$second" ] || { echo "Result: DIFFERENT"; exit 1; }
echo "Result: IDENTICAL"
