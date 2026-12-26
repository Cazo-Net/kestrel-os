#!/bin/bash
# Check that save-image-list.sh writes down exactly the image of a release, and refuses any other one.
#
#   test_image_list.sh
#
# Makes small images of its own. Needs root, loop devices, xorriso and squashfs-tools.
set -euo pipefail
top=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; cat "$work/said"; exit 1; }

# A copy, so that images/ of the repository stays as it is
mkdir "$work/packaging"
cp "$top"/packaging/{save-image-list.sh,image-update.py,valcon-archive-keyring.pgp} "$work/packaging/"
echo 9.9 > "$work/VERSION"
lists=$work/packaging/images name=valcon-desktop-9.9-amd64.iso

system=$work/system
mkdir -p "$system"/{etc/apt/sources.list.d,usr/share/keyrings,usr/share/valcon,usr/lib/valcon,var/lib/dpkg/info}
echo 'VERSION_ID="9.9"' > "$system/etc/os-release"
printf 'Types: deb\nURIs: https://valcon.cazonet.org/apt/2\nEnabled: no\n' > "$system/etc/apt/sources.list.d/valcon.sources"
cp "$top/packaging/valcon-archive-keyring.pgp" "$system/usr/share/keyrings/"
echo id > "$system/usr/share/valcon/image-id"
echo app > "$system/usr/lib/valcon/app"
echo root:x:0:0::/root:/bin/sh | tee "$system/etc/passwd" > "$system/etc/group"
printf 'Package: debian\nStatus: install ok installed\nMaintainer: Debian\nVersion: 1\n' > "$system/var/lib/dpkg/status"
touch "$system"/var/lib/dpkg/{diversions,statoverride}

image() {     # [how it was built]: an image of $system, as build.sh leaves it
	rm -rf "$work/out" "$work/disk"
	mkdir -p "$work/out" "$work/disk/live"
	mksquashfs "$system" "$work/disk/live/filesystem.squashfs" -quiet -no-progress > /dev/null
	xorriso -as mkisofs -quiet -o "$work/out/$name" "$work/disk" 2> /dev/null
	(cd "$work/out" && sha256sum "$name" > "$name.sha256"
		printf 'commit abc\n%s\n' "${1:-DESKTOP=kde TOOLS=1 AI=1 RECON=1 SNAPSHOT=20261226T000000Z}" > built-from.txt
		cat "$name.sha256" >> built-from.txt
		echo "$(printf x | sha256sum | cut -d' ' -f1)  pictures.yml.xz" >> built-from.txt)
}
save() { "$work/packaging/save-image-list.sh" "$work/out/$name" "$@" > "$work/said" 2>&1; }
refused() {     # words, what it shows
	! save || fail "$2"
	grep -q "$1" "$work/said" || fail "refused for another reason: $2"
	[ ! -e "$lists/9.9.list" ] || fail "it left a list: $2"
	pass "$2"
}

image; echo x >> "$work/out/$name"
refused 'not the one of' "a damaged image is refused"
image 'DESKTOP=kde TOOLS=0 AI=1 RECON=1 SNAPSHOT=20261226T000000Z'
refused 'needs TOOLS=1' "an image without the testing tools is no release"
save "$work/trial" || fail "a trial image was refused"
[ -s "$work/trial/9.9.list" ] && [ ! -e "$lists" ] || fail "a trial image does not stay out of images/"
pass "a trial image gets its list in another folder"
image 'DESKTOP=kde TOOLS=1 AI=1 RECON=1 SNAPSHOT='
refused 'needs SNAPSHOT' "an image that can't be built again is no release"
image; sed -i 's/^commit abc$/commit abc with changes/' "$work/out/built-from.txt"
refused 'in no commit' "an image with changes that are in no commit is no release"
sed -i 's/9.9/9.8/' "$system/etc/os-release"; image
refused 'is not 9.9' "an image with a system of another version is refused"
sed -i 's/9.8/9.9/' "$system/etc/os-release"
sed -i 's,/apt/2,/apt,' "$system/etc/apt/sources.list.d/valcon.sources"; image
refused 'does not look for updates' "an image that looks for updates elsewhere is refused"
sed -i 's,/apt$,/apt/2,' "$system/etc/apt/sources.list.d/valcon.sources"
echo other > "$system/usr/share/keyrings/valcon-archive-keyring.pgp"; image
refused 'another key' "an image with another key is refused"
cp "$top/packaging/valcon-archive-keyring.pgp" "$system/usr/share/keyrings/"

image
save || fail "the image of the release was refused"
grep -qP "^file\t0644\t$(sha256sum < "$system/usr/lib/valcon/app" | cut -d' ' -f1)\t/usr/lib/valcon/app$" "$lists/9.9.list" || fail "the list lacks a file"
grep -qx "iso $(sha256sum < "$work/out/$name" | cut -d' ' -f1) $name" "$lists/9.9.from" || fail "it does not say which image"
save || fail "the same image is refused the second time"
pass "the image of the release is written down, with its checksum"
before=$(sha256sum "$lists"/*)
echo changed > "$system/usr/lib/valcon/app"; image
! save || fail "a second image of the same version took the place of the first"
[ "$before" = "$(sha256sum "$lists"/*)" ] || fail "the list of the release changed"
pass "a second image of the same version is refused, and the list stays"
[ -z "$(mount | grep "$work" || true)" ] || fail "something is still mounted"
echo "All checks of the image list passed."
