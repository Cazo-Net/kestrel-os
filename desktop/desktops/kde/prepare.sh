#!/bin/sh
# Run by build.sh inside the build chroot: generate the themes and unpack downloads.
# usage: prepare.sh INCLUDES_DIR
set -eu
part=$(dirname "$0")
out=$1

python3 "$part/themes/generate.py" "$out"
rsvg-convert -w 1920 "$out/usr/share/wallpapers/ValconDark/contents/images/3840x2160.svg" -o config/wallpaper.png
for f in "$out"/usr/share/wallpapers/*/contents/images/*.svg \
	"$out"/usr/share/plasma/look-and-feel/*/contents/previews/*.svg; do
	rsvg-convert "$f" -o "${f%.svg}.png"
	rm "$f"
done

mkdir -p "$out/usr/share/kwin/scripts/krohnkite"
python3 -m zipfile -e "$part/downloads/krohnkite.kwinscript" "$out/usr/share/kwin/scripts/krohnkite"
mkdir -p "$out/usr/share/doc/krohnkite"
mv "$out/usr/share/valcon/krohnkite-LICENSE" "$out/usr/share/doc/krohnkite/copyright"
