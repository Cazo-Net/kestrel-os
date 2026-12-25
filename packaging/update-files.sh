#!/bin/sh
# Collect Valcon's own files that changed since the image of 24 December 2026.
#
#   update-files.sh DIR      copy them to DIR
#   update-files.sh --list   only name them, as "PATH<tab>FILE IN THE REPOSITORY"
#   update-files.sh --needs  name the packages that were added to the image since then
#   update-files.sh --built  name the packages of KDE that app-start/build.sh builds, as "NAME VERSION"
#
# A file that was changed once stays in the list for good, also when a later commit takes the
# change back: dpkg deletes a file that is missing from the next version of its package.
# It stops at a change that an update can't carry, so that none is left out without a word.
# A commit that only changes how an image is built, and not what is in it, says so with the line
# "Image-Build-Only: yes" at the end of its message. An update leaves it out.
# Needs the repository's history back to that image.
set -eu
top=$(cd "$(dirname "$0")/.." && pwd)
base=2732c4b20387f1b7fefd95c3c47703d6249d931f
git -C "$top" cat-file -e "$base^{commit}" 2>/dev/null ||
	{ echo "update-files.sh needs the history back to $base: git fetch --unshallow" >&2; exit 1; }
kde=desktop/desktops/kde
files_in=/usr/share/valcon-system/files
kept=$(mktemp)
trap 'rm -f "$kept"' EXIT
stop() { echo "update-files.sh: $1: $2" >&2; exit 1; }

# Is a file, which no update can carry, again as it was in the image, or gone again? Then nothing is missing.
taken_back() {
	if [ -e "$top/$1" ]; then
		git -C "$top" show "$base:$1" 2>/dev/null | cmp -s - "$top/$1"
	else
		! git -C "$top" cat-file -e "$base:$1" 2>/dev/null
	fi
}

# KDE's programs with Valcon's look are packages of their own, and only a higher number brings a new one to a computer.
# So the number has to be newer than the last change of the file.
kde_programs() {
	raised=$(git -C "$top" log -1 --format=%H -G '^version=' "$base..HEAD" -- "$kde/apps/build.sh")
	[ -n "$raised" ] && later=$(git -C "$top" log --no-merges --invert-grep --grep='^Image-Build-Only: yes$' --format=%h "$raised..HEAD" -- "$1") &&
		[ -z "$later" ] ||
		stop "$1" "raise the number after ~valcon in $kde/apps/build.sh, and add those packages to the update"
}

# Every content that Valcon gave a file so far, as "SHA256  PATH", and "image  PATH" when the image has the file.
known() {
	! git -C "$top" cat-file -e "$base:$2" 2>/dev/null || echo "image  $1"
	for commit in "$base" $(git -C "$top" rev-list --full-history "$base..HEAD" -- "$2"); do
		git -C "$top" cat-file -e "$commit:$2" 2>/dev/null || continue
		echo "$(git -C "$top" show "$commit:$2" | sha256sum | cut -d' ' -f1)  $1"
	done | LC_ALL=C sort -u
}

