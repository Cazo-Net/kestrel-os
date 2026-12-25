#!/bin/sh
# Check that Valcon's update source turns itself on only when the server really serves
# updates that the keyring verifies, and never breaks "apt update" while it is closed.
#
#   test_updates_auto.sh
#
# Needs gpg, gpgv, curl, python3 and dpkg-deb. Uses a throwaway key and local servers on
# 127.0.0.1, makes no outside contact, and leaves nothing behind.
set -u
here=$(cd "$(dirname "$0")" && pwd)
top=$(cd "$here/../.." && pwd)
work=$(mktemp -d)
pids=""
trap 'for p in $pids; do kill "$p" 2>/dev/null; done; rm -rf "$work"' EXIT
export GNUPGHOME="$work/gnupg"
mkdir -m700 "$GNUPGHOME"
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; exit 1; }

# A throwaway signing key, and the public keyring the image would carry.
cat > "$work/keyspec" <<END
%no-protection
Key-Type: eddsa
Key-Curve: ed25519
Key-Usage: cert
Subkey-Type: eddsa
Subkey-Curve: ed25519
Subkey-Usage: sign
Name-Real: Valcon updates test
Expire-Date: 0
%commit
END
gpg --batch --gen-key "$work/keyspec" >/dev/null 2>&1 || fail "could not make a test key"
gpg --export > "$work/good-keyring.pgp"

# A matching signed repository (open), a sign-in page (HTML), and an empty tree (closed).
mkdir -p "$work/open/apt/dists/trixie/main/binary-amd64" "$work/html/apt/dists/trixie" "$work/closed/apt"
: > "$work/open/apt/dists/trixie/main/binary-amd64/Packages"
gzip -kf "$work/open/apt/dists/trixie/main/binary-amd64/Packages"
python3 - "$work/open/apt" <<'PY'
import datetime, hashlib, os, sys
base = os.path.join(sys.argv[1], "dists/trixie")
files = ["main/binary-amd64/Packages", "main/binary-amd64/Packages.gz"]
lines = ["Origin: Valcon", "Label: Valcon", "Suite: trixie", "Codename: trixie",
         "Components: main", "Architectures: amd64",
         "Date: " + datetime.datetime.now(datetime.UTC).strftime("%a, %d %b %Y %H:%M:%S UTC"), "SHA256:"]
for f in files:
    data = open(os.path.join(base, f), "rb").read()
    lines.append(" %s %d %s" % (hashlib.sha256(data).hexdigest(), len(data), f))
open(base + "/Release", "w").write("\n".join(lines) + "\n")
PY
gpg --batch --yes --clearsign -o "$work/open/apt/dists/trixie/InRelease" "$work/open/apt/dists/trixie/Release" >/dev/null 2>&1
printf '<html><body>Sign in to the WiFi</body></html>' > "$work/html/apt/dists/trixie/InRelease"

serve() { (cd "$1" && exec python3 -m http.server "$2") >/dev/null 2>&1 & pids="$pids $!"; }
serve "$work/open" 8092
serve "$work/html" 8094
serve "$work/closed" 8093
for _ in $(seq 40); do curl -fsS -o /dev/null "http://127.0.0.1:8092/apt/dists/trixie/InRelease" 2>/dev/null && break; sleep .1; done

# Build the real package and take the source template and the probe out of it.
rm -rf "$work/out"
REPO_URL=http://127.0.0.1:8092/apt sh "$top/packaging/build-packages.sh" "$work/good-keyring.pgp" "$work/out" >/dev/null
deb=$(echo "$work"/out/valcon-archive-keyring_*.deb)
dpkg-deb --fsys-tarfile "$deb" | tar -xO ./usr/lib/valcon/updates-auto-enable > "$work/probe"
dpkg-deb --fsys-tarfile "$deb" | tar -xO ./etc/apt/sources.list.d/valcon.sources > "$work/source-template"
grep -qi '^Enabled: no' "$work/source-template" || fail "the package does not ship the source switched off"
pass "the package ships the update source switched off"
dpkg-deb --ctrl-tarfile "$deb" | tar -xO ./conffiles | grep -qx /etc/apt/sources.list.d/valcon.sources ||
	fail "an update of the package would switch the source off again"
