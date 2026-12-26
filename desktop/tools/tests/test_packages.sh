#!/bin/bash
# The tools' packages under their own names, and how they reach a Valcon that has them as valcon-NAME.
#
#   test_packages.sh
#
# It compiles nothing. ../package.sh, the part of build-packages.sh that writes the packages, packs
# made-up tools. The older packages are made the way the script wrote them then. Real dpkg installs
# them into empty folders, and real apt runs there the command of Valcon's updater against a
# repository of the new packages. Then the updater's own function removes the empty packages.
#
# Needs root (dpkg runs the packages' scripts in the folder as their system), dpkg, apt and python3.
# It changes nothing outside a folder of its own.
set -euo pipefail

real=$(cd "$(dirname "$0")/.." && pwd)
admin=$real/../settings/includes/usr/lib/valcon-settings/admin
[ "$(id -u)" = 0 ] || { echo "test_packages.sh needs root" >&2; exit 1; }
top=$(mktemp -d)
trap 'rm -rf "$top"' EXIT
chmod 755 "$top"
export SOURCE_DATE_EPOCH=1798000000 LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive
unset VERSION_SUFFIX
failed=0

say() { :; }
die() { echo "build-packages.sh: $*" >&2; exit 1; }
check() {    # check TEXT COMMAND...: the command has to succeed
	local text=$1
	shift
	if "$@"; then echo "PASS  $text"; else echo "FAIL  $text"; failed=1; fi
}
same() { [ "$1" = "$2" ] || { printf '      got:    %s\n      wanted: %s\n' "$1" "$2"; return 1; }; }

# A copy of this folder, so that a test can change the lists.
mkdir -p "$top/src/desktop/desktops/kde/icons"
cp -r "$real" "$top/src/desktop/tools"
cp "$real/../../VERSION" "$top/src/"
[ ! -d "$real/../desktops/kde/icons/brands" ] || cp -r "$real/../desktops/kde/icons/brands" "$top/src/desktop/desktops/kde/icons/"
here=$top/src/desktop/tools
work=$top/work
mkdir "$work"
. "$here/package.sh"

listed() { grep '^[^#]' "$here/packaging.list"; }
# upstream COMMAND: the tool's version as build-packages.sh passes it on
upstream() {
	[ "$1" != gowitness ] || { echo 3.2.2; return; }
	awk -F'|' -v n="$1" '!/^#/ && $2 == n {sub(/^v/, "", $4); print $4}' "$here/tools.list"
}

# files ROOT COMMAND DOCS WORD: a made-up tool, with the files in the places of the real one
files() {
	local root=$1 command=$2 docs=$3 word=$4 share
	mkdir -p "$root/usr/bin" "$root/usr/share/doc/$docs/licences"
	echo "Licence of $command" > "$root/usr/share/doc/$docs/licences/LICENSE"
	case $command in
		nuclei-templates|seclists)
			rmdir "$root/usr/bin"
			mkdir -p "$root/usr/share/$command"
			echo "$command $word" > "$root/usr/share/$command/data" ;;
		sqlmap)
			# The real one compiles its Python files when it is installed, under the package's name.
			share=/usr/share/${docs%sqlmap}sqlmap
			mkdir -p "$root$share" "$root/DEBIAN"
			echo "sqlmap $word" > "$root$share/sqlmap.py"
			ln -s "$share/sqlmap.py" "$root/usr/bin/sqlmap"
			printf '#!/bin/sh\nset -e\npy3compile -p %s %s\n' "$docs" "$share" > "$root/DEBIAN/postinst"
			printf '#!/bin/sh\nset -e\npy3clean -p %s %s\n' "$docs" "$share" > "$root/DEBIAN/prerm"
			chmod 755 "$root/DEBIAN/postinst" "$root/DEBIAN/prerm" ;;
		*)
			printf '#!/bin/sh\necho %s %s\n' "$command" "$word" > "$root/usr/bin/$command"
			chmod 755 "$root/usr/bin/$command" ;;
	esac
}

