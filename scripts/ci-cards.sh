#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Work in the isolated rebuild directory, never on the host SD card.
set -euo pipefail
cd "$(dirname "$0")/.."
workdir=$1
[[ "$workdir" =~ ^build/rebuild\.[[:alnum:]]+$ ]]
test -s "$workdir/build/card-initrd.gz"
test ! -e dist/cards
docker run --rm --network none -v "$PWD/$workdir:/work" \
    -e DISK_OWNER="$(id -u):$(id -g)" omegapi-linux:local bash scripts/make-cards.sh
(
    cd "$workdir"
    python3 tests/qemu-disk.py --cards
)
id=$(cut -c1-16 "$workdir/out/rootfs.sha256")
[[ "$id" =~ ^[0-9a-f]{16}$ ]]
cards="$workdir/build/cards"
mkdir -p dist/cards
for mode in persistent ram; do
    file="OmegaPI-$id-$mode.img"
    test -s "$cards/$file"
    zip -q -1 -j "dist/cards/$file.zip" "$cards/$file"
    unzip -tq "dist/cards/$file.zip"
    test "$(unzip -p "dist/cards/$file.zip" | sha256sum | cut -d' ' -f1)" = \
         "$(sha256sum "$cards/$file" | cut -d' ' -f1)"
done
cp "$cards/monitor-pair.h" LICENSE THIRD_PARTY.md dist/cards/
if [[ -f "$workdir/out/KERNEL_REVISION" ]]; then
    cmp scripts/linux.commit "$workdir/out/KERNEL_REVISION"
    cp "$workdir/out/KERNEL_REVISION" dist/cards/
fi
cp "$workdir/build/firmware/LICENSE" dist/cards/LICENSE.ralink
git rev-parse HEAD >dist/cards/SD-REVISION
(cd "$cards"; sha256sum *.img) >dist/cards/IMAGES.sha256
(cd dist/cards; sha256sum -- * >CARDS.sha256; sha256sum -c CARDS.sha256)
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    {
        printf '### Whole microSD images for boot set `%s`\n' "$id"
        echo 'Both images passed MIPS guest boot. Persistent mode kept a test file across two boots.'
        echo 'Extract a single image ZIP and write its .img to a spare card. Check the bootloader pairing before use.'
        echo
        echo '~~~text'
        cat "$cards/monitor-pair.h"
        echo '~~~'
    } >>"$GITHUB_STEP_SUMMARY"
fi
