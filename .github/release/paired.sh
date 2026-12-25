#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# A second build from the Debian mirror will change the ID and the kernel CRC.
# Assemble cards with the exact input files that passed the physical cold boot.
set -euo pipefail
root=$PWD
id=bbdfc2e558a56b07
(cd inputs && sha256sum -c ../.github/release/v0.1.0.sha256)
mkdir -p build
work=$(mktemp -d build/rebuild.XXXXXXXX)
cp -R scripts tests patches src "$work/"
mkdir -p "$work"/{build/firmware,out,sources}
unzip -q "inputs/OmegaPI-$id-boot-kit.zip" -d "$work/out"
unzip -q "inputs/OmegaPI-$id-sources.zip" -d "$work/sources"
(
    cd "$work"
    (cd sources && sha256sum -c SHA256SUMS)
    (cd out && sha256sum -c SHA256SUMS)
    cmp sources/REVISION out/REVISION
    cmp sources/source-packages.tsv out/source-packages.tsv
    grep -qx '10051580bdcaebeeb0b48b037f20f00ddfdd3258' out/REVISION
    grep -q "^$id" out/rootfs.sha256
    cp out/LICENSE.ralink build/firmware/LICENSE
    python3 scripts/check-artifacts.py
    bash scripts/verify-local.sh
    mkdir build/source-check
    tar -xf sources/debian-sources.tar -C build/source-check
    (cd build/source-check && python3 ../../scripts/verify-sources.py ../../out/source-packages.tsv)
)
docker build -t omegapi-bookworm:local - <Dockerfile
docker build -t omegapi-linux:local - <Dockerfile.kernel
docker run --rm -v "$root/$work:/work" omegapi-linux:local bash scripts/prepare.sh --guest-only
docker run --rm --network none -v "$root/$work:/work" omegapi-linux:local bash -ec '
    mkdir -p /linux
    tar --strip-components=1 -C /linux -xf sources/linux-7.4.tar.xz linux-7.4/tools/include/nolibc
    python3 scripts/mkpayload.py
    bash scripts/qemu-verify.sh
'
bash scripts/ci-cards.sh "$work"
diff -u - dist/cards/monitor-pair.h <<'PAIR'
#define OMEGA_DEFAULT_ID "bbdfc2e558a56b07"
#define OMEGA_DEFAULT_SIZE 4073785U
#define OMEGA_DEFAULT_CRC 0xa5be437cU
PAIR
# Use the fork's production filesystem reader with both filename conventions.
cp reader/omegapi/host.c "$work/build/paired-host.c"
sed -i '/fs.capacity = size/i\    fs.requested_id = OMEGA_DEFAULT_ID;' "$work/build/paired-host.c"
cc -O2 -Wall -Ireader/omegapi -include dist/cards/monitor-pair.h \
    "$work/build/paired-host.c" reader/omegapi/reader.c -o "$work/build/paired-reader"
cc -O2 -Wall reader/omegapi/{host,reader}.c -o "$work/build/generic-reader"
for image in "$work"/build/cards/*.img; do
    "$work/build/paired-reader" "$image" "$work/out/omega2s-7.4-ram.uImage"
    "$work/build/generic-reader" "$image" "$work/out/omega2s-7.4-ram.uImage"
done
