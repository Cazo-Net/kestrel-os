#!/bin/sh
# Build twice from clean, at the same path, and compare the images.
# The existing output/ is replaced. The first build is kept in output-first/.
# With --reuse, the existing output/ counts as the first build. Use that only if
# it was itself built from clean and the sources have not changed since.
set -eu
cd "$(dirname "$0")/.."
sums() { (cd output/images && sha256sum bzImage rootfs.ext2); }

rm -rf output-first
if [ "${1:-}" != --reuse ]; then
	rm -rf output
	make build
fi
first=$(sums)
mv output output-first
make build
second=$(sums)

printf 'First build:\n%s\nSecond build:\n%s\n' "$first" "$second"
[ "$first" = "$second" ] || { echo "Result: DIFFERENT"; exit 1; }
echo "Result: IDENTICAL"
