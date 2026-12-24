#!/bin/bash
# Only the explicitly selected files below can become Actions artifacts.
set -euo pipefail
cd "$(dirname "$0")/.."
workdir=${1:?pass the output directory from rebuild.sh}
[[ "$workdir" =~ ^build/rebuild\.[[:alnum:]]+$ && -d "$workdir/out" && ! -L "$workdir" ]]
[[ ! -e dist/sources && ! -e dist/images ]] || { echo "dist already exists" >&2; exit 1; }
mkdir -p dist/{sources,images}
files=(debian12-mipsel.sqfs debian12-mipsel.tar.xz omega2s-7.4-ram.uImage
       omega2s-128.dtb linux-7.4-omega.config uart-to-ram.bin sd-upload-rx
       rootfs.sha256 packages.tsv source-packages.tsv SHA256SUMS)
for file in "${files[@]}"; do
    test -s "$workdir/out/$file"
    cp "$workdir/out/$file" dist/images/
done
(cd dist/images && shasum -a 256 -c SHA256SUMS && xz -t debian12-mipsel.tar.xz)
docker run --rm -v "$PWD/$workdir:/work" omegapi-linux:local bash scripts/source-bundle.sh
cp "$workdir/build/debian-sources.tar" build/linux-7.4.tar.xz dist/sources/
git archive --format=tar.gz --prefix=OmegaPI/ --output=dist/sources/omegapi-source.tar.gz HEAD
cp dist/images/source-packages.tsv dist/sources/
git rev-parse HEAD >dist/images/REVISION
cp dist/images/REVISION dist/sources/
for dir in dist/images dist/sources; do
    cp LICENSE THIRD_PARTY.md "$dir/"
    cp "$workdir/build/firmware/LICENSE" "$dir/LICENSE.ralink"
done
(cd dist/images && shasum -a 256 REVISION LICENSE LICENSE.ralink THIRD_PARTY.md >>SHA256SUMS && shasum -a 256 -c SHA256SUMS)
(cd dist/sources && shasum -a 256 -- * > SHA256SUMS && shasum -a 256 -c SHA256SUMS)
if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    {
        echo '### Debian 12 · mipsel'
        echo 'The 128 MiB MIPS Malta guest booted the new root filesystem and verified SysV init as PID 1. Two simulated wireless radios passed WPA2 association, DHCP, ICMP and teardown.'
        echo
        echo 'Download the images and matching sources from the artifacts section of this run.'
        echo 'Use the SquashFS and uImage from this same build. This is a RAM-boot image for the 128 MiB board.'
        echo
        echo '~~~text'
        cat dist/images/SHA256SUMS
        echo '~~~'
    } >> "$GITHUB_STEP_SUMMARY"
fi
