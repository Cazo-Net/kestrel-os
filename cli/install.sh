#!/bin/sh
# Put the "valcon" command with all its parts into a folder that becomes the system: install.sh DIR
set -eu
from=$(cd "$(dirname "$0")" && pwd)
install -Dm755 "$from/valcon" "$1/usr/bin/valcon"
install -Dm755 -t "$1/usr/lib/valcon-cli" "$from/scan" "$from/powershell"
install -m644 "$from/microsoft.asc" "$1/usr/lib/valcon-cli/microsoft.asc"
install -Dm644 "$from/completion.bash" "$1/usr/share/bash-completion/completions/valcon"
install -Dm644 -t "$1/usr/share/applications" "$from/valcon-admin.desktop"