# old_package NAME VERSION DEPENDS ROOT: as build-packages.sh made valcon-NAME until the third update
old_package() {
	local name=$1 version=$2 depends=$3 root=$4 clash= over=
	case $name in ffuf|gobuster) clash=$name ;; esac
	case $name in gitleaks|sqlmap) over=$name ;; esac
	mkdir -p "$root/DEBIAN"
	{
		echo "Package: valcon-$name"
		echo "Version: $version"
		echo "Architecture: amd64"
		echo "Maintainer: CAZO NET <https://github.com/Cazo-Net/valcon-os>"
		echo "Installed-Size: 1"
		[ -z "$depends" ] || echo "Depends: $depends"
		[ -z "$clash" ] || printf 'Provides: %s\nConflicts: %s\nReplaces: %s\n' $clash $clash $clash
		[ -z "$over" ] || echo "Replaces: $over"
		echo "Section: net"
		echo "Priority: optional"
		echo "Homepage: https://github.com/Cazo-Net/valcon-os"
		echo "Description: $name"
		echo " Packaged for Valcon OS. Licence: x."
	} > "$root/DEBIAN/control"
	dpkg-deb --root-owner-group -Zxz --build "$root" "$out" >/dev/null
	rm -rf "$root"
}

# debian_package NAME VERSION [COMMAND]: a package of Debian's own, empty or with a command
debian_package() {
	local root=$work/debian-$1
	mkdir -p "$root/DEBIAN"
	[ -z "${3:-}" ] || files "$root" "$3" "$1" Debian
	printf 'Package: %s\nVersion: %s\nArchitecture: amd64\nMaintainer: Debian <x@debian.org>\nSection: net\nDescription: Debian'"'"'s %s\n' \
		"$1" "$2" "$1" > "$root/DEBIAN/control"
	dpkg-deb --root-owner-group -Zxz --build "$root" "$out" >/dev/null
	rm -rf "$root"
}

echo "# The packages as build-packages.sh writes them now"
new=$top/new
mkdir "$new"
out=$new
while IFS='|' read -r command pkg _ _ _ _; do
	files "$work/root-$command" "$command" "$pkg" new
	purpose="Made-up $command" licence=MIT homepage=
	needs=
	[ "$command" != nuclei ] || needs=nuclei-templates
	[ "$command" != httpx ] || give_way "$work/root-$command" httpx /usr/bin/httpx python3-httpx
	package "$command" "$(upstream "$command")" "$needs" "$work/root-$command"
	rm -rf "$work/root-$command"
done < <(listed)
build_meta
names=$(cd "$new" && ls | sed 's/_.*//' | sort | tr '\n' ' ')
ours=$(listed | cut -d'|' -f2 | sort | tr '\n' ' ')
olds=$(listed | cut -d'|' -f4 | sort | tr '\n' ' ')
check "Every tool has a package under its own name, and one with the old name" \
	same "$names" "$(echo $ours $olds valcon-opencl-icd valcon-tools | tr ' ' '\n' | sort | tr '\n' ' ')"
check "No package of a tool has valcon in its name" eval '! grep -q valcon <<<"$ours"'
field() { dpkg-deb -f "$new"/"$1"_*.deb "$2"; }
check "A new name takes the files of the old one, and never works beside it" \
	same "$(field katana Replaces) / $(field katana Breaks) / $(field katana Version)" "valcon-katana (<< 1.9.0-2) / valcon-katana (<< 1.9.0-2) / 1.9.0-2"
check "Metasploit's package has the name of Metasploit" \
	same "$(field metasploit-framework Replaces)" "valcon-msfconsole (<< 6.5.15-2)"
check "An old name is empty, says that it can go, and needs the new one" \
	same "$(field valcon-katana Section) $(field valcon-katana Depends) $(dpkg-deb -c "$new"/valcon-katana_*.deb | grep -cv '/$') $(field valcon-katana Description | grep -c 'can be removed')" \
	"oldlibs katana (>= 1.9.0-2) 0 1"
check "Nothing provides or conflicts with Debian's names any more" \
	eval '! for deb in "$new"/*.deb; do dpkg-deb -f "$deb" Provides Conflicts; done | grep -v "^Provides: opencl-icd$" | grep .'
depends=$(field valcon-tools Depends)
check "valcon-tools needs the tools by their own names, at least in the version of the new name" \
	eval '[[ $depends == *", katana (>= 1.9.0-2),"* && $depends == *"metasploit-framework (>= 6.5.15-2)"* && $depends == *"gitleaks (>= 8.30.1-2)"* && $depends == *", nmap,"* ]]'
