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
cp -R scripts tests src "$work/"
mkdir -p "$work"/{build/firmware,out,sources}
unzip -q "inputs/OmegaPI-boot-kit.zip" -d "$work/out"
unzip -q "inputs/OmegaPI-sources.zip" -d "$work/sources"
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
bash scripts/build-uboot.sh "$work"
