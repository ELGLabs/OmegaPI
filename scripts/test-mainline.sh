#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Build an isolated Malta simulator with the same init and root as the board.
set -euo pipefail
export ARCH=mips CROSS_COMPILE=mipsel-linux-gnu-
mkdir -p /sim
cd /sim
if [[ ! -f Makefile ]]; then
    archive=/linux-source.tar.xz
    if [[ ! -f $archive ]]; then archive=/work/build/linux-7.4.tar.xz; fi
    printf '%s  %s\n' '59e4a4492710120c2bbbb4308a230137d40e5c3addfda656ef443153f02c5db6' "$archive" | sha256sum -c -
    tar --strip-components=1 -xf "$archive"
fi
# Do not change /linux or put gpio-sim in the MT7688 image. The test bank
# mirrors the controller label and legacy offset range required by AVRDUDE.
sim=drivers/gpio/gpio-sim.c
test -f "$sim.omegapi-orig" || cp "$sim" "$sim.omegapi-orig"
sed -e 's/gc->base = -1;/gc->base = 0;/' \
    -e 's/gc->label = label;/gc->label = "10000600.gpio-bank0";/' \
    "$sim.omegapi-orig" >"$sim"
grep -q 'gc->base = 0;' "$sim"
grep -q '10000600.gpio-bank0' "$sim"
cp /work/tests/avr-sim.h drivers/gpio/
python3 /work/tests/avr-sim.py
cp /work/tests/bus-sim.c drivers/spi/omega-bus-sim.c
if ! grep -q 'omega-bus-sim.o' drivers/spi/Makefile; then
    echo 'obj-y += omega-bus-sim.o' >>drivers/spi/Makefile
fi
if ! grep -q 'omega2-expansion' drivers/spi/spidev.c; then
    sed -i '/^static const struct spi_device_id spidev_spi_ids\[\] = {/a\    { .name = "omega2-expansion" },' drivers/spi/spidev.c
fi
cp /work/tests/malta-gpio.config .config
test -x /work/build/qemu-init-test
cat >early.list <<'LIST'
dir /dev 0755 0 0
nod /dev/console 0600 0 0 c 5 1
dir /proc 0555 0 0
dir /sys 0555 0 0
dir /sd 0700 0 0
dir /ram 0700 0 0
dir /rx 0700 0 0
dir /base 0755 0 0
dir /newroot 0755 0 0
file /init /work/build/qemu-init-test 0755 0 0
LIST
make olddefconfig
for key in MIPS_MALTA CPU_LITTLE_ENDIAN CPU_MIPS32_R2 BLK_DEV_SD MIPS_FP_SUPPORT ATA_PIIX EXT4_FS SQUASHFS_XZ OVERLAY_FS SERIAL_8250_CONSOLE GPIO_SIM GPIO_CDEV_V1 GPIO_SYSFS_LEGACY I2C_CHARDEV SPI_SPIDEV; do
    grep -q "^CONFIG_$key=y$" .config || { echo "Missing $key";exit 1; }
done
make -j"${JOBS:-6}" vmlinux
cp vmlinux /work/build/test-vmlinux-7.4-malta
cp .config /work/build/test-7.4.config