check "It needs no old name" same "$(tr ',' '\n' <<<"$depends" | grep -c 'valcon-' || true)" 1    # valcon-opencl-icd
dpkg-deb -x "$new"/valcon-tools_*.deb "$work/meta"
entry() { grep -E '^(Name|Keywords)=' "$work/meta/usr/share/applications/valcon-$1.desktop" | tr '\n' ' '; }
check "The Start menu shows a tool's own name and finds it by its command" \
	same "$(entry nuclei)$(entry msfconsole)$(entry testssl)$(entry john)" \
	"Name=Nuclei Keywords=nuclei; Name=Metasploit Keywords=msfconsole; Name=testssl.sh Keywords=testssl; Name=John the Ripper Keywords=john; "
check "Each entry of the menu has its own name" \
	same "$(grep -h '^Name=' "$work/meta/usr/share/applications/"*.desktop | sort | uniq -d)" ""
check "The package brings the names and the old names" \
	eval 'cmp -s "$work/meta/usr/share/valcon-tools/names.list" "$here/names.list" && cmp -s "$work/meta/usr/share/valcon-tools/packaging.list" "$here/packaging.list"'
check "The same lists make the same empty package" eval '
	before=$(sha256sum < "$new"/valcon-katana_*.deb); packaging katana; old_name; [ "$before" = "$(sha256sum < "$new"/valcon-katana_*.deb)" ]'

echo "# What stops a build"
# stops TEXT MESSAGE COMMAND...: the command has to stop with this message
stops() {
	local text=$1 message=$2 said
	shift 2
	if said=$( (out=$top/none; mkdir -p "$out"; "$@") 2>&1 >/dev/null); then echo "FAIL  $text (it went on)"; failed=1
	elif [[ $said == *"$message"* ]]; then echo "PASS  $text"
	else echo "FAIL  $text: $said"; failed=1; fi
}
with_list() {    # with_list SED COMMAND...: run the command with a changed packaging.list
	local change=$1
	shift
	(here=$top/changed; rm -rf "$here"; cp -r "$top/src/desktop/tools" "$here"; sed -i "$change" "$here/packaging.list"; "$@")
}
purpose=x licence=x homepage=
mkdir -p "$work/empty"
stops "A version that installed systems would not take" "lower than 1.9.0-2" \
	with_list 's/^katana|katana|2|/katana|katana|1|/' package katana 1.9.0 "" "$work/empty"
stops "A version that Debian's own package would replace" "not higher than Debian's own ffuf 2.3.0-2" \
	with_list 's/^\(ffuf|.*|\)2.1.0-1+b9$/\12.3.0-2/' package ffuf 2.3.0 "" "$work/empty"
stops "A tool that the list of packages does not know" "newtool is not in packaging.list" package newtool 1 "" "$work/empty"
stops "A tool without a name of its own" "katana has no name in names.list" \
	eval '(here=$top/changed; rm -rf "$here"; cp -r "$top/src/desktop/tools" "$here"; sed -i "/^katana|/d" "$here/names.list"; work=$top/work2; mkdir -p "$work"; build_meta)'
mkdir "$top/bin"
cat > "$top/bin/apt-cache" <<-'END'
	#!/bin/sh
	# Debian's lists, as far as the test needs them: "apt-cache show NAME"
	grep "^$2 " "$LISTS" | while read -r _ version; do printf 'Package: %s\nVersion: %s\n\n' "$2" "$version"; done
END
chmod 755 "$top/bin/apt-cache"
debian_has() { printf '%s\n' "$@" > "$top/lists"; (PATH=$top/bin:$PATH LISTS=$top/lists check_debian); }
check "Debian's packages of today are known" debian_has "ffuf 2.1.0-1+b9" "gobuster 3.6.0-1+b10" "gitleaks 8.16.0-1+b12" "sqlmap 1.9.6-1" "nmap 7.95+dfsg-3"
stops "Debian gets a package with the name of one of ours" "Debian has its own amass 4.2.0-1" debian_has "amass 4.2.0-1"
stops "Debian gets a newer version of a package with our name" "Debian has its own sqlmap 1.9.6-1+deb13u1" debian_has "sqlmap 1.9.6-1" "sqlmap 1.9.6-1+deb13u1"

