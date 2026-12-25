#!/bin/sh
# "Get Caido" downloads, checks and installs as root, in one go: a program of the user must not get
# hold of the file between the check and the installation. The server, the password box and apt are played here.
set -eu
script=$(cd "$(dirname "$0")/.." && pwd)/scripts/valcon-get-caido
place=$(mktemp -d)
trap 'rm -rf "$place"' EXIT
export PATH="$place:$PATH" PLACE="$place"
printf package > "$place/good"
hash=$(openssl dgst -sha512 -binary "$place/good" | base64 -w 0)
play() { printf '#!/bin/sh\n%s\n' "$2" > "$place/$1"; chmod 755 "$place/$1"; }
# shellcheck disable=SC2016
{
	play uname 'echo x86_64'
	play id 'echo "$AS"'
	play pkexec 'echo "pkexec $*" >> "$PLACE/log"'
	play apt-get 'echo "apt-get $1 $2" >> "$PLACE/log"; cmp "$3" "$PLACE/good"'
	play curl 'echo curl >> "$PLACE/log"
for last; do :; done
case "$*" in
	*releases/latest*) cat "$PLACE/list" > "$last" ;;
	*) cat "$PLACE/sent" > "$last" ;;
esac'
}
printf '{"links":[{"kind":"desktop","os":"linux","arch":"x86_64","format":"deb","link":"https://example.com/a.deb","hash":"%s"}]}' "$hash" > "$place/list"
check() { [ "$(cat "$place/log" 2>/dev/null)" = "$1" ] || { echo "Wrong: $(cat "$place/log")"; exit 1; }; rm -f "$place/log"; }

AS=1000 sh "$script" > /dev/null
check "pkexec /usr/bin/valcon-get-caido"	# the user's part only asks for the rights

cp "$place/good" "$place/sent"
AS=0 sh "$script" > /dev/null
check "curl
curl
apt-get install -y"

echo other > "$place/sent"
! AS=0 sh "$script" > /dev/null 2>&1 || { echo "Wrong: a file with another checksum was installed"; exit 1; }
check "curl
curl"
echo "Get Caido is right."
