#!/bin/sh
# Collect Valcon's own files that changed since the image of 24 December 2026.
#
#   update-files.sh DIR      copy them to DIR
#   update-files.sh --list   only name them, as "PATH<tab>FILE IN THE REPOSITORY"
#   update-files.sh --needs  name the packages that were added to the image since then
#
# A file that was changed once stays in the list for good, also when a later commit takes the
# change back: dpkg deletes a file that is missing from the next version of its package.
# It stops at a change that an update can't carry, so that none is left out without a word.
# Needs the repository's history back to that image.
set -eu
top=$(cd "$(dirname "$0")/.." && pwd)
base=2732c4b20387f1b7fefd95c3c47703d6249d931f
git -C "$top" cat-file -e "$base^{commit}" 2>/dev/null ||
	{ echo "update-files.sh needs the history back to $base: git fetch --unshallow" >&2; exit 1; }
stop() { echo "update-files.sh: $1: $2" >&2; exit 1; }

list() {
	git -C "$top" log --no-renames --format= --name-only -c "$base..HEAD" -- desktop | LC_ALL=C sort -u |
	while read -r file; do
		case $file in
			# Not in an image, in a package of its own, or in ready-made disks alone.
			*/tests/* | *.md | desktop/tools/* | desktop/vm/* | desktop/build.sh | desktop/gaming/make-anticheat-list | */build-packages.list) continue ;;
			*/packages.list) continue ;;    # see --needs
			desktop/common/hooks/0520-valcon-root-terminal.hook.chroot) continue ;;    # valcon-system.postinst does it
			desktop/common/hooks/0525-valcon-sound-profiles.hook.chroot) continue ;;    # valcon-system.postinst does it
			desktop/apps/hooks/0540-apps.hook.chroot)    # dpkg makes the two indexes when an update brings their files
				[ "$(git -C "$top" show "$base:$file")" = "$(sed '/^# Two indexes/,/^update-desktop-database /d' "$top/$file")" ] && continue
				stop "$file" "an update only carries the indexes of the kinds of files" ;;
			desktop/desktops/kde/includes/etc/xdg/kwinrc)    # valcon-system.postinst changes this one line
				git -C "$top" show "$base:$file" | sed 's/^AnimationDuration=700$/AnimationDuration=460/' | cmp -s - "$top/$file" && continue
				stop "$file" "an update only carries the time of the minimize motion" ;;
			desktop/desktops/kde/hooks/0670-valcon-start.hook.chroot)    # valcon-system.postinst moves thermald
				git -C "$top" show "$base:$file" | sed 's/switcheroo-control udisks2/switcheroo-control thermald udisks2/; s/= 7 \]/= 8 ]/' |
					cmp -s - "$top/$file" && continue
				stop "$file" "an update only carries the start of thermald" ;;
			desktop/common/hooks/0515-valcon-sound-firmware.hook.chroot) continue ;;    # comes from the two files below
			desktop/common/archives/valcon-linux.pref | desktop/common/includes/etc/apt/*/valcon-firmware.*)
				path=/usr/share/valcon-system/${file##*/} ;;    # valcon-system.postinst copies it to /etc/apt
			desktop/apps/includes/etc/xdg/mimeapps.list) path=/usr/share/valcon-system/mimeapps.list ;;    # and this one to /etc/xdg
			desktop/installer/includes/usr/share/valcon/finish-install) continue ;;    # only runs while Valcon is installed
			desktop/apps/traffic/*) echo "+traffic"; continue ;;
			desktop/desktops/kde/includes/*) path=${file#desktop/desktops/kde/includes} ;;
			desktop/*/includes/*) path=${file#desktop/*/includes} ;;
			*) stop "$file" "an update can't carry this yet, see packaging/README.md" ;;
		esac
		# A file that came and went between two images was never in one.
		if [ ! -e "$top/$file" ]; then
			git -C "$top" cat-file -e "$base:$file" 2>/dev/null || continue
			stop "$file" "is gone, and an update can't take files away yet"
		fi
		# Debian's packages own the others, or the build changes them. An update could break those.
		case $path in
			/usr/*valcon*) printf '%s\t%s\n' "$path" "$file" ;;
			*) stop "$file" "an update can only replace files of Valcon in /usr" ;;
		esac
	done
}

if [ "$1" = --needs ]; then
	added=$(git -C "$top" diff "$base" HEAD -- 'desktop/*packages.list' ':!desktop/tools')
	printf '%s\n' "$added" | sed -n 's/^+\([a-z0-9][a-z0-9.+-]*\).*/\1/p' | LC_ALL=C sort -u
	exit 0
fi
# Not "list | uniq": a pipe would hide that list stopped, and half of the changes would be packed.
files=$(list)
files=$(printf '%s\n' "$files" | uniq)
[ "$1" != --list ] || { printf '%s\n' "$files"; exit 0; }
printf '%s\n' "$files" | while IFS="$(printf '\t')" read -r path file; do
	[ -n "$path" ] || continue
	if [ "$path" = +traffic ]; then     # the counter of Valcon Monitor is compiled: clang, gcc, make and libbpf-dev
		cp -r "$top/desktop/apps/traffic" "$1.traffic"
		make -s -C "$1.traffic" clean install DESTDIR="$1"
		rm -r "$1.traffic"
		continue
	fi
	mkdir -p "$1$(dirname "$path")"
	cp -P --preserve=mode "$top/$file" "$1$path"
done