echo "# The versions"
# The highest version that each old name ever had: in the image of 24 December 2026 or in an update until the third.
shipped="amass 5.1.3|subfinder 2.17.0|dnsx 1.3.1-1|gau 2.2.4-1|gitleaks 8.30.1|bloodhound 9.11.2-1|naabu 2.8.0-1
fingerprintx 1.1.19|httpx 1.13.1-1|gowitness 3.2.2-1|katana 1.9.0-1|ffuf 2.3.0|gobuster 3.8.2|nuclei 3.11.1-1|zaproxy 2.17.1
dalfox 2.13.2|sqlmap 1.10.12|msfconsole 6.5.15-1|nuclei-templates 10.5.4|seclists 2026.2-1"
versions_rise() {
	local command version line
	[ "$(tr '|' '\n' <<<"$shipped" | wc -l)" = "$(listed | wc -l)" ] || return 1
	while read -r command version; do
		packaging "$command"
		dpkg --compare-versions "$moved" gt "$version" || { echo "      $old $moved is not above $version"; return 1; }
		dpkg --compare-versions "$(field "$pkg" Version)" ge "$moved" || return 1
		same "$(field "$old" Version)" "$moved" || return 1
		[ "$debian" = - ] || dpkg --compare-versions "$(field "$pkg" Version)" gt "$debian" || return 1
	done < <(tr '|' '\n' <<<"$shipped")
}
check "Every new version is above all that the old name had, and above Debian's" versions_rise

echo "# The systems from before"
before=$top/before
mkdir "$before"
out=$before
# What was in each image, and what the updates until the third brought (column 3; "-" when the tool came later).
while IFS='|' read -r name first third; do
	for version in $first $third; do
		[ "$version" != - ] || continue
		files "$work/old-$name" "$name" "valcon-$name" old
		needs=
		[ "$name" != nuclei ] || needs=valcon-nuclei-templates
		old_package "$name" "$version" "$needs" "$work/old-$name"
	done
done <<'END'
amass|5.1.3
subfinder|2.17.0
dnsx|1.3.1-1
gau|2.2.4|2.2.4-1
gitleaks|-|8.30.1
bloodhound|9.11.2|9.11.2-1
naabu|2.8.0-1
fingerprintx|1.1.19
httpx|1.13.1-1
gowitness|3.2.2|3.2.2-1
katana|1.9.0-1
ffuf|2.3.0
gobuster|3.8.2
nuclei|3.11.1-1
zaproxy|2.17.1
dalfox|2.13.1|2.13.2
sqlmap|-|1.10.12
msfconsole|6.5.15|6.5.15-1
nuclei-templates|10.5.4
seclists|2026.2|2026.2-1
END
debian_package gitleaks 8.16.0-1+b12 gitleaks
debian_package sqlmap 1.9.6-1 sqlmap
# Debian's packages that valcon-tools needs, empty.
others=$(tr ',' '\n' <<<"$depends, $(field valcon-opencl-icd Depends)" | sed 's/ *(.*//; s/ //g' | sort -u |
	grep -vxF -e valcon-opencl-icd $(printf -- '-e %s ' $ours))
for name in $others; do debian_package "$name" 1.0; done
cp "$new"/valcon-opencl-icd_*.deb "$before/"
# old_tools VERSION NAME...: valcon-tools from before, which needs these tools as Debian's own and the others as valcon-NAME
old_tools() {
	local version=$1 root=$work/old-tools needs=valcon-opencl-icd name
	shift
	mkdir -p "$root/DEBIAN" "$root/usr/share/valcon-tools" "$root/usr/bin" "$root/usr/share/applications"
	cp "$here/tools.list" "$root/usr/share/valcon-tools/"
	echo old > "$root/usr/bin/valcon-tools"
	printf '[Desktop Entry]\nName=nuclei\n' > "$root/usr/share/applications/valcon-nuclei.desktop"
	for name in $others; do needs="$needs, $name"; done
	for name in $(listed | cut -d'|' -f1); do
		case " $* " in *" $name "*) needs="$needs, $name" ;; *) needs="$needs, valcon-$name" ;; esac
	done
	printf 'Package: valcon-tools\nVersion: %s\nArchitecture: amd64\nMaintainer: CAZO NET <https://github.com/Cazo-Net/valcon-os>\nDepends: %s\nSection: net\nDescription: old\n' \
		"$version" "$needs" > "$root/DEBIAN/control"
	mkdir -p "$out"
	dpkg-deb --root-owner-group -Zxz --build "$root" "$out" >/dev/null
	rm -rf "$root"
}
version=$(field valcon-tools Version)
out=$before/image old_tools "${version}~image" gitleaks sqlmap
out=$before/third old_tools "${version}~third"

