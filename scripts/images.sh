#!/bin/bash
# The kernel, short UART loader, and rootfs must be built as one set.
set -euo pipefail
cd /work
mkdir -p /linux
(cd /linux && bash /work/scripts/unpack-kernel.sh)
bash scripts/kernel-image.sh
python3 -B tests/check-pinmux.py out/omega2s-128.dtb
bash scripts/build-receiver.sh
bash scripts/nolibc.sh /work/out/sd-upload-rx /work/src/uart-rx.c
if [[ ${SMOKE:-0} == 1 ]]; then
    python3 tests/qemu-upload.py
    bash scripts/qemu-verify.sh
fi
cp build/KERNEL_REVISION out/
cd /work/out
sha256sum sd-upload-rx rootfs.sha256 KERNEL_REVISION >>SHA256SUMS
for file in debian12-mipsel.tar.xz source-packages.tsv OmegaPI-console.tar.xz; do
    if [[ -f "$file" ]]; then sha256sum "$file" >>SHA256SUMS; fi
done
