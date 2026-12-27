#!/bin/bash
set -euo pipefail
export ARCH=mips CROSS_COMPILE=mipsel-linux-gnu-
cd /linux
# The fork owns the board DTS, drivers and base configuration. This build
# supplies the Debian initramfs and compressed swap for the root filesystem.
make omegapi_defconfig
scripts/config --set-str INITRAMFS_SOURCE "$PWD/early.list" -e INITRAMFS_COMPRESSION_NONE -e ZRAM
make olddefconfig
for sym in CPU_LITTLE_ENDIAN MIPS_FP_SUPPORT DTB_OMEGAPI BLK_DEV_INITRD MMC_MTK SWAP ZRAM ZSMALLOC \
    REGULATOR_FIXED_VOLTAGE PINCTRL_SINGLE PINCTRL_OMEGA2 NVMEM_OMEGA2_FACTORY SERIAL_8250_CONSOLE MMC_BLOCK EXT4_FS \
    GPIO_MT7621 GPIO_CDEV GPIO_CDEV_V1 GPIO_SYSFS_LEGACY NVMEM I2C_MT7621 I2C_CHARDEV \
    SPI_MT7621 SPI_SPIDEV NET_MEDIATEK_SOC NET_DSA_MT7628 MT7603E PWM_MEDIATEK \
    LEDS_GPIO LEDS_TRIGGER_TIMER LEDS_TRIGGER_HEARTBEAT KEYBOARD_GPIO INPUT_EVDEV MT7621_WDT RFKILL NF_TABLES USB_OHCI_HCD_PLATFORM \
    IP_MULTICAST W1_MASTER_OMEGAPI W1_MASTER_GPIO W1_SLAVE_THERM \
    USB_HID USB_PRINTER INPUT_UINPUT NTFS3_FS MSDOS_FS NFS_V3 LEDS_TRIGGER_NETDEV \
    NF_CONNTRACK NF_NAT NFT_CT NFT_NAT NFT_MASQ NF_TABLES_IPV4 \
    BLK_DEV_LOOP SQUASHFS_XZ OVERLAY_FS MIPS_CMDLINE_FROM_DTB DEVTMPFS; do
    grep -q "^CONFIG_$sym=y$" .config || { echo "Missing $sym"; exit 1; }
done
if grep -Eq '^CONFIG_(OMEGAPI_MALTA_TEST|GPIO_SIM|MTD|DEVMEM|NVMEM_SYSFS)=[ym]$' .config; then
    echo "Unexpected test or direct flash interface in the board kernel" >&2
    exit 1
fi
cp .config /work/out/linux-7.4-omega.config
