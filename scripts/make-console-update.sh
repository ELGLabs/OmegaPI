#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Offline application update for stock OmegaPI v0.3 to v0.5 Persistent cards.
set -euo pipefail
cd /work
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
target="$stage/OmegaPI-console"
mkdir -p "$target"/{files,packages}
bash scripts/console-files.sh "$target/files"
install -m755 scripts/install-console.py "$target/install.py"
install -m644 scripts/console-0.[45].*.sha256 "$target/"
for pkg in python3-pampy python3-ptyprocess python3-six python3-tornado; do
    tar --wildcards -xf build/first-stage.tar --strip-components=5 -C "$target/packages" \
        "./var/cache/apt/archives/$pkg"'_*.deb'
    shopt -s nullglob
    matches=("$target/packages/$pkg"_*.deb)
    test "$(printf '%s\n' "$target/packages/$pkg"_*.deb | wc -l)" = 1
    test -s "$matches"
    test "$(dpkg-deb -f "$matches" Package)" = "$pkg"
    version=$(dpkg-deb -f "$matches" Version)
    arch=$(dpkg-deb -f "$matches" Architecture)
    [[ "$arch" = all || "$arch" = mipsel ]]
    awk -v pkg="$pkg" -v version="$version" -F '\t' '
        ($1 == pkg || $1 == pkg ":mipsel") && $2 == version && $3 == "installed" {ok=1}
        END {exit !ok}' out/packages.tsv
done
(
    cd "$target"
    find files packages console-0.[45].*.sha256 -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum >SHA256SUMS
    sha256sum -c --quiet SHA256SUMS
)
tar --sort=name --mtime='@0' --owner=0 --group=0 --numeric-owner \
    -C "$stage" -cf - OmegaPI-console | xz -T1 -4 -c >out/OmegaPI-console.tar.xz
xz -t out/OmegaPI-console.tar.xz
ls -lh out/OmegaPI-console.tar.xz
