#!/usr/bin/env python3
"""Boot the generated SquashFS in a 128 MiB MIPS Malta guest without networking."""

import os
import select
import subprocess
import time
from pathlib import Path

from guest_login import login


def run():
    proc = subprocess.Popen(
        ["bash", "scripts/qemu-test-host.sh"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    console = bytearray()
    evidence = b""
    deadline = time.monotonic() + 330

    def expect(marker):
        while marker not in console:
            if time.monotonic() > deadline or any(
                msg in console
                for msg in (b"Kernel panic", b"OMEGAPI-ERROR", b"OMEGAPI-FALLBACK",
                            b"Login incorrect", b"USERSPACE-FAILED\r\n")
            ):
                raise RuntimeError(f"Guest failed waiting for {marker!r}")
            if not select.select([proc.stdout], [], [], 1)[0]:
                continue
            block = os.read(proc.stdout.fileno(), 4096)
            if not block:
                raise EOFError("Guest exited early")
            console.extend(block)
        data = bytes(console[:console.index(marker) + len(marker)])
        del console[:len(data)]
        return data

    def send(line):
        proc.stdin.write(line + b"\r")
        proc.stdin.flush()

    try:
        evidence = expect(b"OMEGAPI-CHECK-END")
        for marker in (
            b"OMEGAPI-IMAGE CRC and length OK",
            b"Debian release 12.",
            b"Architecture mipsel",
            b"PID 1 executable /usr/sbin/init",
            b"Carrier /dev/sda ext4 ro,noload",
            b"Root filesystem overlay",
            b"OMEGAPI-LOGIN",
        ):
            if marker not in evidence:
                raise RuntimeError(f"Missing boot evidence: {marker!r}")
        print("MIPS smoke test passed: Bookworm, mipsel, SysV PID 1, read-only carrier.")
        login(expect, send)
        send(b"omega-selftest || echo USERSPACE-'FAILED'")
        expect(b"OMEGAPI-USERSPACE-OK")
        print("Bookworm first login, hardware tools and Python bindings passed.")
        send(b"/sbin/reboot")
        if proc.wait(timeout=100):
            raise RuntimeError("The guest failed to shut down cleanly")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)
        Path("build/smoke.log").write_bytes(
            evidence or bytes(console).split(b"OMEGAPI-CHECK-END")[0]
        )


if __name__ == "__main__":
    run()
