"""Transfer the root image to the initramfs only when explicitly requested by it."""

import base64
import binascii
import hashlib
import re
import time

from serial_io import ROOT

SIZE = 6144


def send_root(link, line, log):
    m = re.search(rb"OMEGAPI-UART-RX (\d+) (\d+) 500000", line)
    if not m:
        raise ValueError("Invalid initramfs handshake")
    pos, total = map(int, m.groups())
    root = (ROOT / "out/debian12-mipsel.sqfs").read_bytes()
    if total != len(root) or pos % SIZE or pos > total:
        raise RuntimeError("Bad root image length or offset")
    if (
        hashlib.sha256(root).hexdigest()
        != (ROOT / "out/rootfs.sha256").read_text().split()[0]
    ):
        raise ValueError("Incorrect local root image")
    log(f"Linux requests the RAM image at offset {pos}")
    start = last = time.monotonic()
    begin = pos
    time.sleep(0.42)
    link.raw(500000)
    link.buf = b""
    errors = 0
    try:
        while pos < total:
            block = root[pos : pos + SIZE]
            frame = (
                ("%08x%08x" % (pos, binascii.crc32(block))).encode()
                + base64.b64encode(block)
                + b"\n"
            )
            link.send(frame)
            try:
                ack = link.read_to(rb"(?:OK|RETRY) \d+\n", 2.5)
            except TimeoutError:
                link.buf = b""
                link.send(b"\n")
                ack = link.read_to(rb"RETRY \d+\n", 3)
            target = int(ack.rstrip().split()[-1])
            if target == pos:
                errors += 1
            elif target == pos + len(block):
                pos = target
            else:
                raise RuntimeError("Unexpected root ACK " + repr(ack[-30:]))
            now = time.monotonic()
            if now - last > 30 or pos == total:
                log(
                    f"UART RAM root {pos}/{total} ({pos / total:.1%}) {(pos - begin) / (now - start):.0f} B/s, retries {errors}"
                )
                last = now
    except TimeoutError:
        log("Lost root ACK, waiting for next receiver offset")
    finally:
        link.raw()
