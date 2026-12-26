#!/bin/bash
# How the tools become Debian packages. build-packages.sh reads this file and does not run it. It compiles and
# downloads nothing, so tests/test_packages.sh tries it with made-up tools and real dpkg and apt.
#
# It needs $here (this folder), $out (where the packages go), $work (a folder to build in),
# $SOURCE_DATE_EPOCH, and the functions die and say.

# display COMMAND: print the tool's name as its makers write it, from names.list
display() {
	awk -F'|' -v n="$1" '!/^#/ && $1 == n {print $2; found = 1} END {exit !found}' "$here/names.list" ||
		die "$1 has no name in names.list"
}

# packaging COMMAND: read its line of packaging.list into $pkg $revision $old $moved $debian
packaging() {
	local line
	line=$(awk -F'|' -v n="$1" '!/^#/ && $1 == n' "$here/packaging.list")
	[ -n "$line" ] || die "$1 is not in packaging.list"
	IFS='|' read -r _ pkg revision old moved debian <<<"$line"
}

# check_debian: stop when this Debian has a package with the name of one of ours, in a version that
# packaging.list does not know. Run it after "apt-get update".
check_debian() {
	local pkg debian theirs
	while IFS='|' read -r _ pkg _ _ _ debian; do
		for theirs in $(apt-cache show "$pkg" 2>/dev/null | sed -n 's/^Version: //p'); do
			[ "$debian" != - ] && dpkg --compare-versions "$theirs" le "$debian" ||
				die "Debian has its own $pkg $theirs. Write that version into packaging.list"
		done
	done < <(grep '^[^#]' "$here/packaging.list")
}

# write_package NAME VERSION DEPENDS ROOT [FIELD...]: make the package NAME from the files in ROOT.
# Each FIELD is one more line of its description for dpkg, such as "Breaks: other (<< 2)".
write_package() {
	local name=$1 version=$2 depends=$3 root=$4
	shift 4
	mkdir -p "$root/DEBIAN"
	{
		echo "Package: $name"
		echo "Version: $version"
		echo "Architecture: amd64"
		echo "Maintainer: CAZO NET <https://github.com/Cazo-Net/valcon-os>"
		# As dpkg counts it. "du" gives what this disk needs, which is not the same in every build.
		echo "Installed-Size: $(find "$root" -path "$root/DEBIAN" -prune -o -type f -printf '%s\n' -o -printf '1024\n' |
			awk '{size += int(($1 + 1023) / 1024)} END {print size}')"
		[ -z "$depends" ] || echo "Depends: $depends"
		[ $# = 0 ] || printf '%s\n' "$@"
		echo "Section: net"
		echo "Priority: optional"
		echo "Homepage: ${homepage:-https://github.com/Cazo-Net/valcon-os}"
		echo "Description: $purpose"
		echo " Packaged for Valcon OS. Licence: $licence."
	} > "$root/DEBIAN/control"
	chmod -R u+rwX,go+rX,go-w "$root"
	find "$root" -newermt "@$SOURCE_DATE_EPOCH" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
	rm -f "$out/${name}_"*.deb
	dpkg-deb --root-owner-group -Zxz --build "$root" "$out" >/dev/null
	say "built $name $version"
}

# old_name: make the empty package with the old name of the tool that packaging() read.
# An update only installs and never removes, so this is what brings the new name to an installed system.
# Valcon Settings removes it after the update that follows (admin, old_names).
old_name() {
	local root=$work/root-old-name
	mkdir -p "$root/DEBIAN"
	cat > "$root/DEBIAN/control" <<-END
		Package: $old
		Version: $moved
		Architecture: all
		Maintainer: CAZO NET <https://github.com/Cazo-Net/valcon-os>
		Installed-Size: 0
		Depends: $pkg (>= $moved)
		Section: oldlibs
		Priority: optional
		Description: Old name of the package $pkg
		 This package is empty. It brings $pkg to a Valcon that has the tool under this
		 old name, and can be removed.
	END
	chmod -R u+rwX,go+rX,go-w "$root"
	find "$root" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
	rm -f "$out/${old}_"*.deb
	dpkg-deb --root-owner-group -Zxz --build "$root" "$out" >/dev/null
	rm -rf "$root"
	say "built $old $moved, the old name of $pkg"
}

