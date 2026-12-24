#!/usr/bin/env python3
"""Check file integrity, architecture, built-in drivers, embedded DTB and boot parameters."""

import hashlib
import lzma
import re
import zlib
from pathlib import Path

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
    "SERIAL_8250_CONSOLE",
]:
    need("CONFIG_" + option + "=y\n" in cfg, option)
need("# CONFIG_MTD is not set" in cfg, "no SPI flash MTD")
packages = (out / "packages.tsv").read_text().strip().splitlines()
for pkg in packages:
    need(pkg.split("\t")[-1] == "installed", pkg)
for name in ["sysvinit-core", "dpkg", "base-files", "libc6", "apt", "bash"]:
    need(any(re.match(name + r"(:mipsel)?\t", pkg) for pkg in packages), name)
data = verify_image(out / "omega2s-7.4-ram.uImage")
payload = (out / "debian12-mipsel.sqfs").read_bytes()
need(payload[:4] == b"hsqs", "SquashFS magic")
raw = lzma.decompress(data[64:], format=lzma.FORMAT_ALONE)
need(b"OMEGAPI-INIT RAM trial." in raw, "initramfs")
need(b"Linux version 7.4.0-omegapi" in raw, "Linux build")
need(b"/sd/omegapi-bookworm/debian12-mipsel.sqfs" in raw, "SD path")
device = (out / "omega2s-128.dtb").read_bytes()
for name in (
    b"mediatek,mt7620-mmc",
    b"console=ttyS0,115200",
    b"ralink,mt7688a-soc",
    b"mmc@10130000",
):
    need(name in device, name)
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
