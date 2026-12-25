#!/bin/sh
# Check that build.sh takes a part kept in output-desktop/ only when it is what this build would make:
# the model with the checksum in models.toml, the model server built from ai/runtime/ as it is now, and
# tool packages from the same SNAPSHOT.
#
#   test_kept_parts.sh
#
# It runs those parts of build.sh and of tools/build-packages.sh in a temporary folder, with stand-ins
# for the download and the compiler. It builds nothing and makes no outside contact.
set -u
here=$(cd "$(dirname "$0")" && pwd)
desktop=$(dirname "$here")
t=$(mktemp -d)
trap 'rm -rf "$t"' EXIT
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; exit 1; }

# part FILE FIRST_LINE: that block of the script, up to its closing "fi"
part() { awk -v first="$2" '$0 == first {on = 1} on {print} on && $0 == "fi" {exit}' "$1"; }
part "$desktop/build.sh" 'if [ "${AI:-0}" = 1 ]; then' > "$t/ai.sh"
part "$desktop/build.sh" 'if [ "${TOOLS:-0}" = 1 ]; then' > "$t/tools.sh"
part "$desktop/tools/build-packages.sh" 'if [ "$(cat "$out/snapshot" 2>/dev/null || true)" != "${SNAPSHOT:-}" ] && compgen -G "$out/*.deb" >/dev/null; then' > "$t/stamp.sh"
grep -Fx 'echo "${SNAPSHOT:-}" > "$out/snapshot"' "$desktop/tools/build-packages.sh" >> "$t/stamp.sh"
for f in ai tools stamp; do [ -s "$t/$f.sh" ] || fail "that part of the script was not found: $f"; done

# A small copy of what the parts read, and stand-ins that count how often they are called.
src=$t/src
mkdir -p "$src/ai/includes/usr/lib/valcon-ai" "$src/ai/includes/usr/share/valcon-ai" "$src/ai/runtime" "$src/art" "$src/tools"
touch "$src/ai/packages.list" "$src/art/logo.svg" "$src/tools/packages.list" "$src/tools/0600-tools.hook.chroot"
echo "first" > "$src/ai/runtime/build.sh"
printf 'the model' > "$t/good.gguf"
printf '[small]\nfile = "other.gguf"\nsha256 = "0"\n[standard]\nfile = "model.gguf"\nurl = "http://invalid/model.gguf"\nsha256 = "%s"\n' \
	"$(sha256sum "$t/good.gguf" | cut -d' ' -f1)" > "$src/ai/includes/usr/share/valcon-ai/models.toml"
cat > "$t/run.sh" <<'END'
set -eu
here=$1 out=$2 work=$3 c=$3/config served=$4 block=$5 snapshot=${SNAPSHOT:-}
mkdir -p "$c/package-lists" "$c/hooks/normal" "$out"
curl() {
	echo curl >> "$out/calls"
	while [ "$1" != -o ]; do shift; done
	cp "$served" "$2"
}
in_builder() {
	echo compile >> "$out/calls"
	mkdir -p "$work/ai-runtime/debs"
	cp "$work/ai-runtime/build.sh" "$work/ai-runtime/debs/valcon-ai-runtime_$(cat "$work/ai-runtime/build.sh")_amd64.deb"
}
. "$block"
END
calls() { grep -c "^$1\$" "$t/out/calls" 2>/dev/null; }
ai() { AI=1 sh "$t/run.sh" "$src" "$t/out" "$t/work" "${1:-$t/good.gguf}" "$t/ai.sh" > "$t/log" 2>&1; }
in_image=$t/work/config/includes.chroot/usr/share/valcon-ai/models/model.gguf

ai || fail "the first build did not pass: $(cat "$t/log")"
[ "$(calls curl)" = 1 ] && [ "$(calls compile)" = 1 ] && cmp -s "$t/good.gguf" "$in_image" || fail "the first build did not download and compile once"
rm -rf "$t/work"
ai || fail "the second build did not pass: $(cat "$t/log")"
[ "$(calls curl)" = 1 ] && [ "$(calls compile)" = 1 ] && cmp -s "$t/good.gguf" "$in_image" || fail "a good kept model or model server was not used again"
pass "good kept parts are used again"

