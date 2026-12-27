"""Bounded upload for the Onion legacy monitor without loadb."""

import base64
import binascii
import hashlib
import re
import struct
import time

from serial_io import ROOT

STUB_ADDR = 0xA1000000
ADDR = 0x82000000
PROMPT = rb"(?:^|[\r\n])(?:Omega2|MT7628) # ?"


def cmd(link, s, timeout=4):
    link.send(s.encode("ascii") + b"\r")
    return link.read_to(PROMPT, timeout)


def check_crc(link, addr, data):
    if addr not in (STUB_ADDR, ADDR) or not 1 <= len(data) < 0x1000000:
        raise ValueError()
    val = binascii.crc32(data)
    reply = cmd(link, f"crc32 {addr:x} {len(data):x}", 12)
    m = re.search(
        rb"CRC32 for ([a-f0-9]{8}) [.]{3} ([a-f0-9]{8}) ==> ([a-f0-9]{8})",
        reply,
        re.IGNORECASE,
    )
    if not m or [int(i, 16) for i in m.groups()] != [addr, addr + len(data) - 1, val]:
        raise RuntimeError("U-Boot CRC mismatch " + repr(reply[-180:]))
    return val


def install(link, log, probe=False):
    path = getattr(link, "workspace", ROOT) / ("build/sd-read.bin" if probe else "out/uart-to-ram.bin")
    buf = path.read_bytes()
    if probe:
        checks = [
            "ca09a6fa4164780a5ea51eb00869d1cab9656f606199c05cc5188962814d9fe1  sd-read.bin"
        ]
    else:
        checks = path.with_name("SHA256SUMS").read_text().splitlines()
    if not (
        0 < len(buf) <= (16384 if probe else 4096)
        and len(buf) % 4 == 0
        and f"{hashlib.sha256(buf).hexdigest()}  {path.name}" in checks
    ):
        raise ValueError("Check RAM receiver image")
    for word, desc in [
        ("mm", b"memory modify"),
        ("go", b"start application"),
        ("crc32", b"CRC32"),
        ("bootm", b"boot application"),
    ]:
        helptext = cmd(link, "help " + word)
        if desc not in helptext:
            raise RuntimeError("Cannot confirm " + word + " support")
    link.send(f"mm.l {STUB_ADDR:x}\r".encode())
    for x in range(0, len(buf) + 1, 4):
        ans = link.read_to(rb"[a-fA-F0-9]{8}: [a-fA-F0-9]{8} \? |Omega2 # ", 2)
        m = re.search(rb"([0-9a-fA-F]{8}): [a-fA-F0-9]{8} \? ", ans)
        if not m or int(m[1], 16) != STUB_ADDR + x:
            raise ValueError("No matching next RAM address " + repr(ans[-48:]))
        if x == len(buf):
            break
        (val,) = struct.unpack_from("<I", buf, x)
        link.send(f"{val:08x}\r".encode())
    link.send(b"q\r")
    link.read_to(PROMPT, 3)
    crc = check_crc(link, STUB_ADDR, buf)
    log(f"RAM receiver {len(buf)} bytes verified at {STUB_ADDR:08x}, CRC32 {crc:08x}")


def read_sd(link, log, data):
    """Run only the matching read-only diagnostic from the bootloader fork."""
    match = re.fullmatch(rb"OmegaPI-([0-9a-f]{16})-[0-9a-f]{6}\x00", data[32:64])
    if not match:
        raise ValueError("Expected the paired OmegaPI kernel name")
    image_id = match.group(1).decode("ascii")
    install(link, log, probe=True)
    log("Starting the SD diagnostic in RAM")
    reply = cmd(link, f"go {STUB_ADDR:x} {image_id}", 75)
    code = re.search(rb"Application terminated, rc = 0x([a-fA-F0-9]+)", reply)
    if not code:
        raise RuntimeError("Missing SD diagnostic result")
    status = int(code[1], 16)
    if status:
        log(f"SD diagnostic returned {status}, falling back to UART")
        return False
    crc = check_crc(link, ADDR, data)
    log(f"Read the kernel from SD. U-Boot verified CRC32 {crc:08x}")
    return True


def receive(link, log, data):
    if not 64 <= len(data) < 0x1000000:
        raise ValueError("Unreasonable length")
    install(link, log)
    link.send(f"go {STUB_ADDR:x}\r".encode())
    reply = link.read_to(rb"~R[a-fA-F0-9]{8}\n|Omega2 # ", 4)
    if f"~R{len(data):08x}\n".encode() not in reply:
        raise ValueError("No matching receiver for uImage size")
    log("UART receiver ready. Transferring the kernel to RAM.")
    start = last = time.monotonic()
    bad = 0
    for off in range(0, len(data), 3072):
        b = data[off : off + 3072]
        frame = b"@" + base64.b64encode(b).rstrip(b"=") + b"."
        for attempt in range(8):
            link.send(frame)
            r = link.read_to(rb"~[CE][a-f0-9]{8}\n|Omega2 # ", 2.2)
            ok = r.endswith(f"~C{binascii.crc32(b):08x}\n".encode())
            if b"Omega2 #" in r:
                raise ValueError("Receiver ended prematurely")
            link.send(b"Y" if ok else b"N")
            pos = off + (len(b) if ok else 0)
            ack = link.read_to(rb"~P[a-f0-9]{8}\n|Omega2 # ", 2)
            if not ack.endswith(f"~P{pos:08x}\n".encode()):
                if ok and ack.endswith(f"~P{off:08x}\n".encode()):
                    # An unrecognised commit byte leaves the receiver at the same offset.
                    bad += 1
                    continue
                raise RuntimeError(
                    f"Receiver offset mismatch expected {pos:08x}, received {ack[-28:]!r}"
                )
            if ok:
                break
            bad += 1
        else:
            link.send(b"!")
            raise RuntimeError("UART retry limit")
        now = time.monotonic()
        if now - last > 20 or pos == len(data):
            log(
                f"RAM {pos}/{len(data)} ({pos / len(data):.1%}), {pos / (now - start):.0f} B/s, retries {bad}"
            )
            last = now
    ending = link.read_to(PROMPT, 4)
    if b"Application terminated, rc = 0x0" not in ending:
        raise RuntimeError(repr(ending[-125:]))
    crc = check_crc(link, ADDR, data)
    log(f"Kernel in RAM verified with U-Boot CRC32 {crc:08x}")
