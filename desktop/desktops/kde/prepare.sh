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
python3 "$part/wallpapers/generate.py" "$out"
python3 "$part/terminal/symbols.py" "$out" art/logo.svg
python3 "$part/fonts/generate.py" "$out" "$part/downloads/Saira.ttf"
python3 "$part/startup/generate.py" "$out" art/logo.svg "$part/startup/scene.h"
python3 "$part/light/generate.py" "$out"
python3 "$part/startup/start_menu.py" art/logo.svg "$out/usr/share/grub/themes/valcon" config/live-theme
python3 "$part/startup/sound.py" "$part/desktop-login.wav"
mkdir -p "$out/usr/share/sounds/valcon/stereo"
oggenc -Q -q 5 -s 1 -o "$out/usr/share/sounds/valcon/stereo/desktop-login.oga" "$part/desktop-login.wav"

# The falcon as a line icon, for the bar
install -D -m 644 art/logo.svg "$out/usr/share/valcon/lines/falcon.line.svg"
# The face of the clock goes into a copy of Plasma's clock with the hook 0600-valcon-clock.
install -D -m 644 "$part/shell/Clock.qml" "$out/usr/share/valcon/clock/DigitalClock.qml"
install -D -m 644 "$part/shell/Calendar.qml" "$out/usr/share/valcon/clock/CalendarView.qml"
# The home screen goes into a copy of Plasma's desktop with the hook 0605-valcon-home.
mkdir -p "$out/usr/share/valcon/home"
cp "$part"/home/*.qml "$out/usr/share/valcon/home/"
# These take the place of Plasma's with the hook 0640-valcon-shell.
mkdir -p "$out/usr/share/valcon/shell"
cp "$part/shell/WidgetExplorer.qml" "$part/shell/LockScreen.qml" "$part/shell/OsdItem.qml" "$part/shell/DelegatePopup.qml" "$out/usr/share/valcon/shell/"

# The window decoration, the widget style and what the home screen reads are compiled plugins.
for plugin in decoration style system files minimize; do
	cmake -S "$part/$plugin" -B "$part/$plugin/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr
	cmake --build "$part/$plugin/build" --parallel
	DESTDIR=$(realpath "$out") cmake --install "$part/$plugin/build" --strip
done

# So are the parts of crash recovery and of game mode that live in the window manager, and what shows the screen to
# other programs without 3D.
for plugin in rescue games screenshot screencast; do
	cmake -S "$part/$plugin" -B "$part/$plugin/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr
	cmake --build "$part/$plugin/build" --parallel
	DESTDIR=$(realpath "$out") cmake --install "$part/$plugin/build" --strip
done

cc -O2 -Wall -Wextra -s -o "$out/usr/libexec/valcon-boot-end" "$part/startup/boot-end.c" -lpng -lX11 -lXfixes
# The hook 9910-valcon-qml compiles the bars' QML files with this and then deletes it.
mkdir -p "$out/usr/lib/valcon-build"
cp /usr/lib/qt6/libexec/qmlcachegen /usr/lib/*/libQt6QmlCompiler.so.6 "$out/usr/lib/valcon-build/"

# The loading screen speaks Wayland. Its protocols' licence goes with every copy.
protocols="$part/startup/protocols"
mkdir -p "$protocols" "$out/usr/share/doc/valcon-loading"
for file in "$part/startup/wlr-layer-shell-unstable-v1.xml" /usr/share/wayland-protocols/stable/*/viewporter.xml \
	/usr/share/wayland-protocols/stable/*/xdg-shell.xml; do
	protocol=$(basename "$file" .xml)
	wayland-scanner client-header "$file" "$protocols/$protocol.h"
	wayland-scanner private-code "$file" "$protocols/$protocol.c"
	echo "$protocol:"
	sed -n '/<copyright>/,/<\/copyright>/{/copyright>/d;p}' "$file"
done > "$out/usr/share/doc/valcon-loading/copyright"
cc -O2 -Wall -Wextra -s -I"$protocols" -o "$out/usr/libexec/valcon-loading" "$part/startup/loading.c" \
	"$protocols"/*.c -lpng -lwayland-client -lsystemd

# The desktop and the startup write in Saira. Its licence goes with every copy.
mkdir -p "$out/usr/share/doc/saira"
cp "$part/downloads/Saira-OFL.txt" "$out/usr/share/doc/saira/copyright"

for f in "$out"/usr/share/wallpapers/*/contents/images/*.svg \
	"$out"/usr/share/plasma/look-and-feel/*/contents/previews/*.svg; do
	rsvg-convert "$f" -o "${f%.svg}.png"
	# Most screens need only a quarter of the points. Opening the full picture there takes
	# four times as long, at the login screen and again when the desktop starts.
	case $f in */wallpapers/*) rsvg-convert -w 1920 "$f" -o "${f%/*}/1920x1080.png" ;; esac
	rm "$f"
done
# Small versions, for the list in Valcon Customize.
python3 -I - "$out" <<-'EOF'
	import pathlib, sys
	from PIL import Image
	for picture in pathlib.Path(sys.argv[1]).glob("usr/share/wallpapers/*/contents/images/*.png"):
	    small = Image.open(picture).convert("RGB").resize((640, 360), Image.Resampling.LANCZOS)
	    small.save(picture.parent.parent / "screenshot.jpg", quality=88)
EOF

mkdir -p "$out/usr/share/kwin/scripts/krohnkite"
python3 -m zipfile -e "$part/downloads/krohnkite.kwinscript" "$out/usr/share/kwin/scripts/krohnkite"
patch -d "$out/usr/share/kwin/scripts/krohnkite" -p1 < "$part/krohnkite.patch"
mkdir -p "$out/usr/share/doc/krohnkite"
mv "$out/usr/share/valcon/krohnkite-LICENSE" "$out/usr/share/doc/krohnkite/copyright"