rm -rf "$t/work"
printf 'not the model' > "$t/out/ai/model.gguf"
ai || fail "a build with a changed kept model did not pass: $(cat "$t/log")"
[ "$(calls curl)" = 2 ] && cmp -s "$t/good.gguf" "$in_image" || fail "a changed kept model went into the image"
pass "a changed kept model is downloaded again"

rm -rf "$t/work"
printf 'not the model' > "$t/out/ai/model.gguf"
printf 'still not the model' > "$t/bad.gguf"
ai "$t/bad.gguf" && fail "a build passed with a model that does not match models.toml"
[ ! -e "$in_image" ] && [ ! -e "$t/out/ai/model.gguf" ] || fail "a wrong model was kept or went into the image"
pass "a download that does not match stops the build"

rm -rf "$t/work"
echo "second" > "$src/ai/runtime/build.sh"
ai || fail "a build with a changed ai/runtime did not pass: $(cat "$t/log")"
[ "$(calls compile)" = 2 ] || fail "the kept model server was used although ai/runtime/build.sh changed"
[ "$(ls "$t/work/config/packages.chroot")" = valcon-ai-runtime_second_amd64.deb ] || fail "the image got: $(ls "$t/work/config/packages.chroot")"
[ -f "$t/out/ai/model.gguf" ] || fail "building the model server again removed the model"
rm -rf "$t/work"
ai && [ "$(calls compile)" = 2 ] || fail "the new model server was not kept"
pass "the model server is built again when ai/runtime/ changes, and only then"

# The tools: build-packages.sh writes down the snapshot, build.sh compares it.
tools() { TOOLS=1 SNAPSHOT=$1 sh "$t/run.sh" "$src" "$t/out" "$t/work" "$t/good.gguf" "$t/tools.sh" > "$t/log" 2>&1; }
stamp() { out=$t/out/tools SNAPSHOT=$1 only=" $2 " bash -c 'die() { echo "$*" >&2; exit 1; }; set -euo pipefail; . "$0"' "$t/stamp.sh" > "$t/log" 2>&1; }
mkdir -p "$t/out/tools"
stamp 20261224T000000Z "" || fail "a full build into an empty folder stopped: $(cat "$t/log")"
touch "$t/out/tools/valcon-ffuf_1_amd64.deb"
tools 20261224T000000Z || fail "tools of the same snapshot were refused: $(cat "$t/log")"
tools 20261101T000000Z && fail "tools of another snapshot went into the image"
tools "" && fail "tools of a snapshot went into an image without one"
pass "build.sh takes only tools of its own snapshot"
stamp 20261224T000000Z ffuf || fail "one tool could not be built again with the same snapshot: $(cat "$t/log")"
stamp 20261101T000000Z ffuf && fail "one tool was built with another snapshot than the others"
[ -f "$t/out/tools/valcon-ffuf_1_amd64.deb" ] || fail "a refused build removed packages"
stamp 20261101T000000Z "" || fail "a full build with another snapshot stopped: $(cat "$t/log")"
[ ! -e "$t/out/tools/valcon-ffuf_1_amd64.deb" ] && [ "$(cat "$t/out/tools/snapshot")" = 20261101T000000Z ] || fail "a full build with another snapshot kept the old packages"
pass "build-packages.sh never mixes snapshots in one folder"

# From before the snapshot was written down: good enough for an unpinned image only.
rm "$t/out/tools/snapshot"
touch "$t/out/tools/valcon-ffuf_1_amd64.deb"
tools "" || fail "tools without a snapshot were refused for an image without one: $(cat "$t/log")"
tools 20261224T000000Z && fail "tools of an unknown snapshot went into a pinned image"
pass "tools of an unknown snapshot stay out of a pinned image"