# give_way ROOT PACKAGE FILE THEIRS: let Debian's package THEIRS, which has the same FILE, be installed beside ours.
# Without this, dpkg stops halfway through such an installation. Their file gets the name FILE.THEIRS.
give_way() {
	local divert="dpkg-divert --quiet --package $2 --rename --divert $3.$4"
	mkdir -p "$1/DEBIAN"
	printf '#!/bin/sh\nset -e\n%s --add %s\n' "$divert" "$3" > "$1/DEBIAN/preinst"
	printf '#!/bin/sh\nset -e\ncase $1 in remove|abort-install|disappear) %s --remove %s ;; esac\n' "$divert" "$3" > "$1/DEBIAN/postrm"
	chmod 755 "$1/DEBIAN/preinst" "$1/DEBIAN/postrm"
}

# package COMMAND VERSION DEPENDS ROOT: make the tool's package from the files in ROOT. VERSION is the
# tool's own; packaging.list has the package's name and the number after the version.
package() {
	local version
	packaging "$1"
	version=$2-$revision
	# Lower than that, and a system with the old name would keep its old package.
	dpkg --compare-versions "$version" ge "$moved" ||
		die "$pkg $version is lower than $moved, which installed systems have. Count up its revision in packaging.list"
	[ "$debian" = - ] || dpkg --compare-versions "$version" gt "$debian" ||
		die "$pkg $version is not higher than Debian's own $pkg $debian, which would take its place"
	# The new name takes the files over from the old one, and the two are never set up side by side.
	write_package "$pkg" "$version" "$3" "$4" "Replaces: $old (<< $moved)" "Breaks: $old (<< $moved)"
	old_name
}

