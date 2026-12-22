#!/bin/sh
# Run by build.sh inside the build chroot: generate the themes and the startup, compile the
# window decoration and unpack downloads.
# usage: prepare.sh INCLUDES_DIR
set -eu
part=$(dirname "$0")
out=$1

python3 "$part/themes/generate.py" "$out"
python3 "$part/icons/generate.py" "$out" art/logo.svg
python3 "$part/plasma-style/generate.py" "$out"
python3 "$part/fonts/generate.py" "$out" "$part/downloads/Saira.ttf"
python3 "$part/startup/generate.py" "$out" art/logo.svg "$part/startup/scene.h"
python3 "$part/startup/start_menu.py" art/logo.svg "$out/usr/share/grub/themes/valcon" config/live-theme
python3 "$part/startup/sound.py" "$part/desktop-login.wav"
mkdir -p "$out/usr/share/sounds/valcon/stereo"
oggenc -Q -q 5 -o "$out/usr/share/sounds/valcon/stereo/desktop-login.oga" "$part/desktop-login.wav"

# The window decoration is a compiled plugin.
cmake -S "$part/decoration" -B "$part/decoration/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr
cmake --build "$part/decoration/build" --parallel
DESTDIR=$(realpath "$out") cmake --install "$part/decoration/build" --strip

# So is the part of crash recovery that lives in the window manager.
cmake -S "$part/rescue" -B "$part/rescue/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr
cmake --build "$part/rescue/build" --parallel
DESTDIR=$(realpath "$out") cmake --install "$part/rescue/build" --strip

cc -O2 -Wall -Wextra -s -o "$out/usr/libexec/valcon-boot-end" "$part/startup/boot-end.c" -lpng -lX11 -lXfixes

# The startup writes in Saira. Its licence goes with every copy.
mkdir -p "$out/usr/share/doc/saira"
cp "$part/downloads/Saira-OFL.txt" "$out/usr/share/doc/saira/copyright"

for f in "$out"/usr/share/wallpapers/*/contents/images/*.svg \
	"$out"/usr/share/plasma/look-and-feel/*/contents/previews/*.svg; do
	rsvg-convert "$f" -o "${f%.svg}.png"
	rm "$f"
done

mkdir -p "$out/usr/share/kwin/scripts/krohnkite"
python3 -m zipfile -e "$part/downloads/krohnkite.kwinscript" "$out/usr/share/kwin/scripts/krohnkite"
mkdir -p "$out/usr/share/doc/krohnkite"
mv "$out/usr/share/valcon/krohnkite-LICENSE" "$out/usr/share/doc/krohnkite/copyright"
