#!/usr/bin/env python3
"""Finish debootstrap offline in the emulated MIPS guest. No physical serial port."""

import subprocess
import time
from pathlib import Path

log = Path("build/bootstrap.log")
with log.open("wb") as out:
    guest = subprocess.Popen(
        ["bash", "scripts/qemu-stage-host.sh"],
        stdin=subprocess.DEVNULL,
        stdout=out,
        stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.monotonic() + 3300
        next_report = time.monotonic() + 25
        while guest.poll() is None and time.monotonic() < deadline:
            status = log.read_bytes()
            if any(
                mark in status
                for mark in (b"STAGE-ERROR", b"STAGE-MOUNT-ERROR", b"Kernel panic")
            ):
                raise RuntimeError("Guest stage failed. See build/bootstrap.log")
            if time.monotonic() >= next_report:
                line = status.splitlines()[-1:] or [b"Waiting for QEMU"]
                print(
                    "MIPS bootstrap:",
                    line[0][:120].decode(errors="replace"),
                    flush=True,
                )
                next_report = time.monotonic() + 45
            time.sleep(1)
        if guest.poll() is None:
            raise TimeoutError("Guest stage timeout. See build/bootstrap.log")
        status = log.read_bytes()
        if (
            guest.returncode
            or b"STAGE-SAFE-TO-STOP" not in status
            or b"OMEGA-STAGE-OK" not in status
        ):
            raise RuntimeError(
                "Guest did not finish the root archive. See build/bootstrap.log"
            )
    finally:
        if guest.poll() is None:
            guest.terminate()
            guest.wait(timeout=20)
