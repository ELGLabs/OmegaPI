#!/usr/bin/env python3
"""Boot the generated SquashFS in a 128 MiB MIPS Malta guest without networking."""

import os
import select
import subprocess
import time
from pathlib import Path


def run():
    proc = subprocess.Popen(
        ["bash", "scripts/qemu-test-host.sh"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    console = bytearray()
    try:
        deadline = time.monotonic() + 240
        with Path("build/smoke.log").open("wb") as logfile:
            while time.monotonic() < deadline:
                if not select.select([proc.stdout], [], [], 1)[0]:
                    continue
                block = os.read(proc.stdout.fileno(), 4096)
                if not block:
                    break
                logfile.write(block)
                console.extend(block)
                if any(
                    s in console
                    for s in (b"Kernel panic", b"OMEGAPI-ERROR", b"OMEGAPI-FALLBACK")
                ):
                    break
                if b"root@omegapi:~# " in console:
                    for marker in (
                        b"OMEGAPI-IMAGE CRC and length OK",
                        b"OMEGAPI-CHECK-END",
                        b"Debian release 12.",
                        b"Architecture mipsel",
                        b"PID 1 executable /usr/sbin/init",
                        b"Carrier /dev/sda ext4 ro,noload",
                        b"Root filesystem overlay",
                    ):
                        if marker not in console:
                            raise RuntimeError(f"Missing boot evidence: {marker!r}")
                    print(
                        "MIPS smoke test passed: Bookworm, mipsel, SysV PID 1, read-only carrier."
                    )
                    proc.stdin.write(b"/sbin/reboot\r")
                    proc.stdin.flush()
                    if proc.wait(timeout=80):
                        raise RuntimeError("The guest failed to shut down cleanly")
                    return
        raise RuntimeError(
            "Did not reach the expected serial prompt. See build/smoke.log."
        )
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    run()
