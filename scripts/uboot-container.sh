#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Inputs are read-only. Build in a case-sensitive, clean temporary directory.
set -euo pipefail
export LC_ALL=C TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset PYTHONOPTIMIZE
root=/images/debian12-mipsel.sqfs
kernel=/images/omega2s-7.4-ram.uImage
cd "$(mktemp -d)"
tar -xzf /bundle/uboot-source.tar.gz --strip-components=1
# The vendor wrapper moves the optional minifier out of its private copy.
# Supply an empty marker in its place so it uses the tested shell fallback.
test ! -e httpd/vendors/yuicompressor-2.4.8.jar
touch httpd/vendors/yuicompressor-unused.jar
for option in MT7628_ASIC_BOARD ON_BOARD_SPI_FLASH_COMPONENT ON_BOARD_DDR2 \
              ON_BOARD_1024M_DRAM_COMPONENT ON_BOARD_16BIT_DRAM_BUS UBOOT_ROM; do
    grep -Fqx "$option=y" .config
done
grep -Fqx 'TEXT_BASE=0xBC000000' .config
grep -Eq 'WEBFAILSAFE_UPLOAD_UBOOT_SIZE_IN_BYTES[[:space:]]+\( 192 \* 1024 \)' include/configs/rt2880.h
# The release uses the tested build timestamp for this bootloader revision.
# GCC uses SOURCE_DATE_EPOCH for the two legacy U-Boot date/time strings.
export SOURCE_DATE_EPOCH=1798166361
cd omegapi
python3 pair.py "$root" "$kernel" | cmp - /bundle/monitor-pair.h
# test_pair first builds the monitor against the real kit, then runs positive
# and negative boot tests on that exact binary, including a changed kernel.
python3 test_pair.py "$root" "$kernel"
cmp ../build/paired/monitor-pair.h /bundle/monitor-pair.h
(cd ../build/paired && sha256sum -c SHA256SUMS)
python3 test_relocation.py ../build/paired
python3 test_mips.py ../build/sd-read.bin "$root" "$kernel"
# Exercise both complete, unmodified release cards in the MIPS model.
python3 - "$kernel" <<'PY'
import mmap
import sys
from pathlib import Path

import test_monitor as monitor

kernel = Path(sys.argv[1]).read_bytes()
monitor.BUILD = Path("../build/paired")
binary = monitor.relocated()
for mode in ("persistent", "ram"):
    with Path(f"/cards/OmegaPI-{mode}.img").open("rb") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as card:
            monitor.exercise(*binary, card, kernel, mode, ["sd", "linux"])
PY
cd ..
# Web Recovery programs the full boot partition. Pad only the unused bytes
# with erased NOR values and never append environment or calibration data.
python3 /bundle/uboot_bundle.py --pack build/paired/uboot-experimental.bin /bundle
cp build/sd-read.bin LICENSE COPYING /bundle/
mipsel-linux-gnu-gcc --version | sed -n '1p' > /bundle/TOOLCHAIN
