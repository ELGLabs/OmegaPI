#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build and verify an OmegaPI bootloader archive for a single SD boot set."""

import argparse
import hashlib
import io
from pathlib import Path
import re
import struct
import tarfile
import zipfile
import zlib

PARTITION = 192 * 1024
SPI_FILE = "OmegaPI-uboot.bin"
PROBE_SHA = "ca09a6fa4164780a5ea51eb00869d1cab9656f606199c05cc5188962814d9fe1"
LAB_KERNEL = "6b94bd44be7668fa56a58f97b41d298d5caf41db2efb067d1a703ac89bf1d8b2"
LAB_MONITOR = "7defa018fa91daa568117b1da474f2146a7b49912adad8f439c27d0893b713d7"
FILES = {
    SPI_FILE, "sd-read.bin", "monitor-pair.h", "INSTALL.md",
    "LICENSE", "COPYING", "TOOLCHAIN", "UBOOT_REVISION", "SD-REVISION",
    "IMAGES.sha256", "uboot-source.tar.gz", "Dockerfile.uboot",
    "uboot-container.sh", "uboot_bundle.py", "MONITOR_SIZE",
}


def require(ok, what):
    if not ok:
        raise ValueError(what)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pair(root, kernel):
    require(root[:4] == b"hsqs" and 0 < len(root) <= 64 << 20
            and not len(root) % 4096, "Invalid SquashFS")
    require(77 <= len(kernel) < 16 << 20, "Invalid uImage size")
    ident = sha(root)[:16]
    magic, hc, _, size, load, entry, dc, flags, name = struct.unpack_from(">8I32s", kernel)
    require(magic == 0x27051956 and flags == 0x05050203 and size == len(kernel) - 64,
            "Invalid MIPS uImage")
    require(load == 0x80000000 and load <= entry < load + (16 << 20),
            "Unexpected kernel load address")
    require(zlib.crc32(kernel[:4] + bytes(4) + kernel[8:64]) == hc
            and zlib.crc32(kernel[64:]) == dc, "Invalid kernel CRC")
    require(name == f"OmegaPI-{ident}-{len(root) // 4096:06x}\0".encode(),
            "Kernel and Debian root do not match")
    return (f'#define OMEGA_DEFAULT_ID "{ident}"\n'
            f'#define OMEGA_DEFAULT_SIZE {len(kernel)}U\n'
            f'#define OMEGA_DEFAULT_CRC 0x{zlib.crc32(kernel):08x}U\n').encode()


def validate_spi(image, size):
    require(len(image) == PARTITION and 128 * 1024 < size <= PARTITION and size % 4 == 0,
            "Invalid bootloader partition or code length")
    require(image[size:] == b"\xff" * (PARTITION - size), "Unexpected data in padding")
    require(image.startswith(bytes.fromhex("ff00001000000000")), "Wrong MT7688 reset vector")
    require(b"OmegaPI: booting Debian from SD" in image[:size], "Missing SD boot code")


def pack(path, dest):
    raw = path.read_bytes()
    image = raw.ljust(PARTITION, b"\xff")
    validate_spi(image, len(raw))
    (dest / SPI_FILE).write_bytes(image)
    (dest / "MONITOR_SIZE").write_text(f"{len(raw)}\n")


def verify(archive, images, cards):
    with zipfile.ZipFile(archive) as z:
        require(sorted(z.namelist()) == sorted(FILES | {"SHA256SUMS"}), "Unexpected ZIP contents")
        require(all(0 < item.file_size <= 8 << 20 for item in z.infolist()), "Bad ZIP size")
        entries = {name: z.read(name) for name in FILES}
        require(sorted(z.read("SHA256SUMS").decode().splitlines()) ==
                sorted(f"{sha(data)}  {name}" for name, data in entries.items()),
                "Incorrect U-Boot checksums")

    for name in ("monitor-pair.h", "SD-REVISION", "IMAGES.sha256"):
        require(entries[name] == (cards / name).read_bytes(), f"Card mismatch in {name}")
    rev = entries["UBOOT_REVISION"]
    require(re.fullmatch(rb"[a-f0-9]{40}\n", rev)
            and rev == Path(__file__).with_name("uboot.commit").read_bytes(),
            "Wrong U-Boot source revision")
    with tarfile.open(fileobj=io.BytesIO(entries["uboot-source.tar.gz"]), mode="r:gz") as src:
        require(src.pax_headers.get("comment") == rev.decode().strip(), "Wrong source archive")
        for name in ("LICENSE", "COPYING", ".config", "omegapi/build.sh", "omegapi/reader.c"):
            require(src.getmember("omega2-bootloader/" + name).isfile(), f"Missing {name}")

    image = entries[SPI_FILE]
    size = int(entries["MONITOR_SIZE"])
    validate_spi(image, size)
    require(sha(entries["sd-read.bin"]) == PROBE_SHA, "Wrong RAM diagnostic")
    kernel = (images / "omega2s-7.4-ram.uImage").read_bytes()
    root = (images / "debian12-mipsel.sqfs").read_bytes()
    require(pair(root, kernel) == entries["monitor-pair.h"], "U-Boot and boot kit mismatch")
    require(sha(root)[:16].encode() + b"\0" in image[:size], "Boot set absent from U-Boot")
    if sha(kernel) == LAB_KERNEL:
        require(sha(image[:size]) == LAB_MONITOR, "v0.1.0 monitor differs from cold-booted code")
        print("Verified exact v0.1.0 monitor code")
    print(f"Verified {size} bytes of U-Boot, {PARTITION} bytes including erased padding")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", action="store_true")
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    if args.pack and len(args.paths) == 2:
        pack(*args.paths)
    elif not args.pack and len(args.paths) == 3:
        verify(*args.paths)
    else:
        parser.error("use --pack RAW DEST or BUNDLE.zip IMAGES CARDS")
