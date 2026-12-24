#!/bin/bash
set -euo pipefail
export ARCH=mips CROSS_COMPILE=mipsel-linux-gnu-
cd /sim
if [ ! -f Makefile ]; then tar --strip-components=1 -xf /work/build/linux-7.4.tar.xz; fi
cp /work/out/linux-7.4-omega.config .config
scripts/config -d RALINK -d DTB_OMEGA2P -d SOC_MT7620 -d MIPS_CMDLINE_FROM_DTB \
    -e MIPS_MALTA -e CPU_LITTLE_ENDIAN -e CPU_MIPS32_R2 -e MIPS_CMDLINE_FROM_BOOTLOADER \
    -e PCI -e POWER_RESET -e POWER_RESET_SYSCON -e PCI_GT64XXX_PCI0 -e ATA -e ATA_SFF -e ATA_BMDMA -e ATA_PIIX -e BLK_DEV_SD -e SCSI -e RTC_CLASS -e RTC_DRV_CMOS \
    --set-str INITRAMFS_SOURCE "/sim/early.list" --set-str LOCALVERSION "-malta-test"
sed 's|/work/build/early-init|/work/build/qemu-init-test|' /linux/early.list > /sim/early.list
make olddefconfig
for key in MIPS_MALTA CPU_LITTLE_ENDIAN CPU_MIPS32_R2 BLK_DEV_SD MIPS_FP_SUPPORT ATA_PIIX EXT4_FS SQUASHFS_XZ OVERLAY_FS SERIAL_8250_CONSOLE; do
    grep -q "^CONFIG_$key=y$" .config || { echo "Missing $key";exit 1; }
done
make -j6 vmlinux
cp vmlinux /work/build/test-vmlinux-7.4-malta
cp .config /work/build/test-7.4.config