list() {
	changed=$(git -C "$top" log --invert-grep --grep='^Image-Build-Only: yes$' --no-renames --format= --name-only -c "$base..HEAD" -- desktop) || exit 1
	printf '%s\n' "$changed" | LC_ALL=C sort -u |
	while read -r file; do
		case $file in
			desktop/*/includes/*.md) path=${file#desktop/*/includes} ;;    # the knowledge of Valcon AI
			# Not in an image, in a package of its own, or in ready-made disks alone.
			*/tests/* | *.md | desktop/tools/* | desktop/vm/* | desktop/build.sh | desktop/ai/handbook.py | desktop/gaming/make-anticheat-list | */build-packages.list) continue ;;
			*/packages.list) continue ;;    # see --needs
			# The installer is only in the image. finish-install removes it from the installed system.
			desktop/installer/hooks/* | desktop/installer/ntfs-order.c | desktop/installer/includes/usr/share/valcon/* | \
			desktop/installer/includes/usr/lib/calamares/* | desktop/installer/includes/usr/bin/install-valcon) continue ;;
			desktop/common/hooks/0520-valcon-root-terminal.hook.chroot) continue ;;    # valcon-system.postinst does it
			desktop/common/hooks/0525-valcon-sound-profiles.hook.chroot) continue ;;    # valcon-system.postinst does it
			desktop/security/hooks/08[12]0-valcon-*.hook.chroot) continue ;;    # valcon-system.postinst does it
			desktop/apps/hooks/0540-apps.hook.chroot)    # dpkg makes the two indexes when an update brings their files
				[ "$(git -C "$top" show "$base:$file")" = "$(sed '/^# Two indexes/,/^update-desktop-database /d' "$top/$file")" ] && continue
				stop "$file" "an update only carries the indexes of the kinds of files" ;;
			desktop/common/hooks/0530-valcon-fonts.hook.chroot) continue ;;    # valcon-system.postinst does it
			desktop/settings/hooks/0656-valcon-updates-fetch.hook.chroot) continue ;;    # valcon-system.postinst does it
			desktop/desktops/kde/includes/etc/xdg/kwinrc)    # valcon-system.postinst changes these two lines
				grep -v '^#' "$top/$file" > "$kept"
				git -C "$top" show "$base:$file" | sed '/^#/d; s/^AnimationDuration=700$/AnimationDuration=460/; s/^ElectricBorderPushbackPixels=0$/&\nSeparateScreenFocus=false/' |
					cmp -s - "$kept" && continue
				stop "$file" "an update only carries the time of the minimize motion and the keyboard between screens" ;;
			desktop/desktops/kde/hooks/0670-valcon-start.hook.chroot)    # valcon-system.postinst moves thermald
				git -C "$top" show "$base:$file" | sed 's/switcheroo-control udisks2/switcheroo-control thermald udisks2/; s/= 7 \]/= 8 ]/' |
					cmp -s - "$top/$file" && continue
				stop "$file" "an update only carries the start of thermald" ;;
			desktop/apps/hooks/0545-apps-start.hook.chroot) continue ;;    # valcon-system.postinst does it
			desktop/desktops/kde/hooks/9910-valcon-qml.hook.chroot) continue ;;    # an installed system compiles at the first login
			desktop/desktops/kde/prepare.sh | desktop/common/hooks/0900-valcon-fast-boot.hook.chroot)    # for that hook, and for live systems
				# The same sound with another number of the file
				grep -v 'valcon-build\|9910-valcon-qml\|valcon-own-certificate\|\*-ssl-cert$' "$top/$file" | sed 's/^\(oggenc .*\) -s 1 /\1 /' > "$kept"
				git -C "$top" show "$base:$file" | cmp -s - "$kept" && continue
				stop "$file" "an update can't carry this yet, see packaging/README.md" ;;
			desktop/desktops/kde/app-start/*) continue ;;    # packages of their own, see --built
			desktop/common/hooks/0515-valcon-sound-firmware.hook.chroot) continue ;;    # comes from the two files below
			desktop/common/archives/valcon-linux.pref | desktop/common/includes/etc/apt/*/valcon-firmware.* | desktop/apps/includes/etc/apt/apt.conf.d/50valcon-pyside-start | \
				desktop/settings/includes/etc/apt/apt.conf.d/51valcon-downloads)
				path=/usr/share/valcon-system/${file##*/} ;;    # valcon-system.postinst copies it to /etc/apt
			# The image has these in no package, or in the place of a file of Debian's. valcon-system.postinst puts them
			# in place where the owner has not changed them, see known().
			desktop/apps/includes/etc/xdg/mimeapps.list | desktop/common/includes/usr/local/bin/xdg-open | desktop/ai/includes/etc/valcon-ai/config.toml | \
				$kde/includes/etc/skel/.config/okularpartrc | $kde/includes/etc/xdg/haruna/haruna.conf | $kde/includes/etc/xdg/kde.org/krecorder.conf | \
				$kde/includes/etc/xdg/kwinrulesrc | $kde/includes/etc/xdg/klipperrc | $kde/includes/usr/local/bin/haruna | \
				desktop/graphics/includes/etc/default/grub.d/valcon-complete-linux.cfg | desktop/graphics/includes/etc/grub.d/43_valcon-older-linux | \
				$kde/includes/etc/xdg/autostart/valcon-welcome.desktop | desktop/setup/includes/etc/xdg/autostart/valcon-after-setup.desktop | \
				desktop/storage/includes/etc/xdg/autostart/valcon-storage.desktop)
				path=$files_in/${file#*/includes/} ;;
			$kde/shell/LockScreen.qml) path=$files_in/usr/share/plasma/shells/org.kde.plasma.desktop/contents/lockscreen/LockScreen.qml ;;
			$kde/shell/Clock.qml) path=/usr/share/plasma/plasmoids/com.cazonet.valcon.clock/contents/ui/DigitalClock.qml ;;
			$kde/shell/Calendar.qml) path=/usr/share/plasma/plasmoids/com.cazonet.valcon.clock/contents/ui/CalendarView.qml ;;
			$kde/home/*.qml) path=/usr/share/plasma/plasmoids/com.cazonet.valcon.home/contents/ui/${file##*/} ;;
			$kde/hooks/0630-valcon-app-names.hook.chroot) path=/usr/share/valcon-system/app-names ;;    # valcon-system.postinst runs it
			desktop/installer/includes/usr/share/valcon/finish-install) continue ;;    # only runs while Valcon is installed
			desktop/apps/traffic/*) echo "+traffic"; continue ;;
			desktop/desktops/kde/wallpapers/*) echo "+wallpapers"; continue ;;
			$kde/startup/boot-end.c) echo "+boot-end"; continue ;;
			desktop/apps/native/shared/look.*) kde_programs "$file"; echo "+desktop/apps/native"; continue ;;
			desktop/apps/native/*) echo "+desktop/apps/native"; continue ;;
			$kde/frame/shape.h) kde_programs "$file"; printf '+%s\n' desktop/apps/native $kde/decoration $kde/style; continue ;;
			$kde/frame/frame.h) printf '+%s\n' $kde/decoration $kde/style; continue ;;
			$kde/x11pid.h) printf '+%s\n' $kde/games $kde/rescue; continue ;;
			$kde/decoration/* | $kde/files/* | $kde/games/* | $kde/minimize/* | $kde/rescue/* | $kde/screencast/* | \
				$kde/screenshot/* | $kde/style/* | $kde/system/*)
				part=${file#$kde/}; echo "+$kde/${part%%/*}"; continue ;;
			$kde/apps/*) kde_programs "$file"; continue ;;
			desktop/desktops/kde/includes/*) path=${file#desktop/desktops/kde/includes} ;;
			desktop/*/includes/*) path=${file#desktop/*/includes} ;;
			*) taken_back "$file" && continue
				stop "$file" "an update can't carry this yet, see packaging/README.md" ;;
		esac
		# A file that came and went between two images was never in one.
		if [ ! -e "$top/$file" ]; then
			git -C "$top" cat-file -e "$base:$file" 2>/dev/null || continue
			stop "$file" "is gone, and an update can't take files away yet"
		fi
		# Debian's packages own the others, or the build changes them. An update could break those.
		case $path in
			/usr/*valcon*) printf '%s\t%s\n' "$path" "$file" ;;
			*) taken_back "$file" && continue
				stop "$file" "an update can only replace files of Valcon in /usr" ;;
		esac
	done
}

if [ "$1" = --needs ]; then
	added=$(git -C "$top" diff "$base" HEAD -- 'desktop/*packages.list' ':!*build-packages.list' ':!desktop/tools')
	printf '%s\n' "$added" | sed -n 's/^+\([a-z0-9][a-z0-9.+-]*\).*/\1/p' | LC_ALL=C sort -u
	exit 0
