#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Build whole microSD images in a new directory, without devices or mounts."""

import hashlib
import os
import secrets
import shutil
import struct
import subprocess
import tempfile
import uuid
import zlib
from pathlib import Path

from kermit_omega import verify_image
from payload import carrier_name

MIB = 1024 * 1024
START = 4 * MIB
BOOT_BYTES = 128 * MIB
ROOT_BYTES = 1536 * MIB
OUT = Path("out")
BUILD = Path("build")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(MIB), b""):
            h.update(block)
    return h.hexdigest()


def chs(lba):
    cylinder, remainder = divmod(lba, 255 * 63)
    if cylinder > 1023:
        return b"\xfe\xff\xff"
    head, sector = divmod(remainder, 63)
    return bytes((head, (sector + 1) | ((cylinder >> 8) << 6), cylinder & 255))


def partition_table(sizes):
    require(len(sizes) in (1, 2), "Expected boot and optional root")
    table = bytearray(512)
    table[440:444] = secrets.token_bytes(4)
    table[510:512] = b"\x55\xaa"
    start = START // 512
    for i, size in enumerate(sizes):
        require(size > 0 and size % 512 == 0, "Misaligned partition size")
        sectors = size // 512
        require(start + sectors <= 2**32, "Partition exceeds MBR limits")
        struct.pack_into(
            "<B3sB3sII", table, 446 + i * 16, 0, chs(start), 0x83,
            chs(start + sectors - 1), start, sectors,
        )
        start += sectors
    return table


def write_card(target, parts):
    for part in parts:
        require(part.is_file() and not part.is_symlink(), "Expected regular file")
    sizes = [part.stat().st_size for part in parts]
    table = partition_table(sizes)
    with target.open("xb") as card:
        card.write(table)
        card.seek(START)
        for part in parts:
            with part.open("rb") as src:
                for block in iter(lambda: src.read(MIB), b""):
                    if block.count(0) == len(block):
                        card.seek(len(block), os.SEEK_CUR)
                    else:
                        card.write(block)
        card.truncate()
    require(target.stat().st_size == START + sum(sizes), "Image length")
    with target.open("rb") as card:
        require(card.read(512) == table, "Partition table readback")
        card.seek(START)
        for part, size in zip(parts, sizes):
            readback = hashlib.sha256()
            while size:
                block = card.read(min(size, MIB))
                require(block, "Short partition")
                readback.update(block)
                size -= len(block)
            require(readback.hexdigest() == digest(part), "Partition readback")


def check_root(root, selector, name):
    require(root.stat().st_size == ROOT_BYTES, "Wrong size for SD partition 2")
    with root.open("rb") as f:
        f.seek(1024)
        sb = f.read(128)
    require(sb[56:58] == b"\x53\xef", "Missing ext4 root")
    ident = uuid.UUID(bytes=sb[104:120])
    require(ident.int and selector.read_bytes() == f"SD2 {ident}\n".encode(),
            "Wrong SD2 selector or root UUID")
    marker = subprocess.check_output(["debugfs", "-R", "cat /etc/omegapi-root", root])
    require(marker == f"OmegaPI-Root-v1 {name}\n".encode(), "Wrong root marker")


def boot_partition(temp, root, kernel, selector, ident):
    tree = temp / "files" / "omegapi-bookworm"
    tree.mkdir(parents=True)
    sources = {f"omega-{ident}.uimg": kernel, carrier_name(digest(root)): root}
    if selector:
        sources[selector.name] = selector
    for filename, source in sources.items():
        shutil.copyfile(source, tree / filename)
    # The generic and version-pinned monitors use different kernel names.
    os.link(tree / f"omega-{ident}.uimg", tree / "omega.uimg")
    sources["omega.uimg"] = kernel
    partition = temp / "boot.ext4"
    with partition.open("xb") as f:
        f.truncate(BOOT_BYTES)
    subprocess.run([
        "mkfs.ext4", "-q", "-m0", "-b", "4096", "-L", "OmegaPI-Boot",
        "-E", "lazy_itable_init=0,lazy_journal_init=0", "-d", tree.parent, partition,
    ], check=True)
    subprocess.run(["e2fsck", "-fn", partition], check=True)
    for filename, source in sources.items():
        copy = temp / "readback"
        subprocess.run([
            "debugfs", "-R", f"dump /omegapi-bookworm/{filename} {copy}", partition,
        ], check=True)
        require(digest(copy) == digest(source), f"Bad ext4 file {filename}")
        copy.unlink()
    return partition


def main():
    root = OUT / "debian12-mipsel.sqfs"
    kernel = OUT / "omega2s-7.4-ram.uImage"
    name = carrier_name(digest(root))
    ident = name[len("debian12-"):-len(".sqfs")]
    data = verify_image(kernel)
    expected = f"OmegaPI-{ident}-{root.stat().st_size // 4096:06x}".encode() + b"\0"
    require(data[32:64] == expected, "Wrong kernel for SquashFS")
    disks = BUILD / f"disk-{ident}-SD2"
    writable = disks / "debian.ext4"
    selector = disks / (name + ".root")
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=disks, check=True)
    check_root(writable, selector, name)
    output = BUILD / "cards"
    output.mkdir()
    for variant in ("persistent", "ram"):
        target = output / f"OmegaPI-{ident}-{variant}.img"
        persistent = variant == "persistent"
        with tempfile.TemporaryDirectory() as directory:
            partition = boot_partition(
                Path(directory), root, kernel, selector if persistent else None, ident
            )
            write_card(target, [partition, writable] if persistent else [partition])
        print(f"{target.name} {target.stat().st_size // MIB} MiB")
    (output / "monitor-pair.h").write_text(
        f'#define OMEGA_DEFAULT_ID "{ident}"\n'
        f"#define OMEGA_DEFAULT_SIZE {len(data)}U\n"
        f"#define OMEGA_DEFAULT_CRC 0x{zlib.crc32(data):08x}U\n"
    )
    print(f"Boot set {ident}, kernel {len(data)} bytes, CRC32 {zlib.crc32(data):08x}")


if __name__ == "__main__":
    main()
