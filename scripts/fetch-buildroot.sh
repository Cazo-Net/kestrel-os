#!/bin/sh
# Fetch the pinned Buildroot into upstream/buildroot and verify the commit.
set -eu
cd "$(dirname "$0")/.."
. ./upstream.env
dir=upstream/buildroot

if [ ! -d "$dir/.git" ]; then
	mkdir -p upstream
	git clone --quiet --depth 1 --branch "$BUILDROOT_VERSION" \
		-c advice.detachedHead=false "$BUILDROOT_URL" "$dir"
fi

head=$(git -C "$dir" rev-parse HEAD)
if [ "$head" != "$BUILDROOT_COMMIT" ]; then
	echo "Buildroot is at $head, expected $BUILDROOT_COMMIT." >&2
	echo "Move $dir away and run this again." >&2
	exit 1
fi
if [ -n "$(git -C "$dir" status --porcelain)" ]; then
	echo "$dir has local changes. Put patches in external/, not upstream." >&2
	exit 1
fi
echo "Buildroot $BUILDROOT_VERSION ($head)"
