#!/bin/sh
# Build Valcon's own small packages.
#
#   build-packages.sh KEYRING OUTPUT_DIR
#
# valcon-archive-keyring   the update server's address and public key (KEYRING)
# valcon-cli               the "valcon" command from ../cli
#
# VERSION_SUFFIX is added to the version, for example +1 for a fix between releases.
# REPO_URL replaces the update server's address, for tests.
set -eu
[ $# = 2 ] || { sed -n '2,10s/^# \?//p' "$0"; exit 2; }
top=$(cd "$(dirname "$0")/.." && pwd)
keyring=$1
mkdir -p "$2"
out=$(cd "$2" && pwd)
# Debian sorts 0.1.0~alpha before 0.1.0, as it should.
version=$(tr - '~' < "$top/VERSION")${VERSION_SUFFIX:-}
url=${REPO_URL:-https://valcon.cazonet.org/apt}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git -C "$top" log -1 --format=%ct)}"

# package NAME DEPENDS DESCRIPTION: pack the files in $work/NAME
package() {
	mkdir -p "$work/$1/DEBIAN"
	install -Dm644 "$top/desktop/common/includes/usr/share/doc/valcon/copyright" \
		"$work/$1/usr/share/doc/$1/copyright"
	cat > "$work/$1/DEBIAN/control" <<END
Package: $1
Version: $version
Architecture: all
Maintainer: CAZO NET <https://github.com/Cazo-Net/valcon-os>
Section: admin
Priority: optional
Homepage: https://valcon.cazonet.org
${2:+Depends: $2
}Description: $3
END
	chmod -R u+rwX,go+rX,go-w "$work/$1"
	find "$work/$1" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
	dpkg-deb --root-owner-group -Zxz --build "$work/$1" "$out" >/dev/null
	echo "built $1 $version"
}

d=$work/valcon-archive-keyring
install -Dm644 "$keyring" "$d/usr/share/keyrings/valcon-archive-keyring.pgp"
mkdir -p "$d/etc/apt/sources.list.d"
cat > "$d/etc/apt/sources.list.d/valcon.sources" <<END
# Updates for Valcon's own packages. Debian's packages come from Debian.
Types: deb
URIs: $url
Suites: trixie
Components: main
Architectures: amd64
Signed-By: /usr/share/keyrings/valcon-archive-keyring.pgp
END
package valcon-archive-keyring "" "Valcon update server and its public key"

install -Dm755 "$top/cli/valcon" "$work/valcon-cli/usr/bin/valcon"
package valcon-cli "python3, ca-certificates" "Valcon command line: scan a domain through a CAZO server"
