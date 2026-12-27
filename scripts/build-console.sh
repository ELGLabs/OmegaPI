#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Fetch each fork by immutable object ID. Include exactly these sources with the image.
set -euo pipefail
cd "$(dirname "$0")/.."
dest=$1
test -d "$dest"
dest=$(cd "$dest" && pwd)
fetch_console_component() {
    local name=$1 pin=$2 rev cache archive
    rev=$(cat "scripts/$pin.commit")
    [[ "$rev" =~ ^[0-9a-f]{40}$ ]]
    cache="build/$name.git"
    archive="$dest/$name.tar.gz"
    test ! -e "$dest/$name"
    if [[ ! -d "$cache" ]]; then git init --bare -q "$cache"; fi
    test "$(git -C "$cache" rev-parse --is-bare-repository)" = true
    if ! git -C "$cache" cat-file -e "$rev^{commit}" 2>/dev/null; then
        for attempt in 1 2 3; do
            git -C "$cache" fetch --no-tags --depth=1 "https://github.com/ELGLabs/$name.git" "$rev" && break
            sleep "$((attempt * 2))"
        done
    fi
    test "$(git -C "$cache" rev-parse --verify "$rev^{commit}")" = "$rev"
    git -C "$cache" update-ref "refs/omegapi/$rev" "$rev"
    git -C "$cache" archive --format=tar --prefix="$name/" "$rev" | gzip -n -4 >"$archive"
    tar -C "$dest" -xzf "$archive"
    test -s "$dest/$name/LICENSE"
    test -d "$dest/$name/omegapi"
    cp "scripts/$pin.commit" "$dest/"
}
fetch_console_component Onion-Console console
fetch_console_component wifi-manager wifi-manager
python3 -B -m unittest discover -s "$dest/wifi-manager/omegapi"
module="$PWD/src/omega_docks.py"
cd "$dest/Onion-Console/omegapi"
npm ci --ignore-scripts --no-fund --no-audit
node --check ui/console.js
node --check ui/docks.js
sh -n omega-web
python3 -B -m unittest discover -s tests
# Ship the exact dual-licensed pin tables used by this CLI in the
# downloadable console sources and use them in the browser test.
install -m644 "$module" omega_docks.py
npm run build
test -s dist/public/source.tar.gz
test -s dist/public/xterm.js
test -s dist/public/apps.json