# The repository of the update, as a folder.
(cd "$new" && for deb in *.deb; do
	dpkg-deb -f "$deb"
	printf 'Filename: ./%s\nSize: %s\nSHA256: %s\n\n' "$deb" "$(stat -c %s "$deb")" "$(sha256sum "$deb" | cut -d' ' -f1)"
done > Packages)

# system NAME: an empty system in a folder, with a shell for the packages' scripts and apt set up for it alone
system() {
	root=$top/$1
	mkdir -p "$root"/var/lib/dpkg/{info,updates} "$root"/etc/apt/{apt.conf.d,preferences.d,sources.list.d,trusted.gpg.d} \
		"$root"/var/lib/apt/lists/partial "$root"/var/cache/apt/archives/partial "$root/var/log/apt" "$root/usr/share/dpkg" "$root/usr/bin"
	: > "$root/var/lib/dpkg/status"
	cp /usr/share/dpkg/*table "$root/usr/share/dpkg/"
	local file
	for file in /bin/sh $(ldd /bin/sh | grep -o '/[^ ]*'); do install -D "$(readlink -f "$file")" "$root$file"; done
	# In the place of Debian's two commands for Python files: they write down how they were called.
	for file in py3compile py3clean; do
		printf '#!/bin/sh\necho "%s $*" >> /scripts.log\n' "$file" > "$root/usr/bin/$file"
		chmod 755 "$root/usr/bin/$file"
	done
	for file in "$(command -v dpkg-divert)" $(ldd "$(command -v dpkg-divert)" | grep -o '/[^ ]*'); do
		[ -e "$root$file" ] || install -D "$(readlink -f "$file")" "$root$file"
	done
	echo "deb [trusted=yes] file:$new ./" > "$root/etc/apt/sources.list"
	cat > "$root.apt" <<-END
		Dir "$root";
		Dir::State::status "$root/var/lib/dpkg/status";
		DPkg::Options { "--root=$root"; "--path-include=/usr/share/doc/*"; };
		APT::Architecture "amd64";
		APT::Architectures { "amd64"; };
		APT::Sandbox::User "root";
		Acquire::Languages "none";
	END
}
# A container's own dpkg is often told to leave /usr/share/doc out.
in_root() { dpkg --root="$root" --path-include='/usr/share/doc/*' "$@"; }
query() { dpkg-query --root="$root" "$@"; }
put() { in_root -i "$@" > "$root.log" 2>&1 || { cat "$root.log"; exit 1; }; }
# state NAME: such as "ii 1.9.0-2", and nothing for a package that is not there
state() { query -W -f '${db:Status-Abbrev}${Version}' "$1" 2>/dev/null | grep -v '^un ' || true; }
everything() { query -W -f '${db:Status-Abbrev}${Package}\n' | sed -n 's/^ii //p' | sort; }
# update: what Valcon's updater runs, see "updates" in admin
update() {
	APT_CONFIG=$root.apt apt-get -q update > "$root.update" 2>&1 &&
	APT_CONFIG=$root.apt apt-get -q -y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold \
		--with-new-pkgs upgrade > "$root.upgrade" 2>&1 || { cat "$root.update" "$root.upgrade"; return 1; }
}
counts() { grep -E '^[0-9]+ upgraded, ' "$root.upgrade"; }
# clean_up: the updater's own function, with dpkg told to work in the folder
clean_up() {
	python3 -I - "$admin" "$root" <<-'END'
		import os, runpy, pathlib, sys
		from unittest import mock
		with mock.patch.dict(os.environ):     # the helper empties its environment
		    admin = runpy.run_path(sys.argv[1])
		run = admin["run"]
		inside = lambda *command, **more: run(command[0], f"--root={sys.argv[2]}", *command[1:], **more)
		admin["old_names"].__globals__.update(run=inside, OLD_NAMES=pathlib.Path(sys.argv[2], "usr/share/valcon-tools/packaging.list"))
		admin["old_names"]()
	END
}

# moved_over WHAT...: after an update, every tool is there under its own name, with its files
moved_over() {
	local command pkg revision old moved debian file bad=0
	while IFS='|' read -r command pkg revision old moved debian; do
		file=/usr/bin/$command
		case $command in nuclei-templates|seclists) file=/usr/share/$command/data ;; esac
		same "$(state "$pkg")" "ii $(upstream "$command")-$revision" || bad=1
		same "$(query -S "$file" 2>&1 | grep -v "^diversion by $pkg ")" "$pkg: $file" || bad=1
		[ ! -L "$root$file" ] || file=$(readlink "$root$file")
		grep -q "$command new" "$root$file" || { echo "      $file is not the new one"; bad=1; }
		same "$(cat "$root/usr/share/doc/$pkg/licences/LICENSE" 2>&1)" "Licence of $command" || bad=1
		[ ! -e "$root/usr/share/doc/$old" ] || { echo "      /usr/share/doc/$old is still there"; bad=1; }
		case " $* " in
			*" without $command "*) same "$(state "$old")" "" || bad=1 ;;
			*)
				same "$(state "$old") $(query -W -f '${Section}' "$old")" "ii $moved oldlibs" || bad=1
				same "$(query -L "$old" | tr '\n' ' ')" "/. " || bad=1 ;;
		esac
	done < <(listed)
	same "$(state valcon-tools)" "ii $version" || bad=1
	same "$(grep -c '^Name=Nuclei$' "$root/usr/share/applications/valcon-nuclei.desktop")" 1 || bad=1
	same "$(in_root --audit 2>&1)" "" || bad=1
	return $bad
}

# moves TITLE [without COMMAND]... [stays COMMAND]...: update the system in $root, look at it, and clean up after it.
# "without": the system never had the tool under its old name. "stays": something else still needs that old name.
moves() {
	local title=$1 had removed
	shift
	had=$(everything)
	check "$title: the update installs" update
	check "$title: nothing is held back or removed" eval 'grep -q " 0 to remove and 0 not upgraded\.$" <<<"$(counts)" && ! grep -qi "kept back\|REMOVED" "$root.upgrade"'
	check "$title: no package went away" same "$(comm -23 <(echo "$had") <(everything))" ""
	check "$title: every tool has its own name and its files" moved_over "$@"
	had=$(everything)
	check "$title: the updater takes the empty packages away" clean_up
	removed=$(comm -23 <(echo "$had") <(everything) | tr '\n' ' ')
	check "$title: exactly the old names went, and nothing of them is left" \
		same "$removed$(query -W -f '${db:Status-Abbrev}${Package} ' 'valcon-*' | tr ' ' '\n' | grep -c '^rc' || true)" \
		"$(for name in $olds; do case " $* " in *" without ${name#valcon-} "* | *" stays ${name#valcon-} "*) ;; *) printf '%s ' "$name" ;; esac; done)0"
	check "$title: the tools still work afterwards" eval '[ "$(chroot "$root" /usr/bin/katana)" = "katana new" ] && [ -z "$(in_root --audit 2>&1)" ]'
	check "$title: the next update has nothing to do" eval 'update && same "$(counts)" "0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded."'
}

system image
put "$before"/gitleaks_*.deb "$before"/sqlmap_*.deb $(for name in $others; do echo "$before/${name}_1.0_amd64.deb"; done) "$before"/valcon-opencl-icd_*.deb
put $(ls "$before"/valcon-*.deb | grep -v 'opencl\|gitleaks\|sqlmap\|_2.2.4-1_\|_9.11.2-1_\|_3.2.2-1_\|_2.13.2_\|_6.5.15-1_\|_2026.2-1_') "$before"/image/valcon-tools_*.deb
check "An image of 24 December: it has Debian's gitleaks and sqlmap, and the tools as valcon-NAME" \
	same "$(state gitleaks) $(state sqlmap) $(state valcon-katana) $(state valcon-dalfox) $(state valcon-gitleaks)$(everything | wc -l)" \
	"ii 8.16.0-1+b12 ii 1.9.6-1 ii 1.9.0-1 ii 2.13.1 $(($(wc -w <<<"$others") + 22))"
: > "$root/scripts.log"
moves "An image of 24 December" without gitleaks without sqlmap
check "An image of 24 December: Debian's sqlmap gave way to ours as a newer version of it" \
	same "$(tr '\n' ';' < "$root/scripts.log")" "py3clean -p sqlmap /usr/share/sqlmap;py3compile -p sqlmap /usr/share/sqlmap;"

system third
put "$before"/gitleaks_*.deb "$before"/sqlmap_*.deb $(for name in $others; do echo "$before/${name}_1.0_amd64.deb"; done) "$before"/valcon-opencl-icd_*.deb
put $(ls "$before"/valcon-*.deb | grep -v 'opencl\|_2.2.4_\|_9.11.2_\|_3.2.2_\|_2.13.1_\|_6.5.15_\|_2026.2_') "$before"/third/valcon-tools_*.deb
check "The same after the third update: valcon-gitleaks and valcon-sqlmap took the commands from Debian's packages" \
	same "$(state gitleaks) $(state valcon-gitleaks) $(state valcon-sqlmap) $(state valcon-katana) $(state valcon-seclists) $(query -S /usr/bin/gitleaks) $(readlink "$root/usr/bin/sqlmap")" \
	"ii 8.16.0-1+b12 ii 8.30.1 ii 1.10.12 ii 1.9.0-1 ii 2026.2-1 valcon-gitleaks: /usr/bin/gitleaks /usr/share/valcon-sqlmap/sqlmap.py"
: > "$root/scripts.log"
# Something of the owner's that needs one old name: that one has to stay.
mkdir -p "$work/own/DEBIAN"
printf 'Package: owners-own\nVersion: 1\nArchitecture: all\nMaintainer: x\nDepends: valcon-dnsx\nDescription: x\n' > "$work/own/DEBIAN/control"
dpkg-deb --build "$work/own" "$top" >/dev/null
put "$top"/owners-own_1_all.deb
moves "After the third update" stays dnsx
check "After the third update: an old name that something else needs stays" same "$(state valcon-dnsx) $(state dnsx)" "ii 1.3.1-2 ii 1.3.1-2"
check "After the third update: sqlmap's Python files are cleaned under the old name and compiled under the new one" \
	same "$(sort "$root/scripts.log" | tr '\n' ';')" "py3clean -p sqlmap /usr/share/sqlmap;py3clean -p valcon-sqlmap /usr/share/valcon-sqlmap;py3compile -p sqlmap /usr/share/sqlmap;"
check "After the third update: the old folder of sqlmap is gone" eval '[ ! -e "$root/usr/share/valcon-sqlmap" ] && [ "$(readlink "$root/usr/bin/sqlmap")" = /usr/share/sqlmap/sqlmap.py ]'

system debian
put "$before"/gitleaks_*.deb "$before"/sqlmap_*.deb
check "A system with only Debian's gitleaks and sqlmap: the update installs" update
check "A system with only Debian's gitleaks and sqlmap: both become ours, and nothing else comes" \
	same "$(state gitleaks) $(state sqlmap) $(everything | tr '\n' ' ')$(counts)" \
	"ii 8.30.1-2 ii 1.10.12-2 gitleaks sqlmap 2 upgraded, 0 newly installed, 0 to remove and 0 not upgraded."
check "A system with only Debian's gitleaks and sqlmap: the command is ours" eval 'grep -q "gitleaks new" "$root/usr/bin/gitleaks" && [ -z "$(in_root --audit 2>&1)" ]'
had=$(everything)
check "A system without the tools: the updater's cleaning changes nothing" eval 'clean_up && same "$had" "$(everything)"'

system httpx
# Debian's python3-httpx has a command httpx too, and nala and other programs need that package.
debian_package python3-httpx 0.28.1-1 httpx
theirs=$before/python3-httpx_0.28.1-1_amd64.deb
command_of() { chroot "$root" "/usr/bin/$1" 2>&1; }
put "$new"/httpx_*.deb
check "Debian's python3-httpx can be installed beside our httpx" eval 'in_root -i "$theirs" > "$root.log" 2>&1 || { cat "$root.log"; false; }'
check "The command httpx stays ours, and Debian's has another name" \
	same "$(command_of httpx), $(command_of httpx.python3-httpx)" "httpx new, httpx Debian"
in_root -r httpx > "$root.log" 2>&1
check "Without ours, the command httpx is Debian's" same "$(command_of httpx) $(ls "$root/usr/bin" | grep -c httpx)" "httpx Debian 1"
put "$new"/httpx_*.deb
check "The other way round, ours takes the command again" \
	same "$(command_of httpx), $(command_of httpx.python3-httpx)" "httpx new, httpx Debian"

[ $failed = 0 ] && echo "All passed" || { echo "Some checks failed"; exit 1; }