pass "an update of the package keeps the source as it is"

src="$work/valcon.sources"
stamp="$work/stamp"
state() { grep -iE '^Enabled:' "$src" | tr -d ' '; }
run_probe() { VALCON_SRC="$src" VALCON_KEYRING="$1" VALCON_STAMP="$stamp" sh "$work/probe"; }
begin() {   # case name, keyring, server uri
	cp "$work/source-template" "$src"
	rm -f "$stamp"
	sed -i "s#^URIs:.*#URIs: $3#" "$src"
	run_probe "$2"
}

begin "closed" "$work/good-keyring.pgp" "http://127.0.0.1:8093/apt"
[ "$(state)" = "Enabled:no" ] || fail "a closed server turned the source on"
pass "a closed server leaves the source off"

# The real keyring that signed nothing here stands for a key that does not match the server.
gpg --export >/dev/null; dd if=/dev/urandom of="$work/other-keyring.pgp" bs=1 count=64 2>/dev/null
cp "$top/packaging/valcon-archive-keyring.pgp" "$work/other-keyring.pgp" 2>/dev/null || :
begin "wrong key" "$work/other-keyring.pgp" "http://127.0.0.1:8092/apt"
[ "$(state)" = "Enabled:no" ] || fail "a server signed by another key turned the source on"
pass "a server whose signature the keyring rejects leaves the source off"

begin "sign-in page" "$work/good-keyring.pgp" "http://127.0.0.1:8094/apt"
[ "$(state)" = "Enabled:no" ] || fail "an HTML sign-in page turned the source on"
pass "a hotel sign-in page leaves the source off"

begin "open and verified" "$work/good-keyring.pgp" "http://127.0.0.1:8092/apt"
[ "$(state)" = "Enabled:yes" ] || fail "a verified open server did not turn the source on"
[ -e "$stamp" ] || fail "no stamp was written when the source turned on"
pass "a verified open server turns the source on"

# Turned off by hand after it was on once: the stamp stays, and the probe leaves it off.
sed -i 's/^Enabled:.*/Enabled: no/I' "$src"
run_probe "$work/good-keyring.pgp"
[ "$(state)" = "Enabled:no" ] || fail "the source came back on after a person turned it off"
pass "a source turned off by hand stays off"

# "apt update" must end with 0 whether the source is off or on, if apt is here.
if command -v apt-get >/dev/null 2>&1; then
	d="$work/aptroot"
	mkdir -p "$d/etc/apt/sources.list.d" "$d/etc/apt/apt.conf.d" "$d/var/lib/apt/lists/partial" \
		"$d/var/lib/apt/lists/auxfiles" "$d/var/cache/apt/archives/partial" "$d/usr/share/keyrings"
	cp "$work/good-keyring.pgp" "$d/usr/share/keyrings/valcon-archive-keyring.pgp"
	opt="-o Acquire::http::Proxy::127.0.0.1=DIRECT -o Dir=$d -o Dir::State=$d/var/lib/apt -o Dir::Cache=$d/var/cache/apt -o Dir::Etc=$d/etc/apt -o Dir::Etc::trusted=$d/usr/share/keyrings/valcon-archive-keyring.pgp"
	cp "$work/source-template" "$d/etc/apt/sources.list.d/valcon.sources"
	# In the image the keyring is at the absolute path the source names; here it is in the test root.
	sed -i "s#^Signed-By:.*#Signed-By: $d/usr/share/keyrings/valcon-archive-keyring.pgp#;s#^URIs:.*#URIs: http://127.0.0.1:8093/apt#" "$d/etc/apt/sources.list.d/valcon.sources"   # closed
	apt-get $opt update >/dev/null 2>&1 || fail "apt update failed while the source was off"
	sed -i "s#^URIs:.*#URIs: http://127.0.0.1:8092/apt#;s/^Enabled:.*/Enabled: yes/I" "$d/etc/apt/sources.list.d/valcon.sources"
	apt-get $opt update >/dev/null 2>&1 || fail "apt update failed while the source was on and verified"
	pass "apt update ends with 0 both off and on"
else
	echo "SKIP  apt-get is not here, not checking apt update"
fi
echo "All update-source checks passed."