fi
if [ "$1" = --built ]; then
	build=$top/desktop/desktops/kde/app-start/build.sh
	suffix=$(sed -n 's/.*(%s\(+~valcon[0-9]*\)).*/\1/p' "$build")
	[ -n "$suffix" ] || stop "$build" "has no version of Valcon"
	# Lines like: build SOURCE VERSION "CHANGE" PACKAGE...
	sed -n ':a; /\\$/ { N; s/\\\n//; ba }; s/^build \([^ ]*\) \([^ ]*\) "[^"]*"/\2/p' "$build" |
	while read -r version names; do
		for name in $names; do echo "$name $version$suffix"; done
	done
	exit 0
fi
# A line that starts with + names what has to be compiled, once for all of its files.
# Not "list | awk": a pipe would hide that list stopped, and half of the changes would be packed.
files=$(list)
files=$(printf '%s\n' "$files" | awk '!seen[$0]++')
[ "$1" != --list ] || { printf '%s\n' "$files"; exit 0; }
printf '%s\n' "$files" | while IFS="$(printf '\t')" read -r path file; do
	[ -n "$path" ] || continue
	if [ "$path" = +traffic ]; then     # the counter of Valcon Monitor is compiled: clang, gcc, make and libbpf-dev
		cp -r "$top/desktop/apps/traffic" "$1.traffic"
		make -s -C "$1.traffic" clean install DESTDIR="$1"
		rm -r "$1.traffic"
		continue
	fi
	if [ "$path" = +wallpapers ]; then    # they are drawn: python3-numpy, python3-pil and librsvg2-bin
		python3 "$top/desktop/desktops/kde/wallpapers/generate.py" "$1"
		continue
	fi
	if [ "$path" = +boot-end ]; then     # as in prepare.sh, but without drawing the pictures
		cp -r "$top/$kde/startup" "$1.startup"
		(cd "$top/$kde/startup" && python3 -Bc 'import generate; print(generate.header())' . "$top/desktop/art/logo.svg" .) > "$1.startup/scene.h"
		mkdir -p "$1/usr/libexec"
		cc -O2 -Wall -Wextra -s -o "$1/usr/libexec/valcon-boot-end" "$1.startup/boot-end.c" -lpng -lX11 -lXfixes
		rm -r "$1.startup"
		continue
	fi
	if [ "$path" != "${path#+}" ]; then     # the same way as desktop/build.sh and prepare.sh; needs both build-packages.list
		part=${path#+}
		mkdir -p "$1.compile"
		cp -r "$top/$kde/frame" "$top/$kde/x11pid.h" "$top/$part" "$1.compile/"
		[ "$part" != desktop/apps/native ] || cp "$top/$kde/frame/shape.h" "$1.compile/native/shared/"
		cmake -S "$1.compile/${part##*/}" -B "$1.compile/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr >/dev/null
		cmake --build "$1.compile/build" --parallel
		DESTDIR=$(realpath -m "$1") cmake --install "$1.compile/build" --strip
		rm -r "$1.compile"
		continue
	fi
	mkdir -p "$1$(dirname "$path")"
	cp -P --preserve=mode "$top/$file" "$1$path"
	case $path in
		$files_in/*) known "${path#"$files_in"}" "$file" >> "$1$files_in.known" ;;
	esac
done
