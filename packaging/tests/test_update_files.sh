#!/bin/sh
# Check that update-files.sh lists what an update carries, and stops with an error, without
# giving half of the files, at a change that an update can't carry.
#
#   test_update_files.sh
#
# Needs git. Works in a small repository of its own, whose first commit plays the image.
set -eu
top=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; exit 1; }
commit() {    # commit FILE [TEXT]
	mkdir -p "$(dirname "$1")"
	echo "${2:-test}" >> "$1"
	git add .
	git -c user.name=test -c user.email=test@localhost -c commit.gpgsign=false commit -qm test
}

git init -q "$work/valcon"
cd "$work/valcon"
commit desktop/common/packages.list old-package
commit desktop/common/hooks/0100-old.hook.chroot
commit desktop/desktops/kde/apps/build.sh 'version=$source+~valcon1'
commit desktop/apps/includes/etc/xdg/mimeapps.list first
mkdir packaging
sed "s/^base=.*/base=$(git rev-parse HEAD)/" "$top/packaging/update-files.sh" > packaging/update-files.sh

commit desktop/common/includes/usr/lib/valcon/first
commit desktop/common/includes/usr/lib/valcon/second
commit desktop/common/packages.list new-package
commit desktop/apps/build-packages.list compiler
sh packaging/update-files.sh "$work/carried"
[ "$(cd "$work/carried" && find . -type f | LC_ALL=C sort | tr '\n' ' ')" = "./usr/lib/valcon/first ./usr/lib/valcon/second " ] ||
	fail "the new files of Valcon are not what it copies"
[ "$(sh packaging/update-files.sh --needs)" = new-package ] || fail "it doesn't name the new package"
pass "it copies the new files of Valcon and names the new package"

commit desktop/ai/includes/usr/share/valcon-ai/note.md
commit desktop/ai/README.md
commit desktop/common/hooks/0100-old.hook.chroot more
sed -i '$d' desktop/common/hooks/0100-old.hook.chroot
git -c user.name=test -c user.email=test@localhost -c commit.gpgsign=false commit -qam back
[ "$(sh packaging/update-files.sh --list | grep -c 'md$')" = 1 ] || fail "it leaves out a text of Valcon AI, or takes a README"
pass "it takes the texts of Valcon AI, and goes on after a change that was taken back"

# A file of the image that is in no package, and one that came later.
commit desktop/apps/includes/etc/xdg/mimeapps.list second
commit desktop/apps/includes/etc/xdg/mimeapps.list third
commit desktop/desktops/kde/includes/etc/xdg/haruna/haruna.conf
sh packaging/update-files.sh "$work/kept"
known=$work/kept/usr/share/valcon-system/files.known
[ "$(grep -c '^image' "$known")" = 1 ] && [ "$(grep -vc '^image' "$known")" = 4 ] || fail "it doesn't know every content that a file had"
for file in etc/xdg/mimeapps.list etc/xdg/haruna/haruna.conf; do
	grep -qxF "$(sha256sum < "$work/kept/usr/share/valcon-system/files/$file" | cut -d' ' -f1)  /$file" "$known" || fail "it doesn't know the newest $file"
done
pass "it knows every content that Valcon gave to a file which is in no package"

# Two files of one part, and one that two parts share.
commit desktop/apps/native/files/window.cpp
commit desktop/apps/native/files/view.cpp
commit desktop/desktops/kde/x11pid.h
commit desktop/desktops/kde/rescue/rescue.cpp
commit desktop/desktops/kde/startup/boot-end.c
[ "$(sh packaging/update-files.sh --list | grep '^+' | LC_ALL=C sort | tr '\n' ' ')" = "+boot-end +desktop/apps/native +desktop/desktops/kde/games +desktop/desktops/kde/rescue " ] ||
	fail "it doesn't name each compiled part once"
pass "it names each compiled part once"

commit desktop/apps/native/shared/look.h
! sh packaging/update-files.sh --list > /dev/null 2>&1 || fail "it forgets KDE's programs, which are compiled with the same file"
sed -i s/valcon1/valcon2/ desktop/desktops/kde/apps/build.sh
commit desktop/desktops/kde/apps/build.sh '# a new number'
sh packaging/update-files.sh --list > /dev/null || fail "it stops although KDE's programs have a new number"
commit desktop/apps/native/shared/look.h
! sh packaging/update-files.sh --list > /dev/null 2>&1 || fail "it forgets a change after the new number"
sed -i s/valcon2/valcon3/ desktop/desktops/kde/apps/build.sh
commit desktop/desktops/kde/apps/build.sh '# a newer number'
sh packaging/update-files.sh --list > /dev/null || fail "it stops although KDE's programs have a newer number"
pass "it asks for a new number of KDE's programs after each change"

# In the middle of the alphabet, so that the files before it could be packed without the ones after it.
commit desktop/common/includes/usr/lib/debian-file
for way in --list "$work/out"; do
	! sh packaging/update-files.sh "$way" > "$work/said" 2> "$work/error" || fail "it goes on after a change that it can't carry ($way)"
	grep -q 'usr/lib/debian-file' "$work/error" || fail "it doesn't name the file ($way)"
	[ ! -s "$work/said" ] && [ ! -e "$work/out" ] || fail "it gives half of the files ($way)"
done
pass "it stops at a change that it can't carry, names it and gives nothing"
