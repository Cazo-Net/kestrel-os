#!/bin/sh
# Build Valcon's own small packages.
#
#   build-packages.sh KEYRING OUTPUT_DIR
#
# valcon-archive-keyring   the update server's address and public key (KEYRING). The source
#                          ships switched off and turns itself on by itself only once the
#                          server serves updates that the key verifies (tests/test_updates_auto.sh).
# valcon-cli               the "valcon" command from ../cli
# valcon-system            what changed since the image that people installed, for an update between releases. An image
#                          brings Valcon's files without a package, so this is how a change reaches a Valcon that is
#                          already installed. It is taken from the image of the update, see image-update.py.
#
# VERSION_SUFFIX is added to the version, for example +1 for the first update after a release. Only then
# valcon-system is built, and IMAGE has to be the mounted filesystem.squashfs of an image from the same commit.
# OUTPUT_DIR then needs the other packages of Valcon that this image has in a newer version; it stops if one is missing.
# REPO_URL replaces the update server's address, for tests.
set -eu
[ $# = 2 ] || { sed -n '2,17s/^# \?//p' "$0"; exit 2; }
top=$(cd "$(dirname "$0")/.." && pwd)
keyring=$1
mkdir -p "$2"
out=$(cd "$2" && pwd)
# Debian sorts 0.1.0~alpha before 0.1.0, as it should.
update=${VERSION_SUFFIX:-} arch=all
version=$(tr - '~' < "$top/VERSION")${VERSION_SUFFIX:-}
# Systems from before 0.2.0 look at /apt itself. What is built for 0.2.0 and later would not fit them.
url=${REPO_URL:-https://valcon.cazonet.org/apt/2}
[ -z "$update" ] || [ -d "${IMAGE:-}/usr/share/valcon" ] || { echo "IMAGE has to be the mounted image of this update" >&2; exit 1; }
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
Architecture: $arch
Maintainer: CAZO NET <https://github.com/Cazo-Net/valcon-os>
Section: admin
Priority: optional
Homepage: https://valcon.cazonet.org
${2:+Depends: $2
}${4:+Recommends: $4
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
# The source ships switched OFF. While CAZO's update server is closed, an "apt update" with it
# on would fail with "no Release file" and take the Updates page and every later apt run down
# with it. The hook below turns it on by itself, but only once the server really serves updates
# that the keyring verifies: see updates-auto-enable.
cat > "$d/etc/apt/sources.list.d/valcon.sources" <<END
# Updates for Valcon's own packages. Debian's packages come from Debian.
# Enabled by itself once the update server is open; see /usr/lib/valcon/updates-auto-enable.
Types: deb
URIs: $url
Suites: trixie
Components: main
Architectures: amd64
Signed-By: /usr/share/keyrings/valcon-archive-keyring.pgp
Enabled: no
END
# Runs at the start of every "apt update". While the source is off, it makes one short request
# for the signed release list and turns the source on only if the keyring verifies it. A closed
# server, a hotel sign-in page or no network changes nothing and prints nothing. Once the source
# is on, or a person has turned it off by hand, it does nothing and makes no request.
install -Dm755 /dev/stdin "$d/usr/lib/valcon/updates-auto-enable" <<'END'
#!/bin/sh
# Turn Valcon's update source on by itself, once the server verifiably serves updates.
# The three paths can be overridden for a test; on a real system the defaults are used.
src=${VALCON_SRC:-/etc/apt/sources.list.d/valcon.sources}
keyring=${VALCON_KEYRING:-/usr/share/keyrings/valcon-archive-keyring.pgp}
stamp=${VALCON_STAMP:-/var/lib/valcon/updates-auto-enabled}
[ -f "$src" ] || exit 0
# Already on: nothing to do, and no request.
grep -qiE '^Enabled:[[:space:]]*yes' "$src" && exit 0
# It was on once and is off now, so a person turned it off by hand. Leave it off.
[ -e "$stamp" ] && exit 0
uri=$(sed -n 's/^URIs:[[:space:]]*//p' "$src" | head -1)
[ -n "$uri" ] || exit 0
command -v gpgv >/dev/null 2>&1 || exit 0
command -v curl >/dev/null 2>&1 || exit 0
tmp=$(mktemp) || exit 0
# One short request, no retry. Only a release list that the keyring verifies turns the source on.
if curl -fsSL --max-time 5 -o "$tmp" "$uri/dists/trixie/InRelease" 2>/dev/null &&
   gpgv --keyring "$keyring" "$tmp" >/dev/null 2>&1; then
	sed -i 's/^\(Enabled:[[:space:]]*\)no/\1yes/I' "$src"
	mkdir -p "$(dirname "$stamp")" && : > "$stamp"
fi
rm -f "$tmp"
exit 0
END
mkdir -p "$d/etc/apt/apt.conf.d"
cat > "$d/etc/apt/apt.conf.d/50valcon-updates" <<END
// Let Valcon's own update source turn itself on once the server is open. See updates-auto-enable.
APT::Update::Pre-Invoke { "/usr/lib/valcon/updates-auto-enable 2>/dev/null || true"; };
END
# As configuration files they stay as they are on this computer when the package is updated. Otherwise
# an update would switch the source off again.
mkdir -p "$d/DEBIAN"
printf '%s\n' /etc/apt/sources.list.d/valcon.sources /etc/apt/apt.conf.d/50valcon-updates > "$d/DEBIAN/conffiles"
# Every Valcon has the keyring, so this is what brings the package below to the ones that don't have it.
package valcon-archive-keyring "gpgv, curl${update:+, valcon-system (= $version)}" "Valcon update server and its public key"

sh "$top/cli/install.sh" "$work/valcon-cli"
package valcon-cli "python3, ca-certificates" "The valcon command: control the whole system from the terminal"

[ -n "$update" ] || exit 0
python3 "$top/packaging/image-update.py" tree "$IMAGE" "$work/valcon-system" "$out"
install -Dm755 "$top/packaging/place-files" "$work/valcon-system/usr/lib/valcon-system/place-files"
install -Dm755 "$top/packaging/valcon-system.postinst" "$work/valcon-system/DEBIAN/postinst"
needs=$(cat "$work/valcon-system.needs")
# At least these versions of KDE's packages, so that a later update from Debian can replace them. Not a must: after going
# back, valcon-undo refuses these versions, and the next update has to install without them.
built=$(sed 's/\(.*\) \(.*\)/\1 (>= \2)/' "$work/valcon-system.built" | paste -sd, | sed 's/,/, /g')
arch=amd64
package valcon-system "python3$(printf '%s' "$needs" | sed 's/^/, /' | tr -d '\n')" "Updates of Valcon's own apps and settings" "$built"
