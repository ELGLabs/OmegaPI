#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Build in a disposable container. The board, its environment and the SD
# images are never opened for writing.
set -euo pipefail
cd "$(dirname "$0")/.."
work=${1:?pass the isolated directory containing out/ and build/cards/}
[[ "$work" =~ ^build/rebuild\.[[:alnum:]]+$ && -d "$work/out" && ! -L "$work" ]]
test ! -e dist/uboot
commit=$(cat scripts/uboot.commit)
[[ "$commit" =~ ^[0-9a-f]{40}$ ]]
repo=build/uboot.git
if [[ ! -d "$repo" ]]; then git init -q --bare "$repo"; fi
test "$(git -C "$repo" rev-parse --is-bare-repository)" = true
if ! git -C "$repo" cat-file -e "$commit^{commit}" 2>/dev/null; then
    for attempt in 1 2 3; do
        if git -C "$repo" fetch --no-tags --depth=1 \
            https://github.com/ELGLabs/omega2-bootloader.git "$commit"; then break; fi
        if [[ $attempt == 3 ]]; then exit 1; fi
        sleep "$((attempt * 3))"
    done
fi
test "$(git -C "$repo" rev-parse --verify "$commit^{commit}")" = "$commit"
git -C "$repo" update-ref "refs/omegapi/$commit" "$commit"
python3 scripts/check-artifacts.py "$work/out"
cmp dist/cards/monitor-pair.h "$work/build/cards/monitor-pair.h"
test "$(cat dist/cards/SD-REVISION)" = "$(git rev-parse HEAD)"
(cd dist/cards && sha256sum -c CARDS.sha256)
manifest="$PWD/dist/cards/IMAGES.sha256"
(cd "$work/build/cards" && sha256sum -c "$manifest")

tmp=$(mktemp -d "$PWD/build/monitor.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/bundle"
bundle=$tmp/bundle
# Include the actual sources, configuration, license and build recipes. The
# obsolete vendor toolchain and minifier binaries are unused by this build.
git -C "$repo" archive --format=tar.gz --prefix=omega2-bootloader/ "$commit" \
    -- . ':!tools/buildroot-gcc342.tar.bz2' ':!httpd/vendors/yuicompressor-*.jar' \
    >"$bundle/uboot-source.tar.gz"
cp scripts/uboot.commit "$bundle/UBOOT_REVISION"
cp dist/cards/{monitor-pair.h,SD-REVISION,IMAGES.sha256} "$bundle/"
cp docs/install.md "$bundle/INSTALL.md"
cp scripts/{uboot-container.sh,uboot_bundle.py} Dockerfile.uboot "$bundle/"
docker build -t omegapi-uboot:local - <Dockerfile.uboot
docker run --rm --network none \
    -v "$PWD/$work/out:/images:ro" -v "$PWD/$work/build/cards:/cards:ro" \
    -v "$bundle:/bundle" omegapi-uboot:local bash /bundle/uboot-container.sh
(cd "$bundle" && sha256sum -- * >SHA256SUMS && sha256sum -c SHA256SUMS)
mkdir -p dist/uboot
(cd "$bundle" && zip -q0 "$tmp/OmegaPI-uboot.zip" *)
python3 scripts/uboot_bundle.py "$tmp/OmegaPI-uboot.zip" "$work/out" dist/cards
mv "$tmp/OmegaPI-uboot.zip" dist/uboot/
(cd dist/uboot && sha256sum OmegaPI-uboot.zip >UBOOT.sha256)
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    {
        echo '### U-Boot for Omega2+ / Omega2S+ (128 MiB RAM, 32 MiB SPI NOR)'
        echo "[Bootloader source](https://github.com/ELGLabs/omega2-bootloader/commit/$commit)"
        echo
        echo 'Both whole-card images reached Linux entry in the MIPS model. No board was flashed.'
        echo 'Use the installation guide in OmegaPI-uboot.zip before attempting an update.'
    } >> "$GITHUB_STEP_SUMMARY"
fi
