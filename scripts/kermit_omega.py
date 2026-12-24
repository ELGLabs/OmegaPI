"""Minimal stop-and-wait Kermit sender for the legacy Onion U-Boot loadb."""

import hashlib
import lzma
import struct
import time
import zlib
from pathlib import Path

LOAD = 0x82000000  # Staging area 32 MiB into 128 MiB RAM.
PKT = 2048


def chk(data):
    s = sum(data)
    return 32 + ((s + ((s >> 6) & 3)) & 63)


def quote(data):
    # 8-bit channel, control quoting only. U-Boot reserves '#' (0x23).
    out = bytearray()
    for v in data:
        if v < 32 or v == 127:
            out.extend((35, v ^ 64))
        elif v == 35:
            out.extend(b"##")
        else:
            out.append(v)
    return bytes(out)


def frame(seq, kind, body=b""):
    if len(kind) != 1 or len(body) > 9023:
        raise ValueError("Kermit field width")
    seq = 32 + (seq % 64)
    if len(body) <= 91:
        head = bytes((35 + len(body), seq)) + kind
    else:
        hi, lo = divmod(len(body) + 1, 95)
        h = bytes((32, seq)) + kind + bytes((32 + hi, 32 + lo))
        head = h + bytes((chk(h),))
    payload = head + body
    return b"\x01" + payload + bytes((chk(payload), 13))


def packets(data):
    # MAXL TIME NPAD PADC EOL QCTL QBIN CHKT REPT CAPAS WINDO MAXLX1 MAXLX2
    hello = bytes((126, 37, 32, 64, 45, 35, 78, 49, 78, 34, 32, 126, 126))
    yield 0, b"S", frame(0, b"S", hello), 0
    yield 1, b"F", frame(1, b"F", b"linux.bin"), 0
    seq = 2
    for offset in range(0, len(data), PKT):
        block = data[offset : offset + PKT]
        yield seq, b"D", frame(seq, b"D", quote(block)), offset + len(block)
        seq = (seq + 1) % 64
    yield seq, b"Z", frame(seq, b"Z"), len(data)
    seq = (seq + 1) % 64
    yield seq, b"B", frame(seq, b"B"), len(data)


def verify_image(path):
    path = Path(path)
    blob = path.read_bytes()
    sha = hashlib.sha256(blob).hexdigest()
    checks = path.with_name("SHA256SUMS").read_text().splitlines()
    if f"{sha}  {path.name}" not in checks:
        raise ValueError("uImage SHA256 mismatch")
    magic, hcrc, _stamp, n, load, entry, crc, os_id, arch, typ, comp, _name = (
        struct.unpack(">7I4B32s", blob[:64])
    )

    def require(ok, msg):
        if not ok:
            raise ValueError(msg)

    require(
        magic == 0x27051956 and (os_id, arch, typ, comp) == (5, 5, 2, 3),
        "Expected legacy MIPS Linux LZMA uImage",
    )
    require(zlib.crc32(blob[:4] + bytes(4) + blob[8:64]) == hcrc, "Bad header CRC")
    require(len(blob) == n + 64 and zlib.crc32(blob[64:]) == crc, "Bad data checksum")
    size = struct.unpack_from("<Q", blob, 69)[0]
    require(
        0 < size < 16 * 1024**2 and load == 0x80000000 and load <= entry < load + size,
        "Unexpected memory map",
    )
    require(load + size < LOAD and LOAD + len(blob) < 0x87000000, "RAM overlap")
    raw = lzma.decompress(blob[64:], format=lzma.FORMAT_ALONE, memlimit=32 * 1024**2)
    require(len(raw) == size, "Bad LZMA stream length")
    require(
        b"Linux version 7.4" in raw and b"OMEGAPI-EXEC" in raw,
        "Wrong kernel or missing init",
    )
    require(
        path.with_name("omega2s-128.dtb").read_bytes() in raw,
        "Missing embedded board description",
    )
    return blob


def send_kermit(link, data, log):
    start = last = time.monotonic()
    retries = 0
    for seq, kind, pkt, sent in packets(data):
        for attempt in range(9):
            link.send(pkt)
            try:
                ack = link.read_to(rb"\x01[\x23-\x7e][\x20-\x5f][YN][^\r]{1,30}\r", 2.5)
            except TimeoutError:
                if (
                    b" # " in link.buf
                    or b"Linux version" in link.buf
                    or b"Bad Magic" in link.buf
                ):
                    raise
                if kind == b"B":
                    raise
                link.buf = b""
                retries += 1
                continue
            data_ack = ack[ack.rfind(b"\x01") + 1 : -1]
            if (
                data_ack[0] == len(data_ack) + 31
                and data_ack[1] == seq + 32
                and data_ack[2:3] == b"Y"
                and chk(data_ack[:-1]) == data_ack[-1]
            ):
                if kind == b"S" and (len(data_ack) < 14 or not (data_ack[12] & 2)):
                    raise RuntimeError("No long packet support")
                break
            retries += 1
        else:
            raise RuntimeError("Too many Kermit retries")
        now = time.monotonic()
        if now - last > 20 or kind == b"B":
            log(
                f"Kermit {sent}/{len(data)} ({sent / len(data):.1%}), {sent / (now - start):.0f} B/s, retries={retries}"
            )
            last = now
    return retries
