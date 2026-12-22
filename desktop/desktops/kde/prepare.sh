#!/bin/sh
# Run by build.sh inside the build chroot: generate the themes and the startup, compile the window
# decoration, the widget style and a startup program, and unpack downloads.
# usage: prepare.sh INCLUDES_DIR
set -eu
part=$(dirname "$0")
out=$1

python3 "$part/themes/generate.py" "$out"
python3 "$part/icons/generate.py" "$out" art/logo.svg
python3 "$part/plasma-style/generate.py" "$out"
python3 "$part/terminal/symbols.py" "$out" art/logo.svg
python3 "$part/startup/generate.py" "$out" art/logo.svg "$part/startup/scene.h"
python3 "$part/startup/start_menu.py" art/logo.svg "$out/usr/share/grub/themes/valcon" config/live-theme
python3 "$part/startup/sound.py" "$part/desktop-login.wav"
mkdir -p "$out/usr/share/sounds/valcon/stereo"
oggenc -Q -q 5 -o "$out/usr/share/sounds/valcon/stereo/desktop-login.oga" "$part/desktop-login.wav"

# The lock screen and the volume display go into Plasma's shell with the hook
# 0640-valcon-shell. The logout screen is part of every theme.
mkdir -p "$out/usr/share/valcon/shell"
cp "$part/shell/LockScreen.qml" "$part/shell/OsdItem.qml" "$out/usr/share/valcon/shell/"
for theme in "$out"/usr/share/plasma/look-and-feel/*; do
	mkdir -p "$theme/contents/logout"
	cp "$part/shell/Logout.qml" "$part/shell/countdown.js" "$theme/contents/logout/"
done

# The window decoration and the widget style are compiled plugins.
for plugin in decoration style; do
	cmake -S "$part/$plugin" -B "$part/$plugin/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr
	cmake --build "$part/$plugin/build" --parallel
	DESTDIR=$(realpath "$out") cmake --install "$part/$plugin/build" --strip
done

cc -O2 -Wall -Wextra -s -o "$out/usr/libexec/valcon-boot-end" "$part/startup/boot-end.c" -lpng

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
