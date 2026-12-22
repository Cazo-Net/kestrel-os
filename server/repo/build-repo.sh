#!/bin/sh
# Build the signed update repository from a folder of .deb files.
#
#   build-repo.sh DEB_DIR OUTPUT_DIR
#
# Run it again with new packages and the same OUTPUT_DIR to add a release. Needs apt-utils
# and gpg, with the signing key in the GnuPG keyring. SIGN_KEY names the key when there is
# more than one. PASSPHRASE_FILE gives its passphrase when nobody is there to type it.
set -eu
[ $# = 2 ] || { sed -n '2,8s/^# \?//p' "$0"; exit 2; }
debs=$(cd "$1" && pwd)
mkdir -p "$2"
cd "$2"
suite=trixie
dist=dists/$suite

for deb in "$debs"/*.deb; do
	name=$(dpkg-deb -f "$deb" Package)
	file=pool/main/$(echo "$name" | cut -c1)/$name/$(basename "$deb")
	mkdir -p "$(dirname "$file")"
	# A published file never changes: a fix needs a new version number.
	if [ -e "$file" ]; then
		cmp -s "$deb" "$file" || { echo "$file is already published with other contents" >&2; exit 1; }
	else
		cp "$deb" "$file"
	fi
done

index=$dist/main/binary-amd64
mkdir -p "$index/by-hash/SHA256"
apt-ftparchive --arch amd64 packages pool > "$index/Packages"
gzip -9nkf "$index/Packages"
xz -kf "$index/Packages"
for f in "$index"/Packages*; do
	cp "$f" "$index/by-hash/SHA256/$(sha256sum "$f" | cut -d' ' -f1)"
done

rm -f "$dist/Release" "$dist/Release.gpg" "$dist/InRelease"
release=$(mktemp)
trap 'rm -f "$release"' EXIT
apt-ftparchive \
	-o APT::FTPArchive::Release::Origin=Valcon \
	-o APT::FTPArchive::Release::Label=Valcon \
	-o APT::FTPArchive::Release::Suite=$suite \
	-o APT::FTPArchive::Release::Codename=$suite \
	-o APT::FTPArchive::Release::Architectures=amd64 \
	-o APT::FTPArchive::Release::Components=main \
	-o APT::FTPArchive::Release::Acquire-By-Hash=yes \
	release "$dist" > "$release"
cp "$release" "$dist/Release"
chmod 644 "$dist/Release"

sign() {
	gpg --batch --yes --armor --digest-algo SHA512 ${SIGN_KEY:+--local-user "$SIGN_KEY"} \
		${PASSPHRASE_FILE:+--pinentry-mode loopback --passphrase-file "$PASSPHRASE_FILE"} "$@"
}
sign --detach-sign --output "$dist/Release.gpg" "$dist/Release"
sign --clearsign --output "$dist/InRelease" "$dist/Release"
echo "Signed $(grep -c '^Package:' "$index/Packages") packages in $PWD"
