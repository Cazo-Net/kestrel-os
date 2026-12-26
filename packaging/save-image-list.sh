#!/bin/sh
# Write down what the image of a release has, for its updates. See README.md.
#
#   sudo ./save-image-list.sh ISO            for the release: writes images/VERSION.list and images/VERSION.from
#   sudo ./save-image-list.sh ISO FOLDER     for a trial image: writes both to FOLDER instead
#
# ISO is the image as ../desktop/build.sh made it, with its .sha256 and built-from.txt beside it. It stops if the image is
# damaged, is another one than these say, or could not get updates. For the release, it also stops if a part is missing
# or if the same image could not be built again, because each update needs that.
#
# VERSION.from says which image the list is of: its checksum, its commit and how it was built.
set -eu
[ $# = 1 ] || [ $# = 2 ] || { sed -n '2,12s/^# \?//p' "$0"; exit 2; }
[ "$(id -u)" = 0 ] || { echo "It needs root, to mount the image" >&2; exit 1; }
here=$(cd "$(dirname "$0")" && pwd)
command -v xorriso >/dev/null || { echo "Install xorriso first" >&2; exit 1; }
iso=$(realpath "$1")
folder=$(dirname "$iso") name=$(basename "$iso")
trial=${2:-}
stop() { echo "$*. Nothing was written." >&2; exit 1; }

version=${name#valcon-desktop-} version=${version%-amd64.iso}
[ "$name" = "valcon-desktop-$version-amd64.iso" ] || stop "$name is not called valcon-desktop-VERSION-amd64.iso"
[ "$version" = "$(cat "$here/../VERSION")" ] || stop "The image is $version, but the file VERSION says $(cat "$here/../VERSION")"
from=$folder/built-from.txt
[ -f "$iso.sha256" ] && [ -f "$from" ] || stop "$name.sha256 and built-from.txt have to be beside the image"
echo "Checking $name..."
sum=$(sha256sum < "$iso" | cut -d' ' -f1)
grep -qxF "$sum  $name" "$iso.sha256" || stop "The image is not the one of $name.sha256"
grep -qxF "$sum  $name" "$from" || stop "The image is not the one of built-from.txt"
if [ -z "$trial" ]; then
	! grep -q '^commit .* with changes$' "$from" || stop "The image was built with changes that are in no commit"
	for part in TOOLS=1 AI=1 RECON=1 'SNAPSHOT=[0-9]\{8\}T[0-9]\{6\}Z'; do
		grep -q "^DESKTOP=.* $part\( \|\$\)" "$from" || stop "The image of a release needs $part"
	done
	grep -q '  pictures.yml.xz$' "$from" || stop "built-from.txt does not name the list of pictures"
fi

work=$(mktemp -d -p "$folder")     # the system has some GB, too much for a /tmp in memory
cleanup() {
	! mountpoint -q "$work/system" || umount "$work/system" || true
	rm -rf --one-file-system "$work"
}
trap cleanup EXIT
trap 'exit 1' INT TERM
mkdir "$work/system"
xorriso -osirrox on -indev "$iso" -extract /live/filesystem.squashfs "$work/filesystem.squashfs" 2>/dev/null || stop "The image has no system in it"
mount -o ro,loop "$work/filesystem.squashfs" "$work/system"
root=$work/system

grep -qxF "VERSION_ID=\"$version\"" "$root/etc/os-release" || stop "The system in the image is not $version"
source=$root/etc/apt/sources.list.d/valcon.sources
{ grep -qx 'URIs: https://valcon.cazonet.org/apt/2' "$source" && grep -qx 'Enabled: no' "$source"; } 2>/dev/null ||
	stop "The image does not look for updates at Valcon's server, or is switched on for it already"
cmp -s "$here/valcon-archive-keyring.pgp" "$root/usr/share/keyrings/valcon-archive-keyring.pgp" || stop "The image has another key for updates than this folder"
[ ! -e "$root/var/lib/valcon/updates-auto-enabled" ] || stop "The image would never switch its updates on"

echo "Reading the system..."
"$here/image-update.py" list "$root" > "$work/list"
[ -s "$work/list" ] || stop "The list is empty"
{
	echo "iso $sum $name"
	echo "image-id $(cat "$root/usr/share/valcon/image-id")"
	echo "list $(sha256sum < "$work/list" | cut -d' ' -f1)"
	grep '^commit \|^DESKTOP=\|  pictures.yml.xz$' "$from"
} > "$work/from"

out=${trial:-$here/images}
mkdir -p "$out"
for kind in list from; do
	[ ! -e "$out/$version.$kind" ] || cmp -s "$work/$kind" "$out/$version.$kind" ||
		stop "$out/$version.$kind is there already, of another image. A release has one image"
done
for kind in list from; do cp "$work/$kind" "$out/$version.$kind"; done
echo "Wrote $out/$version.list with $(wc -l < "$out/$version.list") lines, and $version.from."
[ -n "$trial" ] || echo "Commit both, and keep pictures.yml.xz with the release: Debian keeps no old ones."
