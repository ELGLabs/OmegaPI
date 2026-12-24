#!/usr/bin/env python3
"""Check file integrity, architecture, built-in drivers, embedded DTB and boot parameters."""

import hashlib
import lzma
import re
import zlib
from pathlib import Path

from payload import name_for
from kermit_omega import LOAD, verify_image

base = Path(__file__).resolve().parent.parent
out = base / "out"


def need(value, desc):
    if not value:
        raise ValueError(desc)


verified = set()
for line in (out / "SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ", 1)
    need(
        Path(name).name == name and name not in verified,
        "unsafe or duplicate manifest entry",
    )
    need(hashlib.sha256((out / name).read_bytes()).hexdigest() == digest, name)
    verified.add(name)
    print(name, "OK")
required = {
    "debian12-mipsel.sqfs",
    "omega2s-7.4-ram.uImage",
    "omega2s-128.dtb",
    "linux-7.4-omega.config",
    "uart-to-ram.bin",
    "sd-upload-rx",
    "rootfs.sha256",
    "packages.tsv",
}
need(required <= verified, f"unchecked artifacts: {required - verified}")
cfg = (out / "linux-7.4-omega.config").read_text()
for option in [
    "CPU_LITTLE_ENDIAN",
    "CPU_MIPS32_R2",
    "DTB_OMEGA2P",
    "MIPS_FP_SUPPORT",
    "BLK_DEV_INITRD",
    "MMC_MTK",
    "MMC_BLOCK",
    "EXT4_FS",
    "SQUASHFS_XZ",
    "OVERLAY_FS",
    "PINCTRL_SINGLE",
    "BLK_DEV_LOOP",
    "MIPS_CMDLINE_FROM_DTB",
    "DEVTMPFS",
    "GPIO_MT7621",
    "GPIO_CDEV_V1",
    "GPIO_SYSFS_LEGACY",
    "SPI_MT7621",
    "SPI_SPIDEV",
    "I2C_MT7621",
    "I2C_CHARDEV",
    "NVMEM",
    "MT7603E",
    "NET_MEDIATEK_SOC",
    "NET_DSA_MT7628",
    "PWM_MEDIATEK",
    "LEDS_GPIO",
    "EFI_PARTITION",
    "USB_VIDEO_CLASS",
    "SND_USB_AUDIO",
    "USB_ACM",
    "USB_SERIAL_CH341",
    "KEYBOARD_GPIO",
    "USB_OHCI_HCD_PLATFORM",
    "SERIAL_8250_CONSOLE",
]:
    need("CONFIG_" + option + "=y\n" in cfg, option)
need("# CONFIG_MTD is not set" in cfg, "no SPI flash MTD")
need("CONFIG_DEVMEM=y" not in cfg, "no /dev/mem")
need("CONFIG_NVMEM_SYSFS=y" not in cfg, "no direct nvmem readout")
need("CONFIG_SERIAL_8250_RUNTIME_UARTS=3" in cfg, "UART count")
packages = (out / "packages.tsv").read_text().strip().splitlines()
for pkg in packages:
    need(pkg.split("\t")[-1] == "installed", pkg)
for name in [
    "sysvinit-core",
    "dpkg",
    "base-files",
    "libc6",
    "apt",
    "bash",
    "gpiod",
    "python3-libgpiod",
    "avrdude",
    "iw",
    "hostapd",
    "wpasupplicant",
    "wireless-regdb",
    "dnsmasq-base",
    "i2c-tools",
    "python3-smbus",
    "python3-spidev",
    "python3-serial",
    "picocom",
    "nftables",
]:
    need(any(re.match(name + r"(:mipsel)?\t", pkg) for pkg in packages), name)
data = verify_image(out / "omega2s-7.4-ram.uImage")
payload = (out / "debian12-mipsel.sqfs").read_bytes()
need(payload[:4] == b"hsqs", "SquashFS magic")
image_id = (
    f"OmegaPI-{hashlib.sha256(payload).hexdigest()[:16]}-{len(payload) // 4096:06x}"
)
need(data[32:64] == image_id.encode() + b"\0", "kernel to SD root mapping")
raw = lzma.decompress(data[64:], format=lzma.FORMAT_ALONE)
need(b"OMEGAPI-INIT RAM trial." in raw, "initramfs")
need(b"Linux version 7.4.0-omegapi" in raw, "Linux build")
need(f"/sd/omegapi-bookworm/{name_for(payload)}".encode() in raw, "SD path")
device = (out / "omega2s-128.dtb").read_bytes()
for name in (
    b"mediatek,mt7620-mmc",
    b"console=ttyS0,115200",
    b"ralink,mt7688a-soc",
    b"mmc@10130000",
    b"onion,omega2-factory",
    b"onion,omega2-expansion",
    b"mediatek,mt7628-wmac",
    b"mediatek,mt7628-esw",
    b"mediatek,mt7628-pwm",
    b"amber:system",
):
    need(name in device, name)
for filename in (b"mt7628_e1.bin", b"mt7628_e2.bin", b"LICENSE.ralink"):
    need(b"lib/firmware/" + filename in raw, "Missing firmware or notice")
need(len(payload) <= 64 * 1024**2, "RAM fallback image too large")
need(LOAD == 0x82000000, "RAM staging address")
need(
    (out / "rootfs.sha256").read_text().split()[0]
    == hashlib.sha256(payload).hexdigest(),
    "rootfs checksum",
)
need(b"Omega SDXC pads" in raw, "board-specific MMC driver")
print(
    "Image bytes:", len(data), "Kernel bytes:", len(raw), "staging address:", hex(LOAD)
)
print(
    "Rootfs bytes:",
    len(payload),
    "CRC32:",
    hex(zlib.crc32(payload)),
    "packages:",
    len(packages),
)
print("All local checks passed")
