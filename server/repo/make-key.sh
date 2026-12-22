#!/bin/sh
# Make the two keys that sign Valcon updates. Run this once, on CAZO's own computer,
# never on a server or in a cloud session.
#
#   make-key.sh OUTPUT_DIR
#
# OUTPUT_DIR should be on an encrypted USB stick. It gets:
#   PRIVATE-master.asc     the master key. Keep it offline, with a second copy elsewhere.
#   PRIVATE-signing.asc    signs releases for two years. Goes in the release secret store.
#   revoke.asc             cancels the master key if it is ever stolen. Keep it with the master.
#   valcon-archive-keyring.pgp   the public key. This one goes in the repository and the image.
#
# GnuPG asks for a passphrase. Store it in the company's password manager, not with the files.
set -eu
[ $# = 1 ] || { sed -n '2,15s/^# \?//p' "$0"; exit 2; }
umask 077
mkdir -p "$1"
out=$(cd "$1" && pwd)
[ ! -e "$out/PRIVATE-master.asc" ] || { echo "$out already holds a key" >&2; exit 1; }
GNUPGHOME=$(mktemp -d)
export GNUPGHOME
# GnuPG needs to know the terminal to ask for the passphrase in it.
if GPG_TTY=$(tty); then export GPG_TTY; fi
trap 'gpgconf --kill all; rm -rf "$GNUPGHOME"' EXIT

# PASSPHRASE_FILE is only for the automated test.
run() { gpg --quiet ${PASSPHRASE_FILE:+--batch --pinentry-mode loopback --passphrase-file "$PASSPHRASE_FILE"} "$@"; }
name="Valcon Archive Signing Key (CAZO NET)"
run --quick-generate-key "$name" ed25519 cert never
fingerprint=$(gpg --batch --with-colons --list-keys | awk -F: '$1 == "fpr" {print $10; exit}')
run --quick-add-key "$fingerprint" ed25519 sign 2y
run --armor --export-secret-keys "$fingerprint" > "$out/PRIVATE-master.asc"
run --armor --export-secret-subkeys "$fingerprint" > "$out/PRIVATE-signing.asc"
sed 's/^:-----BEGIN/-----BEGIN/' "$GNUPGHOME/openpgp-revocs.d/$fingerprint.rev" > "$out/revoke.asc"
gpg --batch --export "$fingerprint" > "$out/valcon-archive-keyring.pgp"

# Check the files as a release would use them: sign with the signing file alone, and verify
# with the public key alone.
gpgconf --kill all
rm -rf "$GNUPGHOME"
mkdir -m 700 "$GNUPGHOME"
echo "Checking the new key. GnuPG asks for the passphrase again."
run --import "$out/PRIVATE-signing.asc"
echo test > "$GNUPGHOME/test"
run --detach-sign --output "$GNUPGHOME/test.sig" "$GNUPGHOME/test"
gpgv --quiet --keyring "$out/valcon-archive-keyring.pgp" "$GNUPGHOME/test.sig" "$GNUPGHOME/test" 2>/dev/null ||
	{ echo "The new key does not work. Delete $out and start again." >&2; exit 1; }
echo "The key works."
echo "Fingerprint: $fingerprint"
echo "Files are in $out. The two PRIVATE files must never go into git, chat or a web server."
