#!/usr/bin/env python3
"""Check the MIPS SD receiver on a local pseudo-terminal without touching hardware."""

import os
import pty
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from delta import BLOCK, Delta, record


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def transfer(folder, source, target, offset, delta_mode=True):
    delta = Delta(source)
    original = folder / delta.name
    if not original.exists():
        original.write_bytes(source)
    require(original.read_bytes() == source, "base changed before transfer")
    (folder / "payload.part").unlink(missing_ok=True)
    if offset:
        (folder / "payload.part").write_bytes(target[:offset])
    args = [
        "qemu-mipsel-static",
        ROOT / "out/sd-upload-rx",
        str(len(target)),
        "500000",
        str(offset),
    ]
    if delta_mode:
        args.append(delta.name)
    master, slave = pty.openpty()
    pending = bytearray()

    def response():
        end = time.monotonic() + 5
        while b"\n" not in pending:
            if time.monotonic() >= end:
                raise TimeoutError("Receiver handshake failed")
            if select.select([master], [], [], 0.2)[0]:
                pending.extend(os.read(master, 8192))
        newline = pending.index(10)
        line = bytes(pending[:newline]).rstrip(b"\r")
        del pending[: newline + 1]
        return line

    def send(data):
        while data:
            data = data[os.write(master, data) :]

    wire = 0
    with subprocess.Popen(args, stdin=slave, stdout=slave, cwd=folder) as child:
        try:
            require(
                response() == f"OMEGA-RX {offset} 500000".encode(), "bad initial offset"
            )
            time.sleep(0.05)
            for pos in range(offset, len(target), BLOCK):
                block = target[pos : pos + BLOCK]
                packet = record(pos, block, delta if delta_mode else None)
                if pos == offset:
                    for broken in (
                        packet[:16] + b"@ffffffff\n",
                        packet[:16] + b"@0\n",
                        packet[:8] + (b"0" if packet[8] != 48 else b"1") + packet[9:],
                    ):
                        send(broken)
                        require(response() == f"RETRY {pos}".encode(), "bad retry")
                wire += len(packet)
                send(packet)
                require(response() == f"OK {pos + len(block)}".encode(), "bad ACK")
            require(child.wait(timeout=5) == 0, "receiver failure")
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)
            os.close(slave)
            os.close(master)
    require(original.read_bytes() == source, "base file was modified")
    require((folder / "payload.part").read_bytes() == target, "output mismatch")
    print(
        "mode",
        "delta" if delta_mode else "normal",
        "resume",
        offset,
        "total",
        len(target),
        "copied",
        delta.copied,
        "wire bytes",
        wire,
        flush=True,
    )
    return delta.copied


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        source = b"hsqs" + os.urandom(32 * BLOCK + 16)
        target = source[:BLOCK] + b"moved" + source[BLOCK:]
        transfer(folder, source, target, 0, False)
        require(transfer(folder, source, target, 0) > 29 * BLOCK, "no copy records")
        transfer(folder, source, target, BLOCK * 3)
        if len(sys.argv) == 3:
            transfer(
                folder,
                Path(sys.argv[1]).read_bytes(),
                Path(sys.argv[2]).read_bytes(),
                0,
            )
