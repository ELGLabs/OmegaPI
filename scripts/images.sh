#!/bin/bash
# The kernel, short UART loader, and rootfs must be built as one set.
set -euo pipefail
cd /work
mkdir -p /linux
tar --strip-components=1 -C /linux -xf /linux-source.tar.xz
bash scripts/kernel-image.sh
bash scripts/build-receiver.sh
bash scripts/nolibc.sh /work/out/sd-upload-rx /work/src/uart-rx.c
if [[ ${SMOKE:-0} == 1 ]]; then
    python3 tests/qemu-upload.py
    bash scripts/qemu-verify.sh
fi
cd /work/out
sha256sum sd-upload-rx rootfs.sha256 >>SHA256SUMS
for file in debian12-mipsel.tar.xz source-packages.tsv; do
    if [[ -f "$file" ]]; then sha256sum "$file" >>SHA256SUMS; fi
done
