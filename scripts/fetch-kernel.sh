#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Fetch the exact downstream commit without checking out a case-sensitive tree
# on the host. The same git archive supplies both kernels and the source kit.
set -euo pipefail
cd "$(dirname "$0")/.."
dest=${1:?pass the isolated build directory}
commit=$(cat scripts/linux.commit)
[[ $commit =~ ^[0-9a-f]{40}$ ]] || { echo "Expected a full kernel commit ID" >&2; exit 1; }
repo=build/linux.git
url=https://github.com/ELGLabs/linux.git
archive=linux-omegapi.tar.gz
test -d "$dest"
test ! -e "$dest/$archive"
if [[ ! -d "$repo" ]]; then git init -q --bare "$repo"; fi
test "$(git -C "$repo" rev-parse --is-bare-repository)" = true
if ! git -C "$repo" cat-file -e "$commit^{commit}" 2>/dev/null; then
    for attempt in 1 2 3; do
        if git -C "$repo" fetch --no-tags --depth=1 "$url" "$commit"; then break; fi
        if [[ $attempt == 3 ]]; then exit 1; fi
        sleep "$((attempt * 3))"
    done
fi
test "$(git -C "$repo" rev-parse --verify "$commit^{commit}")" = "$commit"
git -C "$repo" update-ref "refs/omegapi/$commit" "$commit"
git -C "$repo" cat-file -e "$commit:arch/mips/configs/omegapi_defconfig"
git -C "$repo" cat-file -e "$commit:arch/mips/configs/omegapi_malta_defconfig"
echo "Archiving ELGLabs/linux at $commit"
git -C "$repo" archive --format=tar --prefix=linux-omegapi/ "$commit" | gzip -n -2 >"$dest/$archive.partial"
mv "$dest/$archive.partial" "$dest/$archive"
cp scripts/linux.commit "$dest/KERNEL_REVISION"
(cd "$dest" && shasum -a 256 "$archive" >"$archive.sha256")