# valcon-tools: depends on everything, and adds the "tools" list and the menu entries.
build_meta() {
	local root=$work/root-tools stage name source run icon file title
	# Debian's dirsearch needs the first one but does not say so. The rest are for test.py.
	local depends=", python3-pkg-resources, python3, openssl, dnsmasq-base, bubblewrap"
	mkdir -p "$root/usr/bin" "$root/usr/share/valcon-tools" "$root/usr/share/applications" \
		"$root/usr/share/desktop-directories" "$root/etc/xdg/menus/applications-merged"
	cp "$here/tools.list" "$here/examples.list" "$here/test.py" "$root/usr/share/valcon-tools/"
	# For the list of updates, which shows the tools' own names, and for the empty packages with the old names.
	cp "$here/names.list" "$here/packaging.list" "$root/usr/share/valcon-tools/"
	cp -r "$here/netexec" "$root/usr/share/valcon-tools/"
	install -m 755 "$here/valcon-tools.sh" "$root/usr/bin/valcon-tools"
	cp "$here/valcon-tools.menu" "$root/etc/xdg/menus/applications-merged/"
	while IFS='|' read -r stage name source _ _ _ origin purpose; do
		[[ $stage =~ ^[A-Z] ]] && [ "$name" != sharphound ] || continue    # inside bloodhound
		title=$(display "$name") || exit 1
		case $source in
			debian) depends="$depends, $origin" ;;
			# Not Debian's older package of the same name, where it has one.
			*) packaging "$name"; depends="$depends, $pkg (>= $moved)" ;;
		esac
		[ "$stage" != Data ] || continue
		case $name in
			zaproxy) run=zaproxy ;;
			bloodhound) run="konsole -e bloodhound" ;;
			msfconsole) run="konsole -e msfconsole" ;;
			wireshark) continue ;;   # Debian ships its own GUI launcher, org.wireshark.Wireshark.desktop
			*) run="konsole -e valcon-tool-window $name" ;;
		esac
		# The tool's own icon, from the icon theme. A tool without one that may be passed on shows the terminal's.
		icon=utilities-terminal
		for file in "$here/../desktops/kde/icons/brands/$name".*; do
			[ ! -e "$file" ] || icon=valcon-tool-$name
		done
		# The menu shows the tool's own name, and finds it by its command too. The file's name is only an id.
		printf '[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=%s\nIcon=%s\nCategories=X-Valcon-%s;\nKeywords=%s;\n' \
			"$title" "$purpose" "$run" "$icon" "$stage" "$name" > "$root/usr/share/applications/valcon-$name.desktop"
	done < "$here/tools.list"
	# Helper and one-click-install scripts.
	for s in valcon-tool-window valcon-hashcat valcon-hashcat-backend valcon-get-caido valcon-get-netexec; do
		install -m 755 "$here/scripts/$s" "$root/usr/bin/$s"
	done
	# Maltego's licence does not allow others to distribute it.
	printf '[Desktop Entry]\nType=Application\nName=Get Maltego\nComment=%s\nExec=xdg-open %s\nIcon=internet-web-browser\nCategories=X-Valcon-Discover;\n' \
		"Download Maltego from its maker and install it under your own account" \
		https://www.maltego.com/downloads/ > "$root/usr/share/applications/valcon-get-maltego.desktop"
	# Caido is not free software: Valcon cannot ship it, but its licence allows this download.
	printf '[Desktop Entry]\nType=Application\nName=Get Caido\nComment=%s\nExec=konsole --hold -e valcon-get-caido\nIcon=utilities-terminal\nCategories=X-Valcon-Validate;\n' \
		"Install Caido, a web security proxy, from its maker" \
		> "$root/usr/share/applications/valcon-get-caido.desktop"
	# NetExec is free and open, but bundles Windows helpers Valcon may not redistribute.
	printf '[Desktop Entry]\nType=Application\nName=Get NetExec\nComment=%s\nExec=konsole --hold -e valcon-get-netexec\nIcon=valcon-tool-netexec\nCategories=X-Valcon-Crack;\n' \
		"Install NetExec (network execution, nxc) from its own source" \
		> "$root/usr/share/applications/valcon-get-netexec.desktop"
	# A placeholder that provides opencl-icd, so Hashcat installs without pulling pocl, its
	# large (about 600 MB) processor backend. valcon-hashcat-backend installs pocl on demand;
	# a graphics card driver brings its own backend.
	local oroot=$work/root-opencl
	mkdir -p "$oroot/DEBIAN" "$oroot/usr/share/doc/valcon-opencl-icd"
	cat > "$oroot/usr/share/doc/valcon-opencl-icd/README" <<-'END'
		This package installs nothing but the OpenCL loader. It exists so Hashcat can be
		installed without pocl, its large processor backend. Install that backend with
		valcon-hashcat-backend, or use a graphics card driver, which brings its own.
	END
	cat > "$oroot/DEBIAN/control" <<-END
		Package: valcon-opencl-icd
		Version: 1.0
		Architecture: amd64
		Maintainer: CAZO NET <https://github.com/Cazo-Net/valcon-os>
		Provides: opencl-icd
		Depends: ocl-icd-libopencl1
		Section: libs
		Priority: optional
		Description: Lets Hashcat install without its large processor backend
		 Hashcat needs an OpenCL backend. This satisfies that dependency without installing
		 pocl (about 600 MB). Install the backend with valcon-hashcat-backend, or use a
		 graphics card driver, which brings its own.
	END
	rm -f "$out/valcon-opencl-icd_"*.deb
	dpkg-deb --root-owner-group -Zxz --build "$oroot" "$out" >/dev/null
	say "built valcon-opencl-icd 1.0"
	# tshark for Wireshark on the command line; the opencl placeholder for Hashcat; the
	# rest is for the one-click installers above.
	depends="$depends, tshark, valcon-opencl-icd, python3-venv, python3-netifaces, git, curl, openssl"
	for stage in Discover Scan Validate Capture Crack; do
		printf '[Desktop Entry]\nType=Directory\nName=%s\nIcon=folder\n' "$stage" \
			> "$root/usr/share/desktop-directories/valcon-$stage.directory"
	done
	purpose="Attack surface tools for Valcon OS" licence="see each package" homepage=
	write_package valcon-tools "$(cat "$here/../../VERSION" | tr - '~')${VERSION_SUFFIX:-}" "${depends#, }" "$root"
	rm -rf "$root"
}
