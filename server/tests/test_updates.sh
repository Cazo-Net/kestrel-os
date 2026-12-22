#!/bin/bash
# Test updates from end to end: make a throwaway key, publish to a local bucket through
# app.py, then install, upgrade and attack a clean Debian 13 system.
#
#   sudo test_updates.sh DEBIAN_ROOT
#
# DEBIAN_ROOT is a minimal Debian 13 made with debootstrap, with python3 and
# ca-certificates installed. It is copied, never changed. "minio" must be in PATH.
set -euo pipefail
[ $# = 1 ] || { sed -n '2,8s/^# \?//p' "$0"; exit 2; }
top=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
root=$work/root
export GNUPGHOME=$work/gnupg PASSPHRASE_FILE=$work/passphrase
export BUCKET=valcon ENDPOINT=http://127.0.0.1:9100 REGION=us-east-1 PATH_STYLE=yes
export ACCESS_KEY_ID=testkey SECRET_ACCESS_KEY=testsecret123 REPO_URL=http://127.0.0.1:8099/apt
unset HTTPS_PROXY HTTP_PROXY https_proxy http_proxy
pids=()
trap 'kill "${pids[@]}" 2>/dev/null; gpgconf --kill all; umount "$root/proc" 2>/dev/null; rm -rf "$work"' EXIT

pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; tail -20 "$work/log" 2>/dev/null; exit 1; }
inside() { chroot "$root" env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin DEBIAN_FRONTEND=noninteractive LC_ALL=C "$@" >"$work/log" 2>&1; }
version() { chroot "$root" dpkg-query -W -f '${Version}' valcon-cli; }
publish() { "$top/server/repo/build-repo.sh" "$1" "$work/repo" >/dev/null; "$top/server/repo/upload.py" "$work/repo" apt >/dev/null; }
put() { mc_put=$(cd "$top/server" && python3 -c 'import os,sys;from app import Bucket;print(Bucket(os.environ).link("PUT",sys.argv[1]))' "$1"); curl -fsS -T "$2" "$mc_put"; }

mkdir -m 700 "$GNUPGHOME"
echo test-passphrase > "$PASSPHRASE_FILE"
"$top/server/repo/make-key.sh" "$work/key" >/dev/null 2>&1
gpg --batch --quiet --pinentry-mode loopback --passphrase-file "$PASSPHRASE_FILE" --import "$work/key/PRIVATE-signing.asc"
gpg --batch --with-colons -K 2>/dev/null | awk -F: '$1 == "sec" && $15 == "#" {ok=1} END {exit !ok}' || fail "the signing file contains the master key"
pass "signing key works without the master key"

mkdir -p "$work/data/valcon"
MINIO_ROOT_USER=$ACCESS_KEY_ID MINIO_ROOT_PASSWORD=$SECRET_ACCESS_KEY minio server --quiet --address 127.0.0.1:9100 "$work/data" >"$work/minio.log" 2>&1 & pids+=($!)
RELEASED=yes PORT=8099 python3 "$top/server/app.py" & pids+=($!)
for _ in $(seq 50); do curl -fs -o /dev/null 127.0.0.1:8099/health && curl -s -o /dev/null 127.0.0.1:9100 && break; sleep .2; done

keyring=$work/key/valcon-archive-keyring.pgp
"$top/packaging/build-packages.sh" "$keyring" "$work/v1" >/dev/null
publish "$work/v1"
cp -a "$1" "$root"
mount -t proc proc "$root/proc"
rm -f "$root"/etc/apt/sources.list "$root"/etc/apt/sources.list.d/*

cp "$work"/v1/valcon-archive-keyring_*.deb "$root/tmp/k.deb"
inside dpkg -i /tmp/k.deb || fail "key package"
inside apt-get update --error-on=any || fail "apt-get update"
inside apt-get install -y --no-install-recommends valcon-cli || fail "install"
inside valcon --help || fail "valcon does not run"
pass "installed valcon-cli $(version) from the signed repository, and it runs"

old=$(version)
VERSION_SUFFIX=+1 "$top/packaging/build-packages.sh" "$keyring" "$work/v2" >/dev/null
publish "$work/v2"
inside apt-get update --error-on=any || fail "second apt-get update"
inside apt-get upgrade -y || fail "upgrade"
[ "$(version)" != "$old" ] || fail "nothing was upgraded"
pass "apt upgrade went from $old to $(version)"
inside apt-get install -y --allow-downgrades "valcon-cli=$old" || fail "downgrade"
pass "the older version can still be installed"

# A package changed on the server
deb=$(cd "$work/repo" && ls pool/main/v/valcon-cli/*+1*.deb)
cp "$work/repo/$deb" "$work/bad.deb"
printf x | dd of="$work/bad.deb" bs=1 seek=900 conv=notrunc status=none
put "apt/$deb" "$work/bad.deb"
inside apt-get clean
! inside apt-get upgrade -y || fail "a changed package was accepted"
grep -q 'Hash Sum mismatch' "$work/log" || fail "refused for another reason"
pass "a package changed on the server is refused"
put "apt/$deb" "$work/repo/$deb"

# A repository signed by someone else
gpg --batch --quiet --pinentry-mode loopback --passphrase '' --quick-generate-key attacker ed25519 sign never
env -u PASSPHRASE_FILE gpg --batch --yes --armor -u attacker --clearsign --output "$work/bad" "$work/repo/dists/trixie/Release"
put apt/dists/trixie/InRelease "$work/bad"
inside rm -rf /var/lib/apt/lists
! inside apt-get update --error-on=any || fail "another key was accepted"
grep -qi 'not signed\|NO_PUBKEY\|missing key\|verif' "$work/log" || fail "refused for another reason"
pass "a repository signed with another key is refused"
echo "All update checks passed."
