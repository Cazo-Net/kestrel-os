#!/bin/sh
# Build the assistant's model server (llama-server) as a .deb, inside a Debian 13 root.
#
#   build.sh OUTPUT_DIR
#
# desktop/build.sh runs this in its build chroot. It changes the system it runs in, so
# do not run it on your own machine. Sources come from a dated Debian snapshot, and apt
# checks their signatures.
set -eu

snapshot=20261220T000000Z
# Debian 13 has no llama.cpp package. This is the newest one that works with the ggml in
# trixie-backports; raise both together.
llama=1:1.1.0+dfsg-2
ggml=1.1.1-3~bpo13+1

out=$1
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
[ "$(. /etc/os-release && echo "${VERSION_CODENAME:-}")" = trixie ] || { echo "Needs Debian 13" >&2; exit 1; }

url=http://snapshot.debian.org/archive/debian/$snapshot
list=/etc/apt/sources.list.d/valcon-ai.list
cat > "$list" <<EOF
deb [check-valid-until=no] $url trixie-backports main
deb-src [check-valid-until=no] $url forky main
EOF
trap 'rm -f "$list"' EXIT
apt-get update
apt-get install -y --no-install-recommends build-essential cmake dpkg-dev pkgconf \
	"libggml1=$ggml" "libggml-dev=$ggml"

src=/tmp/valcon-build	# always the same, because its name ends up in compiled programs
rm -rf "$src"
mkdir "$src"
cd "$src"
chmod 755 "$src"
apt-get source "llama.cpp=$llama"
apt-get download "libggml1=$ggml"
cd llama.cpp-*/
# The files in the package get the time of Debian's source, not of today, so that every build gives the same package.
export SOURCE_DATE_EPOCH=$(dpkg-parsechangelog -S Timestamp)

# Only the server, with its own libraries linked in. The web page, model downloads over
# HTTPS and the RPC code are not needed, so they are left out.
eval "$(DEB_BUILD_MAINT_OPTIONS=hardening=+all dpkg-buildflags --export=sh)"
cmake -B build -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF \
	-DLLAMA_USE_SYSTEM_GGML=ON -DLLAMA_OPENSSL=OFF \
	-DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
	-DLLAMA_BUILD_COMMIT=Debian -DLLAMA_BUILD_NUMBER="$(sed 's/^b//' nightly-tag.txt)" \
	-DLLAMA_BUILD_IS_DEV=OFF -DLLAMA_BUILD_APP=OFF \
	-DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
cmake --build build --target llama-server -j"$(nproc)"

p=$src/pkg
install -Ds -m755 build/bin/llama-server "$p/usr/lib/valcon-ai/llama-server"
install -Dm644 debian/copyright "$p/usr/share/doc/valcon-ai-runtime/copyright"
mkdir -p "$p/DEBIAN" "$src/debian"
printf 'Source: valcon-ai-runtime\n\nPackage: valcon-ai-runtime\nArchitecture: any\n' > "$src/debian/control"
depends=$(cd "$src" && dpkg-shlibdeps -O "$p/usr/lib/valcon-ai/llama-server" | sed 's/^shlibs:Depends=//')
cat > "$p/DEBIAN/control" <<EOF
Package: valcon-ai-runtime
Version: $(echo "$llama" | sed 's/^1://')~valcon1
Architecture: $(dpkg --print-architecture)
Maintainer: CAZO NET <noreply@github.com>
Depends: $depends
Section: misc
Priority: optional
Homepage: https://github.com/ggml-org/llama.cpp
Description: llama.cpp model server for the Valcon assistant
 The llama-server program from llama.cpp, built from Debian's source package without
 its web page or HTTPS client. The assistant starts it without network access.
EOF
mkdir -p "$out"
dpkg-deb --root-owner-group --build "$p" "$out"
cp "$src"/libggml1_*.deb "$out/"
rm -rf "$src"
ls -l "$out"
