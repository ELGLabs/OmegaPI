#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Build an isolated Malta simulator with the same init and root as the board.
set -euo pipefail
export ARCH=mips CROSS_COMPILE=mipsel-linux-gnu-
mkdir -p /sim
cd /sim
bash /work/scripts/unpack-kernel.sh
make omegapi_malta_defconfig
scripts/config --set-str INITRAMFS_SOURCE "$PWD/early.list" -e INITRAMFS_COMPRESSION_NONE -e ZRAM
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
grep -qx CONFIG_ZRAM=y .config
for key in MIPS_MALTA CPU_LITTLE_ENDIAN CPU_MIPS32_R2 BLK_DEV_SD MIPS_FP_SUPPORT ATA_PIIX EXT4_FS SQUASHFS_XZ OVERLAY_FS SERIAL_8250_CONSOLE GPIO_SIM OMEGAPI_MALTA_TEST GPIO_CDEV_V1 GPIO_SYSFS_LEGACY I2C_CHARDEV SPI_SPIDEV W1_MASTER_OMEGAPI W1_SLAVE_THERM; do
    grep -q "^CONFIG_$key=y$" .config || { echo "Missing $key";exit 1; }
done
make -j"${JOBS:-6}" vmlinux
cp vmlinux /work/build/test-vmlinux-7.4-malta
cp .config /work/build/test-7.4.config
